"""Chroma 持久化适配器，文件和页码元数据由其内嵌 SQLite 保存。"""

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import numpy as np

from src.parsers.files import Passage


@dataclass(frozen=True)
class Hit:
    """文件级检索结果，保留最相似的文本片段。"""

    path: Path
    score: float
    passage: Passage


class Index:
    """将同一文件的多个分块统一管理，隔离 Chroma 的查询格式。"""

    def __init__(self, directory: Path, name: str) -> None:
        import chromadb
        from chromadb.config import Settings

        self.client = chromadb.PersistentClient(
            path=str(directory), settings=Settings(anonymized_telemetry=False)
        )
        self.collection = self.client.get_or_create_collection(
            name, embedding_function=None, metadata={"hnsw:space": "cosine"}
        )

    def empty(self) -> bool:
        """判断当前集合是否可检索，避免空库加载大模型。"""
        return self.collection.count() == 0

    def current(self, path: Path, stamp: str) -> bool:
        """仅当分块完整且文件指纹未变时跳过编码。"""
        items = self.collection.get(where={"path": str(path)}, include=["metadatas"])
        rows = items["metadatas"]
        return bool(rows) and all(
            m["stamp"] == stamp and m["total"] == len(rows) for m in rows
        )

    def replace(
        self, path: Path, stamp: str, chunks: list[Passage], vectors: np.ndarray
    ) -> None:
        """先写入新分块再删除旧记录，避免编码失败破坏已有索引。"""
        old = self.collection.get(where={"path": str(path)}, include=[])["ids"]
        meta = [
            {"path": str(path), "stamp": stamp, "page": c.page, "total": len(chunks)}
            for c in chunks
        ]
        self.collection.add(
            ids=[uuid4().hex for _ in chunks],
            embeddings=vectors,
            documents=[c.text for c in chunks],
            metadatas=meta,
        )
        if old:
            self.collection.delete(ids=old)

    def relocate(self, source: Path, target: Path) -> None:
        """同步已归档文件的路径，无需重算向量。"""
        rows = self.collection.get(where={"path": str(source)}, include=[])
        if rows["ids"]:
            self.collection.update(
                ids=rows["ids"], metadatas=[{"path": str(target)} for _ in rows["ids"]]
            )

    def search(self, vector: np.ndarray, limit: int) -> list[Hit]:
        """逐步扩大召回范围，过滤已移除的文件，同一论文只显示一次。"""
        size = self.collection.count()
        n = min(size, limit * 3)
        hits = {}
        while n:
            result = self.collection.query(query_embeddings=vector, n_results=n)
            for m, text, distance in zip(
                result["metadatas"][0], result["documents"][0], result["distances"][0]
            ):
                path = Path(m["path"])
                if path not in hits and path.is_file():
                    hits[path] = Hit(path, 1 - distance, Passage(text, m["page"]))
                    if len(hits) == limit:
                        return list(hits.values())
            if n == size:
                break
            n = min(size, n * 2)
        return list(hits.values())
