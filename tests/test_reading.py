"""阅读任务验证证据边界、供应商替换及伪造引用拒绝策略。"""

from pathlib import Path

import pytest

from src.llm.base import Completion, LLMError
from src.parsers.files import Passage
from src.services.reading import Evidence, read


class Stub:
    """固定输出并记录最后一次业务输入。"""

    def __init__(self, items):
        self.items = items
        self.sent = None

    def generate(self, system, data, max_tokens):
        self.sent = data
        return Completion({"claims": self.items})


def test_context_budget_and_citation():
    """云端可见字段不含本地路径，引用映射至物理页码。"""
    sources = [
        Evidence(Path("private.pdf"), Passage("a quotation " + "a" * 1100, 42))
    ] * 7
    stub = Stub([{"id": 1, "text": "结论", "quote": "a quotation"}])
    claims = read("问题", sources, stub)
    assert claims[0].source.passage.page == 42
    assert len(stub.sent["sources"]) == 6
    assert all(len(row["text"]) == 1000 for row in stub.sent["sources"])
    assert "private.pdf" not in str(stub.sent)
    assert "42" not in str(stub.sent)


@pytest.mark.parametrize(
    "code,quote",
    [
        (0, "a quotation"),
        (True, "a quotation"),
        (2, "a quotation"),
        (1, "fake quotation"),
        (1, ""),
        (1, "hidden comment"),
    ],
)
def test_reject_fake_sources(code, quote):
    """只允许对已发送范围的精确引用。"""
    source = Evidence(
        Path("paper.pdf"), Passage("a quotation" + "x" * 1000 + "hidden comment", 1)
    )
    stub = Stub([{"id": code, "text": "结论", "quote": quote}])
    with pytest.raises(LLMError):
        read("query", [source], stub)


def test_empty_and_insufficient():
    """无候选不请求，无依据不生成。"""
    stub = Stub([])
    assert read("question", [], stub) == []
    assert stub.sent is None
    source = Evidence(Path("example.pdf"), Passage("some sample text", 1))
    assert read("question", [source], stub) == []


def test_extraction_prefers_explanation_over_caption():
    """相同关键词命中时优先选择正文句子。"""
    text = (
        "Figure 1: The Transformer architecture. The Transformer uses attention layers."
    )
    source = Evidence(Path("paper.pdf"), Passage(text, 3))
    assert (
        read("Transformer 的核心架构是什么？", [source])[0].quote
        == "The Transformer uses attention layers."
    )
