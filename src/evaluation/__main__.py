"""命令行评测入口。默认不调用云端，输出不含论文原文或凭据。"""

import json
import sys
from pathlib import Path

import typer

from src.cli.app import library
from src.config import ROOT
from src.evaluation.benchmark import retrieval, summarize
from src.evaluation.topics import MODEL, evaluate_topics
from src.retrieval.search import Mode


def main(
    output: Path = ROOT / "tmp/phase2",
    data: Path = ROOT / "data",
    deepseek: bool = False,
) -> None:
    """依次评测两种媒体和主题分类，--deepseek 将发送 50 篇论文摘录并计费。

    \f
    Args:
        output: 独立实验目录，已有分类结果用于断点续跑。
        data: 包含 papers 与 coco128 的根目录。
        deepseek: 允许单独调用云端分类。
    Returns:
        无，输出逐样本日志与 JSON 汇总。
    """
    output.mkdir(parents=True, exist_ok=True)
    data = data.resolve()
    warmup = retrieval(library(False), data / "papers", output)
    warmup.update(retrieval(library(True), data / "coco128", output))
    names = [m.value for m in Mode] + [
        "image_zh",
        "image_en",
        "photo_zh",
        "photo_en",
        "bge",
    ]
    evaluate_topics(data / "papers", output, False)
    if deepseek:
        names.append(MODEL)
        evaluate_topics(data / "papers", output, True)
    report = {name: summarize(output / f"{name}.jsonl") for name in names}
    report["warmup_ms"] = warmup
    if sys.platform in {"darwin", "linux"}:
        import resource

        report["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
            1024**2 if sys.platform == "darwin" else 1024
        )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    (output / "summary.json").write_text(text + "\n", encoding="utf8")
    typer.echo(text)


if __name__ == "__main__":
    typer.run(main)
