"""与原生父进程通信，HTTP 调用者只可指定选择用途，不能提交任意路径。"""

import json
from pathlib import Path
from queue import Queue
from threading import Lock
from typing import BinaryIO


class FolderPicker:
    """按行接收原生对话框返回值，主进程关闭管道时通知后端退出。"""

    def __init__(self) -> None:
        """初始化单请求通道。"""
        self.responses: Queue[Path | None] = Queue()
        self.lock = Lock()

    def listen(self, stream: BinaryIO) -> None:
        """消费 UTF-8 JSON 行，取消或管道关闭时解除等待。"""
        try:
            for line in stream:
                path = json.loads(line)
                self.responses.put(Path(path) if path else None)
        finally:
            self.responses.put(None)

    def select(self, kind: str) -> Path | None:
        """仅允许原生父进程提供选择结果。"""
        if kind not in {"source", "models"} or not self.lock.acquire(blocking=False):
            raise ValueError("请先完成已有的目录选择")
        try:
            print(f"ZHIYU_PICK:{kind}", flush=True)
            return self.responses.get()
        finally:
            self.lock.release()
