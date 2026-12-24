"""桌面资料库配置、授权目录快照和后台维护。配置只记录路径，不保存资料内容。"""

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from src.parsers.files import IMAGE_SUFFIXES
from src.workspace.models import Models


class Space(BaseModel):
    """每个资料库的显示名称与用户确认过的原路径来源。"""

    name: str
    folders: list[Path] = Field(default_factory=list)


class Settings(BaseModel):
    """目录由应用分配，显示名称不参与路径拼接。"""

    active: str = "default"
    spaces: dict[str, Space] = Field(
        default_factory=lambda: {"default": Space(name="默认资料库")}
    )
    external: dict[str, Path] = Field(default_factory=dict)
    mirror: Literal["auto", "modelscope", "huggingface"] = "auto"


def originals(folder: Path) -> list[Path]:
    """遍历授权目录，跳过隐藏项、符号链接及跨出目录边界的条目。

    Args:
        folder: 用户通过本机选择器批准的目录。
    Returns:
        本轮允许建立索引的 PDF 与图片路径快照。
    """
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError("来源目录不可用或已改变")
    records = []

    def fail(error: OSError):
        raise error

    for root, dirs, names in os.walk(folder, onerror=fail):
        parent = Path(root)
        dirs[:] = [
            d for d in dirs if not d.startswith(".") and not (parent / d).is_symlink()
        ]
        for name in names:
            path = parent / name
            if (
                not name.startswith(".")
                and path.suffix.lower() in IMAGE_SUFFIXES | {".pdf"}
                and path.is_file()
                and path.resolve() == path
            ):
                records.append(path)
    return sorted(records)


class Catalog:
    """跨库共享模型来源和单个维护线程，不与生成任务竞争后台队列。"""

    def __init__(self, home: Path, models: Path) -> None:
        """Args:
        home: 应用可写根目录。
        models: 默认模型缓存。
        """
        self.path = home / "workspaces.json"
        self.config = (
            Settings.model_validate_json(self.path.read_bytes())
            if self.path.exists()
            else Settings()
        )
        self.models = Models(models, self.config.external, self.config.mirror)
        self.lock = RLock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="maintenance")
        self.progress = {"busy": False, "message": ""}

    def save(self) -> None:
        """同目录原子写入，防止退出时截断配置文件。"""
        with self.lock:
            with NamedTemporaryFile(
                "w", encoding="utf8", dir=self.path.parent, delete=False
            ) as out:
                out.write(self.config.model_dump_json())
            Path(out.name).replace(self.path)

    def create(self, name: str) -> str:
        """创建独立命名空间，已有库和索引不迁移。"""
        name = name.strip()
        with self.lock:
            if (
                not name
                or not name.isprintable()
                or any(
                    s.name.casefold() == name.casefold()
                    for s in self.config.spaces.values()
                )
            ):
                raise ValueError("资料库名称不能为空或重复")
            key = uuid4().hex
            self.config.spaces[key] = Space(name=name)
            self.save()
            return key

    def submit(self, work: Callable[[], str]) -> None:
        """串行运行下载、校验或增量索引，进度独立于工作台中的分析任务。

        Args:
            work: 完成后返回摘要的后台任务。
        Returns:
            无，状态通过 progress 查询。
        """
        with self.lock:
            if self.progress["busy"]:
                raise ValueError("请等待当前维护任务结束")
            self.progress = {"busy": True, "message": "正在准备…"}
            future = self.pool.submit(work)

            def finish(done):
                error = done.exception()
                if not error:
                    message = done.result()
                elif isinstance(error, (ValueError, FileNotFoundError)):
                    message = str(error)
                else:
                    message = "操作失败，请检查目录权限、网络及模型文件"
                with self.lock:
                    self.progress = {
                        "busy": False,
                        "message": message,
                        "failed": bool(error),
                    }

            future.add_done_callback(finish)

    def update(self, message: str, current: int, total: int) -> None:
        """原子发布当前步骤及字节数或文件数。"""
        self.progress = {
            "busy": True,
            "message": message,
            "current": current,
            "total": total,
        }

    def index(self, folder: Path, store: Callable, lock: RLock) -> str:
        """逐文件复核路径并增量写入，不复制、移动或删除原件。

        Args:
            folder: 已确认的绝对目录。
            store: 绑定目标库的工厂。
            lock: 当前工作台的索引锁。
        Returns:
            新增、未变化及失败数量。
        """
        paths = originals(folder)
        changed = 0
        failures = []
        for i, path in enumerate(paths):
            self.update(f"{i + 1} / {len(paths)} · {path.name}", i, len(paths))
            try:
                with lock:
                    if path.resolve() != path or not path.is_file():
                        raise ValueError("来源发生变化")
                    changed += int(store(path.suffix.lower() != ".pdf").ingest(path))
            except (OSError, RuntimeError, ValueError):
                failures.append(path.name)
        result = f"索引完成 · 写入 {changed} · 未变化或重复 {len(paths) - changed - len(failures)} · 失败 {len(failures)}"
        return result + (" · " + "、".join(failures[:3]) if failures else "")
