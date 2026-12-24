"""进程内有界任务队列。单工作线程限制本地推理峰值，不依赖 Web 框架。"""

from collections.abc import Callable
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass
from threading import Event, Lock
from uuid import uuid4

from src.llm.base import LLMError


class Progress:
    """运行任务在下一处检查点响应取消，不中断正在写入的文件。"""

    def __init__(self):
        self.label = "准备分析"
        self.stop = Event()

    def __call__(self, label: str):
        if self.stop.is_set():
            raise CancelledError()
        self.label = label


@dataclass(frozen=True)
class Job:
    """任务所有者、标题以及由执行器维护的生命周期。"""

    owner: str
    title: str
    future: Future
    progress: Progress | None = None
    request: dict | None = None

    def view(self, key: str) -> dict:
        """转换为客户端状态，隐藏内部异常和堆栈。"""
        state = {"id": key, "title": self.title}
        if self.progress:
            state["progress"] = self.progress.label
        if self.request:
            state["request"] = self.request
        if self.future.cancelled():
            return dict(**state, status="cancelled")
        if not self.future.done():
            return dict(
                **state, status="running" if self.future.running() else "queued"
            )
        error = self.future.exception()
        if isinstance(error, CancelledError):
            return dict(**state, status="cancelled")
        if error is None:
            return dict(**state, status="done", result=self.future.result())
        detail = (
            str(error)
            if isinstance(error, (ValueError, LLMError))
            else "任务失败，请检查资料、模型及网络配置"
        )
        return dict(**state, status="failed", error=detail)


class Jobs:
    """按浏览器会话隔离结果，达到容量后优先回收已结束的旧任务。"""

    def __init__(self, capacity: int = 32) -> None:
        """Args:
        capacity: 最多保留的任务数，包括排队和运行中的任务。
        """
        self.capacity = capacity
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="workspace")
        self.lock = Lock()
        self.entries: dict[str, Job] = {}

    def submit(
        self,
        owner: str,
        title: str,
        work: Callable[[], dict],
        progress: Progress | None = None,
        request: dict | None = None,
    ) -> str:
        """注册无参任务并立即返回编号。

        Args:
            owner: 会话标识。
            title: 本地显示名。
            work: 已校验参数的工作函数。
            progress: 可取消的分析进度。
            request: 供用户重新提交的参数。
        Returns:
            本次提交的随机编号。
        """
        with self.lock:
            if len(self.entries) >= self.capacity:
                old = next(
                    (k for k, j in self.entries.items() if j.future.done()), None
                )
                if old is None:
                    raise ValueError("队列已满，请稍后重试")
                del self.entries[old]
            key = uuid4().hex
            self.entries[key] = Job(
                owner, title, self.pool.submit(work), progress, request
            )
            return key

    def list_for(self, owner: str) -> list[dict]:
        """按新到旧顺序获取当前会话的任务。"""
        with self.lock:
            return [
                job.view(key)
                for key, job in reversed(self.entries.items())
                if job.owner == owner
            ]

    def remove(self, owner: str, key: str) -> bool:
        """取消尚未启动的工作或移除已结束记录，不中断运行中的调用。"""
        with self.lock:
            job = self.entries.get(key)
            if not job or job.owner != owner:
                return False
            if job.future.done():
                del self.entries[key]
                return True
            if job.future.running() and job.progress:
                job.progress.stop.set()
                job.progress.label = "等待当前步骤结束"
                return True
            return job.future.cancel()

    def shutdown(self) -> None:
        """退出时取消排队任务，等待已开始的工作正常释放资源。"""
        self.pool.shutdown(cancel_futures=True)
