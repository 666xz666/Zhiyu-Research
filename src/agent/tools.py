"""资料库工具注册表，参数校验与执行函数集中声明。"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from src.retrieval.search import Mode, Search
from src.services.library import Library
from src.services.reading import SUMMARY, extract, select_sections


class Args(BaseModel):
    """拒绝未声明字段和类型转换，工具间只传递本轮编号。"""

    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Query(Args):
    query: str = Field(min_length=1, max_length=1000)


class Reference(Args):
    ref: int = Field(gt=0)


class Proposal(Reference):
    folder: str = Field(min_length=1, max_length=100)


class Answer(Args):
    text: str = Field(min_length=1, max_length=3000)
    refs: list[int] = Field(default_factory=list, max_length=12)


@dataclass
class Workspace:
    """单步可见的资料库，只允许通过当前运行已返回的引用定位文件。"""

    store: Callable[[bool], Library]
    files: dict[str, Path]
    sources: list

    def locate(self, ref: int) -> tuple[dict, Path]:
        """解析并重新核验本轮的引用编号。"""
        source = self.sources[ref - 1]
        path = self.files[source["id"]]
        if path.name != source["name"] or path.resolve() != path or not path.is_file():
            raise ValueError
        return source, path

    def collect(self, detail: str, rows: list) -> dict:
        """分配连续编号，服务端文件标识与模型可见信息分开处理。"""
        ids = {p: k for k, p in self.files.items()}
        items = []
        for path, page, quote in rows:
            if path not in ids:
                continue
            row = {
                "ref": len(self.sources) + 1,
                "name": path.name,
                "page": page,
                "quote": quote[:600],
                "images": path.suffix.lower() != ".pdf",
            }
            self.sources.append(dict(row, id=ids[path]))
            items.append(row)
        return {"detail": detail, "result": items}

    def papers(self, args: Query) -> dict:
        """混合检索论文，提取原文和命中页。"""
        hits = Search(self.store(False)).search(args.query, 4, Mode.HYBRID)
        return self.collect(
            args.query, [(h.path, h.passage.page, h.passage.text) for h in hits]
        )

    def images(self, args: Query) -> dict:
        """只返回图片名称，图片内容留在本机。"""
        return self.collect(
            args.query,
            [(h.path, None, "") for h in self.store(True).search(args.query, 4)],
        )

    def find(self, args: Query) -> dict:
        """以文件名匹配，禁止模型传入磁盘路径直接读取。"""
        return self.collect(
            args.query,
            [
                (p, None, "")
                for p in self.files.values()
                if args.query.casefold() in p.name.casefold()
            ][:5],
        )

    def summary(self, args: Reference) -> dict:
        """按论文结构选取原句。"""
        source, path = self.locate(args.ref)
        if source["images"]:
            raise ValueError
        claims = extract(SUMMARY, select_sections(path))
        return self.collect(
            path.name, [(path, c.source.passage.page, c.quote) for c in claims][:5]
        )

    def move(self, args: Proposal) -> dict:
        """仅提出移动意图，不接收确认标志。"""
        source, _ = self.locate(args.ref)
        return {"proposal": {"id": source["id"], "folder": args.folder}}

    def finish(self, args: Answer) -> dict:
        """引用限定在真实工具结果内。"""
        if any(i < 1 or i > len(self.sources) for i in args.refs):
            raise ValueError
        return {
            "done": True,
            "text": args.text,
            "items": [self.sources[i - 1] for i in dict.fromkeys(args.refs)],
        }


TOOLS = {
    "papers": ("混合检索论文", Query, Workspace.papers),
    "images": ("语义检索图片", Query, Workspace.images),
    "find": ("按文件名片段查找", Query, Workspace.find),
    "summary": ("提取指定论文的分节原句", Reference, Workspace.summary),
    "move": ("提议移动到同级目录下的子文件夹，等待人工确认", Proposal, Workspace.move),
    "finish": ("结束并回答", Answer, Workspace.finish),
}
