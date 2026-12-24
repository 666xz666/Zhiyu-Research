"""用 SQLite FTS5 构建 BM25 分块检索，Chroma 保留唯一持久化正文。"""

import re
import sqlite3
import unicodedata
from pathlib import Path

from src.parsers.files import Passage
from src.storage.index import Hit, Index

STOP = {
    "a",
    "the",
    "an",
    "for",
    "to",
    "of",
    "on",
    "by",
    "in",
    "with",
    "from",
    "and",
    "or",
    "is",
    "it",
    "that",
    "what",
    "which",
    "how",
    "why",
    "are",
    "this",
}


def tokens(text: str) -> str:
    """规范化英文和数字，中文使用连续双字词，避免依赖外部分词词典。

    Args:
        text: 原始查询或文本块。
    Returns:
        空格分隔的安全 FTS5 词元串。
    """
    terms = []
    for word in re.findall(
        r"[a-z0-9]+|[\u3400-\u9fff]+", unicodedata.normalize("NFKC", text).lower()
    ):
        if word.isascii():
            if word not in STOP:
                terms.append(word)
        elif len(word) == 1:
            terms.append(word)
        else:
            terms.extend(word[i : i + 2] for i in range(len(word) - 1))
    return " ".join(terms)


class Lexical:
    """为一次检索会话构建内存倒排表，避免删除文件后磁盘残留第二份正文。"""

    def __init__(self, index: Index) -> None:
        """Args:
        index: 已完成导入的论文集合。
        """
        self.db = sqlite3.connect(":memory:")
        self.db.execute(
            "CREATE VIRTUAL TABLE blocks USING fts5(title, body, file UNINDEXED, page UNINDEXED, original UNINDEXED)"
        )
        # 步骤1：按页取回数据，不将全部高维向量读入内存。
        self.titles = {str(p): m.get("title", "") for p, m in index.catalog().items()}
        for start in range(0, index.collection.count(), 512):
            rows = index.collection.get(
                limit=512, offset=start, include=["documents", "metadatas"]
            )
            self.db.executemany(
                "INSERT INTO blocks VALUES (?,?,?,?,?)",
                (
                    (
                        tokens(self.titles[m["path"]]),
                        tokens(text),
                        m["path"],
                        m["page"],
                        text,
                    )
                    for text, m in zip(rows["documents"], rows["metadatas"])
                ),
            )

    def search(self, query: str, limit: int) -> list[Hit]:
        """按 FTS5 BM25 排序，每篇保留最强证据。

        Args:
            query: 用户原始文本，禁止直接解释为 MATCH 表达式。
            limit: 返回文件数。
        Returns:
            按相关性递减的文件列表。
        """
        expression = " OR ".join(f'"{w}"' for w in dict.fromkeys(tokens(query).split()))
        if not expression:
            return []
        found = {}
        # 步骤2：FTS5 返回负分，标题权重为正文的两倍。
        rows = self.db.execute(
            "SELECT file,page,original,bm25(blocks,2,1) AS score FROM blocks WHERE blocks MATCH ? ORDER BY score,file,page",
            (expression,),
        )
        for name, page, text, score in rows:
            if name not in found and Path(name).is_file():
                found[name] = Hit(Path(name), -score, Passage(text, page))
                if len(found) >= limit:
                    break
        return list(found.values())
