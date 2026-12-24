"""固定评测输入并运行生产检索路径，查询计时不含初始化和结果序列化。"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import numpy as np

from src.config import ROOT
from src.evaluation.metrics import classification, ranking
from src.evaluation.topics import papers
from src.retrieval.images import photo_prompt
from src.retrieval.search import Mode, Search
from src.services.library import Library
from src.storage.index import Hit

# 这些类别的双语查询参与过开发阶段的抽测，固定排除在测试集之外。
DEV_CLASSES = {1, 4, 5, 6, 8, 15, 16, 20, 22, 23}
Query = tuple[str, str, str, set[str]]


def validate(library: Library, paths: list[Path]) -> None:
    """拒绝缺失、额外或修改过的样本，避免局部索引造成虚高得分。

    Args:
        library: 当前持久化检索库。
        paths: 预期的全部文件。
    Returns:
        无，发现不一致时抛出异常。
    """
    records = library.index.catalog()
    if set(records) != set(paths):
        raise ValueError("索引与评测清单不一致，请核对路径、文件数或使用独立索引目录")
    for path in paths:
        if records[path]["count"] != records[path]["total"]:
            raise ValueError(f"分块不完整：{path.name}")
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != records[path]["stamp"]:
                raise ValueError(f"请先执行增量索引：{path.name}")


def image_queries(folder: Path, language: str) -> Iterable[Query]:
    """从 YOLO 类别标签生成多正例查询，同图重复对象仅计一次。

    Args:
        folder: COCO128 根目录。
        language: en 或 zh。
    Returns:
        有正例的类别编号、划分、查询、相关图片标识集合。
    """
    gold = defaultdict(set)
    labels = sorted((folder / "labels/train2017").glob("*.txt"))
    if len(labels) != 128:
        raise ValueError("需要完整的 COCO128 标注目录")
    for path in labels:
        if not (folder / "images/train2017" / (path.stem + ".jpg")).is_file():
            continue
        for line in path.read_text().splitlines():
            if line.strip():
                gold[int(line.split()[0])].add(path.stem)
    names = (ROOT / "benchmarks/images.tsv").read_text(encoding="utf8").splitlines()
    for code, line in enumerate(names):
        if gold[code]:
            split = "dev" if code in DEV_CLASSES else "test"
            yield str(code), split, line.split("\t")[int(language == "zh")], gold[code]


def measure(
    fn: Callable[[str], list[Hit]], queries: Iterable[Query], output: Path
) -> float:
    """预热一次，再按真实请求逐条计时并写出可核验排名。

    Args:
        fn: 返回前五项的检索函数。
        queries: 标识、划分、问题和金标集合。
        output: 明细 JSONL 路径。
    Returns:
        首次预热时间，毫秒。
    """
    start = perf_counter()
    fn("warm up")
    cold = (perf_counter() - start) * 1000
    with output.open("w", encoding="utf8") as stream:
        for code, split, query, gold in queries:
            start = perf_counter()
            hits = fn(query)
            elapsed = (perf_counter() - start) * 1000
            ids = [hit.path.stem for hit in hits]
            row = {
                "id": code,
                "split": split,
                "query": query,
                "gold": sorted(gold),
                "top5": ids,
                "ms": elapsed,
                **ranking(ids, gold),
            }
            print(json.dumps(row, ensure_ascii=False), file=stream)
    return cold


def retrieval(store: Library, folder: Path, output: Path) -> dict[str, float]:
    """核对语料后分别执行论文消融或图片中英文检索。

    Args:
        store: 论文库或图片库。
        folder: 论文根目录或 COCO128 根目录。
        output: 明细文件所在目录。
    Returns:
        各模式首次查询耗时。
    """
    timings = {}
    if store.images:
        paths = sorted((folder / "images/train2017").glob("*.jpg"))
        # 官方压缩包中 250、508 无框，656、659 只有标签，按图像 ID 连接。
        labels = {p.stem for p in (folder / "labels/train2017").glob("*.txt")}
        images = {p.stem for p in paths}
        if len(paths) != 128 or images - labels not in (
            set(),
            {"000000000250", "000000000508"},
        ):
            raise ValueError("COCO128 图片或标签不完整")
        validate(store, paths)
        for lang in ("zh", "en"):
            name = f"image_{lang}"
            timings[name] = measure(
                lambda q: store.search(q, 5),
                image_queries(folder, lang),
                output / f"{name}.jsonl",
            )
            name = f"photo_{lang}"
            timings[name] = measure(
                lambda q: store.search(photo_prompt(q), 5),
                image_queries(folder, lang),
                output / f"{name}.jsonl",
            )
    else:
        queries = [(i, s, q, {i}) for i, s, _, q in papers()]
        validate(store, [folder / (i + ".pdf") for i, *_ in queries])
        search = Search(store)
        for mode in Mode:
            timings[mode.value] = measure(
                lambda q, m=mode: search.search(q, 5, m),
                queries,
                output / f"{mode.value}.jsonl",
            )
    return timings


def summarize(log: Path) -> dict:
    """统计各划分的宏平均、延迟和在线用量，断点续跑取最新预测。

    Args:
        log: 逐样本 JSONL 文件。
    Returns:
        分组字典，延迟单位为毫秒，费用为美元估算区间。
    """
    records = {
        r["id"]: r for r in map(json.loads, log.read_text(encoding="utf8").splitlines())
    }
    result = {}
    for split in ("dev", "test", "all"):
        rows = [r for r in records.values() if split == "all" or r["split"] == split]
        if not rows:
            continue
        latency = [r["ms"] for r in rows]
        scores = {
            "n": len(rows),
            "mean_ms": mean(latency),
            "p50_ms": median(latency),
            "p95_ms": float(np.percentile(latency, 95)),
        }
        if "prediction" in rows[0]:
            scores.update(classification([(r["truth"], r["prediction"]) for r in rows]))
            scores["failed"] = sum(not r["prediction"] for r in rows)
        else:
            scores.update(
                {
                    k: mean(r[k] for r in rows)
                    for k in ("hit1", "hit5", "recall5", "mrr5", "ndcg5")
                }
            )
        if all("prompt_tokens" in r for r in rows):
            hit = sum(r.get("prompt_cache_hit_tokens", 0) for r in rows)
            prompt = sum(r["prompt_tokens"] for r in rows)
            generation = sum(r["completion_tokens"] for r in rows)
            # 价格快照见评测文档，未报告缓存时按未命中估算。
            low = (hit * 0.003 + (prompt - hit) * 0.15 + generation * 0.6) / 1e6
            scores.update(
                prompt=prompt,
                cache_hit=hit,
                completion=generation,
                usd_min=low,
                usd_max=low * 2,
            )
        result[split] = scores
    return result
