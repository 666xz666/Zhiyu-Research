"""管理上传副本与两阶段文件移动，不依赖浏览器或桌面窗口。"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from src.parsers.files import IMAGE_SUFFIXES
from src.services.library import Library
from src.services.organizer import destination, move_file, parse_topics
from src.storage.index import Index


def fingerprint(path: Path) -> str:
    """计算内容指纹，确认前后必须一致。"""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class Move:
    """绑定具体源文件、目标路径与源内容的不可变移动计划。"""

    source: Path
    target: Path
    stamp: str

    @classmethod
    def prepare(cls, source: Path, folder: str) -> "Move":
        """预览归档到当前目录下的单个子目录，不创建任何文件。

        Args:
            source: 由索引解析的普通文件绝对路径。
            folder: 目标目录名。
        Returns:
            经过路径校验和重名处理的计划。
        """
        if not source.is_file() or source.resolve() != source:
            raise ValueError("文件已失效或为链接")
        if not folder.isprintable() or parse_topics(folder) != [folder]:
            raise ValueError("需要一个合法的子目录名")
        return cls(
            source, destination(source, source.parent, folder), fingerprint(source)
        )

    def apply(self, index: Index) -> None:
        """确认后重新校验源和目标；同步索引失败时还原文件。

        Args:
            index: 原文件所属索引。
        Returns:
            无。
        """
        if (
            self.prepare(self.source, self.target.parent.name) != self
            or self.source not in index.catalog()
        ):
            raise ValueError("文件或目录已变化，请重新预览")
        move_file(self.source, self.target)
        try:
            index.relocate(self.source, self.target)
        except Exception:
            move_file(self.target, self.source)
            raise


def import_copy(
    root: Path, name: str, content: bytes, store: Callable[[bool], Library]
) -> Path | None:
    """排他创建受管副本，导入重复或失败时只清理本次创建的文件。

    Args:
        root: 受管资料目录。
        name: 原始文件名，不接受路径。
        content: 单个上传文件的字节。
        store: 按媒体类型选择索引。
    Returns:
        副本路径，内容重复时为空。
    """
    suffix = Path(name).suffix.lower()
    if (
        not name.isprintable()
        or name.startswith(".")
        or parse_topics(name) != [name]
        or suffix not in IMAGE_SUFFIXES | {".pdf"}
    ):
        raise ValueError("请提供普通 PDF 或受支持的图片文件")
    images = suffix != ".pdf"
    target = destination(root / name, root, "images" if images else "papers")
    target.parent.mkdir(parents=True, exist_ok=True)
    writer = target.open("xb")
    try:
        with writer:
            writer.write(content)
        if store(images).ingest(target):
            return target
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    target.unlink()
    return None
