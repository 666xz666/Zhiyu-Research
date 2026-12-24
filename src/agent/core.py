"""工具注册与受限规划。模型只能提出步骤，无权确认或执行文件操作。"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from src.llm.base import LanguageModel


@dataclass(frozen=True)
class Step:
    """工具名、主要参数及可选的目标目录名。"""

    tool: str
    query: str
    folder: str = ""


@dataclass(frozen=True)
class Result:
    """工具的可展示结果，可附带供后续检索步骤使用的文件。"""

    text: str
    files: tuple[str, ...] = ()


@dataclass(frozen=True)
class Tool:
    """本地受信任工具，写入类工具只允许生成待确认操作。"""

    description: str
    pattern: str
    run: Callable[[Step, Result], Result]
    writes: bool = False


def plan(
    request: str, tools: dict[str, Tool], model: LanguageModel | None = None
) -> list[Step]:
    """把自然语言转换成最多六个白名单步骤，完整校验后再交给执行器。

    Args:
        request: 用户指令。
        tools: 当前调用环境允许的工具。
        model: 可选的结构化规划模型，缺省使用本地规则。
    Returns:
        已校验的有序计划。
    """
    if not request.strip() or len(request) > 1000:
        raise ValueError("指令长度须为 1 至 1000 个字符")
    if model:
        raw = model.generate(
            "只规划已列出的工具，禁止自行补充文件名或目录。最多六步，文件移动只能在最后。"
            '返回 JSON {"steps":[{"tool":"工具名","query":"查询或文件名","folder":"仅移动时的目录名"}]}，无法完成返回空数组。',
            {"request": request, "tools": {n: t.description for n, t in tools.items()}},
            800,
        ).data.get("steps")
    else:
        raw = []
        for clause in re.split(r"[；;]|[，,]?\s*然后|[，,]\s*再", request):
            for name, tool in tools.items():
                match = re.fullmatch(
                    tool.pattern, clause.strip().removeprefix("先").strip()
                )
                if match:
                    raw.append({"tool": name, **match.groupdict()})
                    break
            else:
                raise ValueError(
                    "无法识别步骤，请使用查论文、搜图片、总结第一篇或移动文件等指令"
                )
    if not isinstance(raw, list) or not 1 <= len(raw) <= 6:
        raise ValueError("需要 1 至 6 个可执行步骤")
    steps = []
    for i, item in enumerate(raw):
        if (
            not isinstance(item, dict)
            or not {"tool", "query"} <= item.keys() <= {"tool", "query", "folder"}
            or not all(
                isinstance(v, str) and v.isprintable() and len(v) <= 1000
                for v in item.values()
            )
        ):
            raise ValueError("规划参数无效")
        step = Step(**{k: v.strip() for k, v in item.items()})
        tool = tools.get(step.tool)
        if not tool or not step.query or bool(step.folder) != tool.writes:
            raise ValueError("工具未授权或参数不完整")
        if tool.writes and (
            i != len(raw) - 1 or step.query not in request or step.folder not in request
        ):
            raise ValueError("移动必须是最后一步，且须明确给出文件名和目标目录")
        steps.append(step)
    return steps


def execute(steps: list[Step], tools: dict[str, Tool]) -> Iterator[Result]:
    """按顺序分发已校验的步骤，前一步的结构化结果交给下一步。

    Args:
        steps: 规划器输出的步骤。
        tools: 与规划时相同的工具注册表。
    Returns:
        逐步产生执行结果，异常时停止。
    """
    result = Result("")
    for step in steps:
        result = tools[step.tool].run(step, result)
        yield result
