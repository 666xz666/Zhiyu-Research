"""资料库工具与确认边界。仅处理已索引且仍在本机的文件。"""

import hashlib
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from src.agent.core import Result, Step, Tool
from src.retrieval.search import Mode, Search
from src.services.library import Library
from src.services.organizer import destination, move_file, parse_topics
from src.services.reading import SUMMARY, extract, select_sections


def fingerprint(path: Path) -> str:
    """计算文件内容摘要，检测确认期间的内容变化。"""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def registry(
    library: Callable[[bool], Library],
    confirm: Callable[[Path, Path], bool] | None = None,
) -> dict[str, Tool]:
    """按调用方权限装配工具，共享同一任务的模型与索引实例。

    Args:
        library: 按媒体类型构建资料库。
        confirm: 可信的人机确认入口，缺省不注册写工具。
    Returns:
        可交给规则或模型规划器的工具集合。
    """
    store = lru_cache(maxsize=2)(library)

    def locate(name: str) -> tuple[Path, Library]:
        """通过唯一文件名解析索引内文件，拒绝外部路径和重名。"""
        lib = store(not name.lower().endswith(".pdf"))
        matches = [
            p
            for p in lib.index.catalog()
            if p.name == name and p.is_file() and p.resolve() == p
        ]
        if len(matches) != 1:
            raise ValueError("索引中没有唯一匹配的普通文件")
        return matches[0], lib

    def search(step: Step, previous: Result) -> Result:
        """返回可供后续摘要引用的有序文件名。"""
        images = step.tool == "images"
        lib = store(images)
        hits = (
            lib.search(step.query, 5)
            if images
            else Search(lib).search(step.query, 5, Mode.HYBRID)
        )
        return Result(
            "\n".join(str(h.path) for h in hits) or "没有结果",
            tuple(h.path.name for h in hits),
        )

    def summary(step: Step, previous: Result) -> Result:
        """解析上一步的首篇论文或显式文件名，提取带页码的原句。"""
        name = step.query
        if name in {"第一篇", "首篇"}:
            if not previous.files:
                raise ValueError("前一步没有可总结的论文")
            name = previous.files[0]
        if not name.lower().endswith(".pdf"):
            raise ValueError("仅支持总结 PDF")
        path, _ = locate(name)
        claims = extract(SUMMARY, select_sections(path))
        return Result(
            name
            + "\n"
            + "\n".join(f"第 {c.source.passage.page} 页 {c.quote}" for c in claims)
        )

    def move(step: Step, previous: Result) -> Result:
        """确认具体路径后重验源文件和目标目录，索引更新失败时回滚。"""
        source, lib = locate(step.query)
        if parse_topics(step.folder) != [step.folder]:
            raise ValueError("每次只允许一个子目录")
        target = destination(source, source.parent, step.folder)
        stamp = fingerprint(source)
        if not confirm or not confirm(source, target):
            return Result("已取消，文件未移动")
        if (
            source.resolve() != source
            or fingerprint(source) != stamp
            or destination(source, source.parent, step.folder) != target
        ):
            raise ValueError("文件或目录已发生变化，请重新规划")
        move_file(source, target)
        try:
            lib.index.relocate(source, target)
        except Exception:
            move_file(target, source)
            raise
        return Result(f"已移动至 {target}")

    tools = {
        "papers": Tool(
            "检索论文，query 为主题",
            r"(?:查找|查询|搜索|搜|查)论文[：: ]*(?P<query>.+)",
            search,
        ),
        "images": Tool(
            "检索图片，query 为描述",
            r"(?:查找|查询|搜索|搜|查)图片[：: ]*(?P<query>.+)",
            search,
        ),
        "summary": Tool(
            "总结论文，query 为文件名或第一篇",
            r"(?:总结|摘要)\s*(?P<query>.+)",
            summary,
        ),
    }
    if confirm:
        tools["move"] = Tool(
            "移动到当前文件夹下的子目录，query 为完整文件名，folder 为单个目录名",
            r"(?:把|将|移动)\s*(?P<query>.+?)\s*(?:移动到|移到|归档到|到)\s*(?P<folder>.+)",
            move,
            True,
        )
    return tools
