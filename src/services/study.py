"""按论文独立选取证据，按请求预算分批，跨批仅传递可核验的原文。"""

import heapq
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from src.llm.base import LanguageModel
from src.parsers.files import passages
from src.retrieval.lexical import tokens
from src.services.reading import MAX_SOURCES, Evidence, select_sections
from src.services.research import Point, analyze

DEPTH = {"quick": 1, "standard": 3, "deep": 6}


@dataclass(frozen=True)
class Budget:
    """基于用户声明的模型窗口和每百万 Token 单价给出保守估算。"""

    window: int = 32768
    input_rate: float | None = None
    output_rate: float | None = None

    @property
    def capacity(self) -> int:
        """给回答和指令预留空间，限制单批原文段数。"""
        return min(MAX_SOURCES, max(2, (self.window - 5000) // 1500))

    def estimate(self, size: int, depth: str) -> dict:
        """按每篇取满的情况估算调用规模，实际取证较少时可减少批次。"""
        n = DEPTH[depth]
        cap = self.capacity
        batches = (
            (size + cap // n - 1) // (cap // n)
            if n <= cap
            else size * ((n + cap - 1) // cap)
        )
        calls = batches
        while batches > 1:
            calls += batches // cap + int(batches % cap > 1)
            batches = (batches + cap - 1) // cap
        cost = None
        if self.input_rate is not None and self.output_rate is not None:
            cost = (
                calls
                * ((self.window - 3000) * self.input_rate + 3000 * self.output_rate)
                / 1_000_000
            )
        return {"calls": calls, "cost": cost, "capacity": cap}


def choose(path: Path, focus: str, depth: str) -> list[Evidence]:
    """保留主题匹配和章节证据；同一篇的预算不受其他论文数量影响。"""
    sections = select_sections(path)
    terms = set(tokens(focus).split())

    def score(src):
        return len(terms.intersection(tokens(src.passage.text).split()))

    # 深度模式在全文分块中补充与研究问题最相关的原句。
    if depth == "deep":
        extra = heapq.nlargest(
            DEPTH[depth], (Evidence(path, p) for p in passages(path)), key=score
        )
        sections = list(dict.fromkeys(sections + extra))
    return sorted(sections, key=score, reverse=True)[: DEPTH[depth]]


class Meter:
    """统计实际调用次数及服务端返回的用量，不保存模型请求或响应。"""

    def __init__(self, model: LanguageModel, window: int):
        self.window = window
        self.model = model
        self.calls = 0
        self.usage = Counter()

    def generate(self, system, data, max_tokens):
        # 未知分词器时使用 UTF-8 字节数保守估计，保留输出和消息结构余量。
        size = (
            len(system.encode())
            + len(json.dumps(data, ensure_ascii=False).encode())
            + 256
        )
        if size + max_tokens > self.window:
            raise ValueError(
                "证据超出模型上下文预算，请缩短问题或按模型实际窗口调整设置"
            )
        result = self.model.generate(system, data, max_tokens)
        self.calls += 1
        self.usage.update(result.usage)
        return result


def investigate(
    kind: str,
    focus: str,
    groups: list[list[Evidence]],
    model: LanguageModel | None,
    progress: Callable[[str], None],
    budget: Budget = Budget(),
) -> tuple[list[Point], dict]:
    """以固定顺序生成分批论点，再逐层聚合各批引用。

    Args:
        kind: 综述或对比。
        focus: 研究主题或对比维度。
        groups: 已核对版本的逐篇证据。
        model: 本地摘录时为空。
        progress: 进度回调，兼作取消检查点。
        budget: 模型窗口和成本估计。
    Returns:
        带原文引用的全部论点及用量。
    """
    capacity = budget.capacity if model else MAX_SOURCES
    meter = Meter(model, budget.window) if model else None
    batches = []
    batch = []
    for group in groups:
        if not group:
            raise ValueError("论文缺少可用证据")
        if batch and len(batch) + len(group) > capacity:
            batches.append(batch)
            batch = []
        for src in group:
            if len(batch) == capacity:
                batches.append(batch)
                batch = []
            batch.append(src)
    if batch:
        batches.append(batch)
    points = []
    representatives = []
    for i, sources in enumerate(batches, 1):
        progress(f"分析证据 · {i}/{len(batches)} 批")
        subset = analyze(kind, focus, sources, meter)
        points.extend(subset)
        representatives.append(
            next((s for p in subset for s, _ in p.citations), sources[0])
        )
    # 汇总层重新核验原始引用，避免将中间生成文本当作论文原文。
    while meter and len(representatives) > 1:
        merged = []
        for offset in range(0, len(representatives), capacity):
            block = representatives[offset : offset + capacity]
            if len(block) == 1:
                merged.extend(block)
                continue
            progress("综合各批次的代表证据")
            summary = analyze(
                kind,
                ("综合不同来源，归纳共识、分歧和适用条件。" + focus)[:1000],
                block,
                meter,
            )
            merged.append(next((s for p in summary for s, _ in p.citations), block[0]))
            points[:0] = [Point("跨批综合", p.text, p.citations) for p in summary]
        representatives = merged
    progress("核验引文与来源覆盖")
    return points, {
        "calls": meter.calls if meter else 0,
        "usage": dict(meter.usage) if meter else {},
        "batches": len(batches),
    }
