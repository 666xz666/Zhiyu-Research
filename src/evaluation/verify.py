"""从逐条预测离线复算指标。仅访问已保存的日志、评测清单和汇总文件。"""

import json
from pathlib import Path

import typer

from src.evaluation.benchmark import DEV_CLASSES, summarize
from src.evaluation.metrics import ranking
from src.evaluation.topics import MODEL, TOPICS, papers
from src.retrieval.search import Mode

IMAGE_RUNS = ("image_zh", "image_en", "photo_zh", "photo_en")


def verify(output: Path) -> int:
    """核对每个实验的清单、金标、排序指标及汇总。

    Args:
        output: 已完成的评测结果目录。
    Returns:
        通过核验的预测总数，含开发集和测试集。
    """
    expected = json.loads((output / "summary.json").read_text(encoding="utf8"))
    truth = {i: (split, topic, q) for i, split, topic, q in papers()}
    runs = [m.value for m in Mode] + list(IMAGE_RUNS) + ["bge"]
    if MODEL in expected:
        runs.append(MODEL)
    reference = {}
    total = 0
    for name in runs:
        path = output / f"{name}.jsonl"
        rows = {
            row["id"]: row
            for row in map(json.loads, path.read_text(encoding="utf8").splitlines())
        }
        # 步骤1：用原始排名复算，发现缺失条目或口径改变时停止。
        if name in IMAGE_RUNS:
            gold = {i: row["gold"] for i, row in rows.items()}
            if len(gold) != 71 or (reference and reference != gold):
                raise ValueError(f"{name} 图像类别或金标不一致")
            reference = gold
        elif set(rows) != set(truth):
            raise ValueError(f"{name} 论文清单不完整")
        for code, row in rows.items():
            if name in IMAGE_RUNS:
                split = "dev" if int(code) in DEV_CLASSES else "test"
            else:
                split, topic, query = truth[code]
                if name in {"bge", MODEL}:
                    if row["truth"] != topic or row["prediction"] not in [*TOPICS, ""]:
                        raise ValueError(f"{name} {code} 的分类标签异常")
                elif row["gold"] != [code] or row["query"] != query:
                    raise ValueError(f"{name} {code} 的检索问题异常")
            if row["split"] != split:
                raise ValueError(f"{name} {code} 的数据划分异常")
            if name not in {"bge", MODEL}:
                scores = ranking(row["top5"], set(row["gold"]))
                if any(abs(row[k] - v) > 1e-10 for k, v in scores.items()):
                    raise ValueError(f"{name} {code} 排名指标不一致")
        # 步骤2：分组统计仅比较有效数字，允许不同平台的浮点舍入误差。
        for group, metrics in summarize(path).items():
            for key, value in metrics.items():
                if abs(expected[name][group][key] - value) > 1e-8:
                    raise ValueError(f"{name} {group} {key} 汇总不一致")
        total += len(rows)
    return total


def main(output: Path) -> None:
    """复核评测目录中的逐样本结果，不加载模型或请求 API。"""
    typer.echo(f"核验通过，共 {verify(output)} 条预测")


if __name__ == "__main__":
    typer.run(main)
