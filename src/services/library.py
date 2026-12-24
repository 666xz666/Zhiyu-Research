"""文献和图像索引流程。模型与存储由调用方注入。"""

from pathlib import Path

import numpy as np

from src.embeddings.onnx import Encoder
from src.parsers.files import Passage, passages
from src.storage.index import Hit, Index


class Library:
    """协调文件解析、分批编码和持久化。"""

    def __init__(self, encoder: Encoder, index: Index, images: bool = False) -> None:
        self.encoder = encoder
        self.index = index
        self.images = images

    def ingest(self, path: Path) -> bool:
        """导入单个文件，返回是否实际更新了索引。"""
        stat = path.stat()
        stamp = f"{stat.st_size}:{stat.st_mtime_ns}"
        if self.index.current(path, stamp):
            return False
        if self.images:
            chunks = [Passage()]
            vectors = self.encoder.image(path)
        else:
            chunks = list(passages(path))
            # 小批次推理限制峰值内存，全部成功后才写入数据库。
            vectors = np.vstack(
                [
                    self.encoder.texts([c.text for c in chunks[i : i + 4]])
                    for i in range(0, len(chunks), 4)
                ]
            )
        self.index.replace(path, stamp, chunks, vectors)
        return True

    def search(self, query: str, limit: int) -> list[Hit]:
        """将自然语言查询映射到当前库的向量空间。"""
        if not query.strip():
            raise ValueError("搜索词不能为空")
        if self.index.empty():
            return []
        return self.index.search(self.encoder.texts([query.strip()]), limit)
