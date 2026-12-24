"""跨论文取证工具。按 PDF 文本块读取，减少双栏论文的左右栏混排。"""

import re
import unicodedata

import pymupdf
from pydantic import Field

from src.agent.tools import Args, Reference, Workspace
from src.retrieval.lexical import tokens


class Comparison(Args):
    """按同一维度提取多篇论文的段落。"""

    refs: list[int] = Field(min_length=2, max_length=6)
    question: str = Field(min_length=1, max_length=300)


class Page(Reference):
    """定位前序检索命中的论文，页码从一开始。"""

    page: int = Field(ge=1)


def blocks(page: pymupdf.Page) -> list[str]:
    """清理断词和换行，保持段落顺序，跳过图片和短页眉。"""
    rows = []
    for block in page.get_text("blocks"):
        if block[6] == 0:
            text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", block[4])
            text = " ".join(unicodedata.normalize("NFKC", text).split())
            if len(text) >= 40:
                rows.append(text)
    return rows


def read_page(workspace: Workspace, args: Page) -> dict:
    """提取指定页至多六个段落，优先选取较长正文，不接受模型传入的绝对路径。"""
    source, path = workspace.locate(args.ref)
    if source["images"]:
        raise ValueError
    with pymupdf.open(path) as pdf:
        if args.page > len(pdf):
            raise ValueError
        rows = [
            (path, args.page, text)
            for text in sorted(blocks(pdf[args.page - 1]), key=lambda t: len(t) < 180)[
                :6
            ]
        ]
    return workspace.collect(f"{path.name} · 第 {args.page} 页", rows)


def compare(workspace: Workspace, args: Comparison) -> dict:
    """核验引用后逐篇选择关键词覆盖最多的两个段落，不跨文献竞争名额。"""
    paths = [workspace.locate(i)[1] for i in args.refs]
    if len(set(paths)) != len(paths) or any(p.suffix.lower() != ".pdf" for p in paths):
        raise ValueError
    terms = set(tokens(args.question).split())
    rows = []
    for path in paths:
        best = []
        with pymupdf.open(path) as pdf:
            for page in pdf:
                for text in blocks(page):
                    score = len(terms.intersection(tokens(text[:600]).split()))
                    if score:
                        best.append((score, page.number + 1, text[:600]))
                best.sort(key=lambda x: -x[0])
                del best[2:]
        rows.extend((path, page, text) for _, page, text in best)
    return workspace.collect(args.question, rows)
