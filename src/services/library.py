"""文献和图像索引流程。模型与存储由调用方注入。"""

import hashlib
from pathlib import Path

import numpy as np

from src.config import IMAGES, INDEX, PAPERS
from src.embeddings.onnx import Encoder, OnnxEncoder
from src.parsers.files import Passage, passages
from src.storage.index import Hit, Index


class Library:
    """协调文件解析、分批编码和持久化。"""

    def __init__(self, encoder: Encoder, index: Index, images: bool = False) -> None:
        self.encoder = encoder
        self.index = index
        self.images = images

    def ingest(self, path: Path, rebuild: bool = False) -> bool:
        """按内容导入单文件，文本向量和分块保持一一对应。

        Args:
            path: 待处理的本地文件。
            rebuild: 真时强制重新编码当前文件，仍跳过相同内容的副本。
        Returns:
            实际编码并写入新向量时返回真。
        """
        # 步骤1：内容指纹可以识别文件大小不变、时间戳被保留的修改。
        path = path.resolve()
        stat = path.stat()
        legacy = f"{stat.st_size}:{stat.st_mtime_ns}"
        with path.open("rb") as stream:
            stamp = hashlib.file_digest(stream, "sha256").hexdigest()
        if not rebuild and self.index.current(path, stamp, legacy):
            return False
        if self.index.duplicate(stamp, path):
            # 文件被替换为另一个文档的副本时移除原路径的陈旧记录。
            self.index.remove(path)
            return False
        if self.images:
            chunks = [Passage()]
            vectors = self.encoder.image(path)
        else:
            chunks = list(passages(path))
            # 步骤2：Float32[blocks, 1024]，分批推理，全部成功后再替换旧记录。
            vectors = np.vstack(
                [
                    self.encoder.texts([c.text for c in chunks[i : i + 4]])
                    for i in range(0, len(chunks), 4)
                ]
            )
        if path.stat().st_mtime_ns != stat.st_mtime_ns:
            raise RuntimeError("编码期间文件发生变化，请重新导入")
        self.index.replace(path, stamp, chunks, vectors)
        return True

    def search(self, query: str, limit: int) -> list[Hit]:
        """将自然语言查询映射到当前库的向量空间。"""
        if not query.strip():
            raise ValueError("搜索词不能为空")
        if self.index.empty():
            return []
        return self.index.search(self.encoder.texts([query.strip()]), limit)


def open_library(images: bool, directory: Path = INDEX, encoder=OnnxEncoder) -> Library:
    """装配桌面、命令行与 Web 共享的本地资料库。

    Args:
        images: 是否选择图片模型和集合。
        directory: 可写索引目录。
        encoder: 编码器工厂。
    Returns:
        对应媒体类型的资料库。
    """
    return Library(
        encoder(images), Index(directory, IMAGES if images else PAPERS), images
    )
