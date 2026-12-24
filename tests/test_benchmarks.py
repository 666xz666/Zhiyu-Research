"""使用小规模手算样例核验排名、分类、合并以及计费。"""

import json
from math import log2
from pathlib import Path

import pytest

from src.evaluation.benchmark import summarize
from src.evaluation.metrics import classification, ranking
from src.evaluation.topics import papers
from src.parsers.files import Passage
from src.retrieval.lexical import tokens
from src.retrieval.search import fuse
from src.storage.index import Hit


def test_metrics():
    """多正例及窗口外命中不得被当成首条命中。"""
    scores = ranking(["x", "b", "b", "a", "z"], {"a", "b", "c"}, 3)
    assert scores["hit1"] == 0
    assert scores["mrr3"] == 0.5
    assert scores["recall3"] == pytest.approx(2 / 3)
    assert scores["ndcg3"] == pytest.approx(
        (1 / log2(3) + 0.5) / (1 + 1 / log2(3) + 0.5)
    )
    assert ranking([], {"a"})["hit5"] == 0
    with pytest.raises(ValueError):
        ranking([], set())
    assert classification([("a", "b"), ("b", "b")]) == {
        "accuracy": 0.5,
        "macro_f1": pytest.approx(1 / 3),
    }


def test_rrf_and_tokens():
    """同文档仅保留一次并选取更高排名的证据。"""
    a, b = Path("a"), Path("b")
    hits = fuse(
        [Hit(a, 1, Passage("A")), Hit(b, 0.5, Passage("B"))],
        [Hit(b, 5, Passage("new"))],
        2,
    )
    assert [h.path for h in hits] == [b, a]
    assert hits[0].passage.text == "new"
    assert hits[0].score == pytest.approx(1 / 61 + 1 / 62)
    assert tokens('ＶｉＴ "视觉模型" OR *') == "vit 视觉 觉模 模型"


def test_manifest():
    """固定分类金标和检索目标，检查开发测试划分。"""
    rows = papers()
    assert len({r[0] for r in rows}) == len(rows) == 50
    assert sum(r[1] == "test" for r in rows) == 38


def test_usage(tmp_path):
    """续跑的同一预测只统计一次。"""
    path = tmp_path / "example.jsonl"
    row = {
        "id": "a",
        "split": "test",
        "truth": "CV",
        "prediction": "CV",
        "ms": 1,
        "prompt_tokens": 100,
        "prompt_cache_hit_tokens": 20,
        "completion_tokens": 2,
    }
    path.write_text((json.dumps(row) + "\n") * 2)
    result = summarize(path)["all"]
    assert result["n"] == 1
    assert result["usd_min"] == pytest.approx((20 * 0.003 + 80 * 0.15 + 2 * 0.6) / 1e6)


def test_cache_and_api_scope(tmp_path, monkeypatch):
    """断点续跑复用成功结果，不重复外发文本或计费。"""
    from src.evaluation import topics

    path = tmp_path / "abc.pdf"
    path.write_bytes(b"test")
    monkeypatch.setattr(topics, "papers", lambda: [["abc", "test", "NLP", "q"]])
    calls = []

    class Dummy:
        """不执行网络请求的测试替身。"""

        def __init__(self, labels, model):
            self.labels = labels
            self.usage = {"prompt_tokens": 7, "completion_tokens": 3}

        def classify(self, source):
            calls.append(source)
            return "NLP"

    monkeypatch.setattr(topics, "create_provider", lambda _: None)
    monkeypatch.setattr(topics, "TopicClassifier", Dummy)
    for _ in range(2):
        topics.evaluate_topics(tmp_path, tmp_path, True)
    assert calls == [path]
    path.write_bytes(b"changed")
    topics.evaluate_topics(tmp_path, tmp_path, True)
    assert calls == [path, path]


def test_missing_labels_and_orphans(tmp_path):
    """数据集的孤立标签和缺标图片都不应增加相关文件数。"""
    from src.evaluation.benchmark import image_queries

    images = tmp_path / "images/train2017"
    labels = tmp_path / "labels/train2017"
    images.mkdir(parents=True)
    labels.mkdir(parents=True)
    for i in range(128):
        (labels / f"{i}.txt").write_text("1 0 0 0 0\n1 0 0 0 0\n")
        (images / f"{i + 1}.jpg").touch()
    found = list(image_queries(tmp_path, "zh"))
    assert len(found) == 1
    assert found[0][:3] == ("1", "dev", "自行车")
    assert len(found[0][3]) == 127
    assert "0" not in found[0][3]


def test_reject_partial_corpus(tmp_path):
    """索引缺少文件或内容过期时禁止生成分数。"""
    import hashlib
    from types import SimpleNamespace

    from src.evaluation.benchmark import validate

    path = tmp_path / "a.pdf"
    path.write_bytes(b"current")
    items = {
        path: {"count": 1, "total": 1, "stamp": hashlib.sha256(b"current").hexdigest()}
    }
    lib = SimpleNamespace(index=SimpleNamespace(catalog=lambda: items))
    validate(lib, [path])
    with pytest.raises(ValueError):
        validate(lib, [])
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        validate(lib, [path])
