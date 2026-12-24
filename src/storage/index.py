"""Chroma 持久化适配器，文件和页码元数据由其内嵌 SQLite 保存。"""

import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import numpy as np

from src.parsers.files import Passage
from src.parsers.metadata import describe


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

    def current(self, path: Path, stamp: str, legacy: str) -> bool:
        """检查内容指纹，兼容由大小与时间戳标记的历史分块。

        Args:
            path: 绝对路径。
            stamp: SHA-256 内容标识。
            legacy: 旧索引使用的大小及修改时间。
        Returns:
            分块完整且内容未变化时返回真。
        """
        items = self.collection.get(where={"path": str(path)}, include=["metadatas"])
        rows = items["metadatas"]
        if not rows or not all(m["total"] == len(rows) for m in rows):
            return False
        if all(m["stamp"] == legacy for m in rows):
            # 步骤1：一次性补齐指纹和首页字段，复用已有向量。
            updates = [{"stamp": stamp} for _ in rows]
            if path.suffix.lower() == ".pdf":
                updates[0].update(describe(path))
            self.collection.update(ids=items["ids"], metadatas=updates)
            return True
        return all(m["stamp"] == stamp for m in rows)

    def duplicate(self, stamp: str, path: Path) -> bool:
        """检测已有可访问副本，失效路径不妨碍迁入新目录。

        Args:
            stamp: SHA-256 内容标识。
            path: 本次导入的路径。
        Returns:
            存在完整、有效的同内容文件时为真。
        """
        rows = self.collection.get(where={"stamp": stamp}, include=["metadatas"])[
            "metadatas"
        ]
        counts = Counter(m["path"] for m in rows)
        # 相同内容的旧路径可能已被其他文件覆盖，不能仅凭它存在就跳过导入。
        for name, count in counts.items():
            candidate = Path(name)
            if (
                candidate == path
                or count != rows[0]["total"]
                or not candidate.is_file()
            ):
                continue
            with candidate.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() == stamp:
                    return True
        return False

    def prune(self, root: Path) -> int:
        """只在指定目录内清理已不存在的路径，其他资料库保持不变。

        Args:
            root: 成功完成重建的目录。
        Returns:
            移除的分块数。
        """
        return sum(
            self.remove(p)
            for p in self.catalog()
            if p.is_relative_to(root.resolve()) and not p.exists()
        )

    def remove(self, path: Path) -> int:
        """只删除精确路径对应的索引，保留磁盘文件。

        Args:
            path: 原文件路径，也允许已失效的路径。
        Returns:
            删除的分块数。
        """
        ids = self.collection.get(where={"path": str(path)}, include=[])["ids"]
        if ids:
            self.collection.delete(ids=ids)
        return len(ids)

    def catalog(self) -> dict[Path, dict]:
        """将分块元数据折叠成文件视图。

        Returns:
            路径到文件属性及实际分块数的映射。
        """
        docs = {}
        for row in self.collection.get(include=["metadatas"])["metadatas"]:
            path = Path(row["path"])
            meta = docs.setdefault(
                path, {"count": 0, "stamp": row["stamp"], "total": row["total"]}
            )
            meta["count"] += 1
            if "title" in row:
                meta.update(
                    {
                        key: row.get(key, "")
                        for key in (
                            "title",
                            "authors",
                            "abstract",
                            "arxiv",
                            "year",
                            "doi",
                            "venue",
                        )
                    }
                )
        return docs

    def replace(
        self, path: Path, stamp: str, chunks: list[Passage], vectors: np.ndarray
    ) -> None:
        """先写入新分块再删除旧记录，避免编码失败破坏已有索引。"""
        old = self.collection.get(where={"path": str(path)}, include=[])["ids"]
        meta = [
            {"path": str(path), "stamp": stamp, "page": c.page, "total": len(chunks)}
            for c in chunks
        ]
        # 每篇的长摘要仅保存一份，避免随分块数膨胀。
        if path.suffix.lower() == ".pdf":
            meta[0].update(describe(path))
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
