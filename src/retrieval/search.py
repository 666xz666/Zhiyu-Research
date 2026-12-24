"""按需组合语义、词法、倒数排名融合及交叉编码器精排。"""

from collections import Counter
from enum import StrEnum
from functools import cached_property

from src.retrieval.lexical import Lexical
from src.retrieval.ranker import CrossEncoder
from src.services.library import Library
from src.storage.index import Hit


class Mode(StrEnum):
    """可复现的独立检索管线。"""

    DENSE = "dense"
    BM25 = "bm25"
    HYBRID = "hybrid"
    RERANK = "rerank"


def fuse(dense: list[Hit], lexical: list[Hit], depth: int) -> list[Hit]:
    """按文件路径做 RRF，平分时优先语义顺序。

    Args:
        dense: 稠密向量排名。
        lexical: BM25 排名。
        depth: 融合后送入下一阶段的文件数。
    Returns:
        每个文件保留排名较高的证据，分数为两路 1/(60+rank) 之和。
    """
    scores = Counter()
    evidence = {}
    for ranking in (dense, lexical):
        for rank, hit in enumerate(ranking, 1):
            scores[hit.path] += 1 / (60 + rank)
            if hit.path not in evidence or rank < evidence[hit.path][0]:
                evidence[hit.path] = (rank, hit.passage)
    return [
        Hit(path, score, evidence[path][1]) for path, score in scores.most_common(depth)
    ]


class Search:
    """只读检索会话。索引变更后重新建立会话以刷新词法快照。"""

    def __init__(self, library: Library) -> None:
        """Args:
        library: 论文向量库。
        """
        self.library = library

    @cached_property
    def lexical(self) -> Lexical:
        """首次关键词查询时加载倒排表。"""
        return Lexical(self.library.index)

    @cached_property
    def ranker(self) -> CrossEncoder:
        """仅在精排模式加载交叉编码器。"""
        resolve = getattr(self.library.encoder, "resolve", None)
        return CrossEncoder(resolve) if resolve else CrossEncoder()

    def search(self, query: str, limit: int, mode: Mode) -> list[Hit]:
        """统一检索入口，稠密和词法基线均独立运行。

        Args:
            query: 搜索条件。
            limit: 返回数量。
            mode: 检索策略。
        Returns:
            文件级排序，不足时返回全部有效结果。
        """
        if not query.strip() or limit < 1:
            raise ValueError("查询不能为空且数量必须为正")
        if mode == Mode.DENSE:
            return self.library.search(query, limit)
        if mode == Mode.BM25:
            return self.lexical.search(query, limit)
        depth = max(10, limit)
        hits = fuse(
            self.library.search(query, depth), self.lexical.search(query, depth), depth
        )
        if mode == Mode.RERANK and hits:
            hits = self.ranker.rank(query, hits, self.lexical.titles)
        return hits[:limit]
