"""无模型依赖的指标。排名从 1 开始，未命中计零，统一按查询求平均。"""

from collections import Counter
from collections.abc import Sequence
from math import log2
from statistics import mean


def ranking(order: Sequence[str], relevant: set[str], k: int = 5) -> dict[str, float]:
    """计算二值相关性的截断指标，重复结果不重复计分。

    Args:
        order: 按检索得分降序的文件标识。
        relevant: 至少一个相关文档。
        k: 评测窗口。
    Returns:
        单条查询的 Hit、Recall、截断 MRR 和 nDCG。
    """
    if not relevant or k < 1:
        raise ValueError("相关集合和评测窗口不能为空")
    ranks = [
        i for i, x in enumerate(list(dict.fromkeys(order))[:k], 1) if x in relevant
    ]
    # 步骤1：理想排序最多只能在窗口中容纳 k 个相关项。
    ideal = sum(1 / log2(i + 1) for i in range(1, min(k, len(relevant)) + 1))
    return {
        "hit1": float(1 in ranks),
        f"hit{k}": float(bool(ranks)),
        f"recall{k}": len(ranks) / len(relevant),
        f"mrr{k}": 1 / ranks[0] if ranks else 0.0,
        f"ndcg{k}": sum(1 / log2(i + 1) for i in ranks) / ideal,
    }


def classification(pairs: Sequence[tuple[str, str]]) -> dict[str, float]:
    """以当前划分中有金标的类别计算宏平均，失败预测按错误处理。

    Args:
        pairs: 金标和预测标签组成的序列。
    Returns:
        准确率、宏平均 F1。
    """
    truth = Counter(a for a, b in pairs)
    predicted = Counter(b for a, b in pairs)
    correct = Counter(a for a, b in pairs if a == b)
    return {
        "accuracy": sum(correct.values()) / len(pairs),
        "macro_f1": mean(2 * correct[c] / (truth[c] + predicted[c]) for c in truth),
    }
