"""将领域层论点输出到终端或 Markdown，不由模型决定本地写入路径。"""

import re
from pathlib import Path

import typer

from src.llm import create_provider
from src.llm.base import LLMError
from src.services.reading import Evidence
from src.services.research import HEADINGS, Point, analyze


def render(title: str, task: str, sources: list[Evidence], points: list[Point]) -> str:
    """按栏目组织论点和引文，标识没有证据的栏目。

    Args:
        title: 任务名。
        task: 分析类型。
        sources: 本地来源。
        points: 已验证论点。
    Returns:
        可独立阅读的 Markdown。
    """
    paths = list(dict.fromkeys(s.path for s in sources))
    lines = ["# " + title, ""]
    groups = list(dict.fromkeys(p.section for p in points))
    for group in groups:
        lines.extend(["## " + group, ""])
        for p in points:
            if p.section != group:
                continue
            if p.text:
                lines.extend([escape(p.text), ""])
            for src, quote in p.citations:
                lines.extend(
                    [
                        f"> {escape(quote)}",
                        "",
                        f"〔{paths.index(src.path) + 1}〕 第 {src.passage.page} 页",
                        "",
                    ]
                )
    if any(p.text for p in points):
        missing = [name for name in HEADINGS[task] if name not in groups]
        if missing:
            lines.extend(["未获得充分证据的栏目包括" + "、".join(missing) + "。", ""])
    lines.extend(["## 参考文献", ""])
    used = {src.path for point in points for src, _ in point.citations}
    for i, path in enumerate(paths, 1):
        lines.append(
            f"- 〔{i}〕 {escape(path.name)}"
            + ("（未引用）" if path not in used else "")
        )
    return "\n".join(lines) + "\n"


def escape(text: str) -> str:
    """转义外部文本中的 Markdown 和 HTML 控制符。"""
    return re.sub(r"([\\*\[\]_`<>#|!])", r"\\\1", " ".join(text.split()))


def report(
    task: str,
    focus: str,
    sources: list[Evidence],
    provider: str | None,
    output: Path | None,
) -> None:
    """渲染结构化结果，拒绝覆盖已有文件。

    Args:
        task: 分析任务。
        focus: 对比维度或主题。
        sources: 可引用证据列表。
        provider: 显式选择的模型名称。
        output: 可选的 Markdown 目标。
    Returns:
        无，输出至终端或指定路径。
    """
    if output and (
        output.suffix.lower() != ".md" or output.exists() or output.is_symlink()
    ):
        raise typer.BadParameter("输出必须是尚不存在的 .md 文件")
    if not sources:
        typer.echo("没有可用证据")
        return
    try:
        model = create_provider(provider) if provider is not None else None
        points = analyze(task, focus, sources, model)
        if not points:
            typer.echo("现有证据不足以回答")
            return
        title = {"summary": "论文摘要", "compare": "论文对比", "review": "文献综述"}[
            task
        ]
        if task != "summary":
            title += " · " + escape(focus)
        content = render(
            title + ("（原文摘录）" if not model else ""), task, sources, points
        )
        if output:
            with output.open("x", encoding="utf8") as stream:
                stream.write(content)
            typer.echo(str(output))
        else:
            typer.echo(content)
    except (OSError, ValueError, LLMError) as exc:
        raise typer.BadParameter(str(exc)) from None
