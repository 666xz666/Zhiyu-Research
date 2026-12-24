"""完全离线的研究工作流评测，不读取任何模型密钥。"""

import json
from pathlib import Path
from time import perf_counter

import typer

from src.services.jobs import Progress
from src.services.markdown import render
from src.services.study import Budget, choose, investigate
from src.web.markdown import render_answer


def evaluate(paths: list[Path]) -> dict:
    """按全文词项与章节抽取证据，统计来源覆盖、引文可追溯性和耗时。

    Args:
        paths: 本机评测 PDF 列表。
    Returns:
        不含原文、路径或模型凭据的统计，调用上限仅由假设预算推算。
    """
    focus = "model architecture experimental results limitations"
    start = perf_counter()
    groups = [choose(p, focus, "deep") for p in paths]
    points, stats = investigate("review", focus, groups, None, Progress())
    sources = [src for group in groups for src in group]
    render_answer(render("local", "review", sources, points))
    cites = [(s, q) for point in points for s, q in point.citations]
    return {
        "papers": len(paths),
        "seconds": round(perf_counter() - start, 2),
        "sources": len(sources),
        "coverage": len({s.path for s, _ in cites}),
        "quotes": len(cites),
        "verified": sum(q in s.passage.text for s, q in cites),
        "model_calls": stats["calls"],
        "estimated_max_calls": Budget().estimate(len(paths), "deep")["calls"],
    }


def main(directory: Path = Path("data/papers"), sizes: str = "5,20,50"):
    """按路径排序后逐个规模执行，仅打印本地统计结果。"""
    papers = sorted(directory.rglob("*.pdf"))
    for size in map(int, sizes.split(",")):
        if not 1 <= size <= len(papers):
            raise typer.BadParameter("样本数应为正且不超过目录中的 PDF 数量")
        typer.echo(json.dumps(evaluate(papers[:size])))


if __name__ == "__main__":
    typer.run(main)
