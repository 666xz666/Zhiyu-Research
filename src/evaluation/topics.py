"""使用固定主题和文件清单评测分类器，无归档操作，云端调用需显式选择。"""

import hashlib
import json
from pathlib import Path
from time import perf_counter

from src.config import ROOT
from src.embeddings.onnx import OnnxEncoder
from src.llm import create_provider
from src.llm.deepseek import MODEL
from src.services.organizer import LocalClassifier
from src.services.topics import TopicClassifier

TOPICS = ["CV", "NLP", "Multimodal", "Generative", "RL", "Embodied"]


def papers() -> list[list[str]]:
    """加载本地评测清单。

    Returns:
        每行依次为 arXiv ID、划分、主题、检索问题。
    """
    return [
        line.split("\t")
        for line in (ROOT / "benchmarks/papers.tsv")
        .read_text(encoding="utf8")
        .splitlines()
    ]


def evaluate_topics(folder: Path, output: Path, cloud: bool) -> None:
    """逐篇记录模型预测，复用相同输入结果避免重复计费。

    Args:
        folder: 样例 PDF 所在目录。
        output: 单次实验目录。
        cloud: 是否调用计费接口。
    Returns:
        无，结果增量写入 JSONL。
    """
    name = MODEL if cloud else "bge"
    output.mkdir(parents=True, exist_ok=True)
    log = output / f"{name}.jsonl"
    done = (
        {row["id"]: row for row in map(json.loads, log.read_text().splitlines())}
        if log.exists()
        else {}
    )
    classifier = None
    with log.open("a", encoding="utf8") as stream:
        for paper, split, truth, _ in papers():
            path = folder / (paper + ".pdf")
            if path.is_symlink():
                raise ValueError("禁止通过符号链接发送论文")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            cached = done.get(paper)
            if cached and cached["prediction"] and cached["sha256"] == digest:
                if (cached["truth"], cached["split"]) != (truth, split):
                    raise ValueError("评测标签发生变化，请使用新输出目录")
                continue
            if classifier is None:
                classifier = (
                    TopicClassifier(TOPICS, create_provider("deepseek"))
                    if cloud
                    else LocalClassifier(OnnxEncoder(), TOPICS)
                )
            # 步骤1：计时包括提取和推理，排除哈希计算与日志写入。
            start = perf_counter()
            try:
                prediction = classifier.classify(path)
            except RuntimeError as exc:
                if not cloud:
                    raise
                print(paper, str(exc), flush=True)
                prediction = ""
            row = {
                "id": paper,
                "sha256": digest,
                "split": split,
                "truth": truth,
                "prediction": prediction,
                "ms": 1000 * (perf_counter() - start),
            }
            if cloud:
                row.update(classifier.usage)
            print(json.dumps(row), file=stream, flush=True)
