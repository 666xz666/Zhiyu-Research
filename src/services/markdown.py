"""将已验证的研究论点转换为可下载的 Markdown。"""

import re

from src.services.reading import Evidence
from src.services.research import HEADINGS, Point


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
