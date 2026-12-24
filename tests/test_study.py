"""验证分批综合、预算、取消和报告持久化。"""

from concurrent.futures import CancelledError
from threading import Event

import pytest

from src.llm.base import Completion
from src.parsers.files import Passage
from src.services.jobs import Jobs, Progress
from src.services.reading import Evidence
from src.services.study import Budget, investigate
from src.storage.workspace import Records


def test_batches(tmp_path):
    """七篇论文的原文分批核验，汇总仅引用真实原文。"""

    class Model:
        def generate(self, system, data, max_tokens):
            assert 1 <= len(data["sources"]) <= 6
            return Completion(
                {
                    "points": [
                        {
                            "section": "技术路线",
                            "text": "结论",
                            "refs": [
                                {"id": row["id"], "quote": row["text"]}
                                for row in data["sources"]
                            ],
                        }
                    ]
                },
                {"prompt_tokens": 10},
            )

    groups = [
        [Evidence(tmp_path / f"{i}.pdf", Passage(f"evidence {i}", 1))] for i in range(7)
    ]
    plan = Budget(32768, 1, 2)
    points, stats = investigate("review", "topic", groups, Model(), Progress(), plan)
    assert stats == {"batches": 2, "calls": 3, "usage": {"prompt_tokens": 30}}
    assert points[0].section == "跨批综合"
    assert len({s.path for p in points for s, _ in p.citations}) == 7
    estimate = plan.estimate(7, "quick")
    assert estimate["calls"] == 3 and estimate["cost"] > 0
    assert Budget(8192).capacity == 2
    assert plan.estimate(50, "deep")["calls"] > 50


def test_cooperative_stop():
    """运行中的工作在下一检查点取消，其他会话不能取消。"""
    jobs = Jobs()
    start, release = Event(), Event()
    control = Progress()

    def work():
        start.set()
        release.wait(3)
        control("第二步")
        pytest.fail("取消后不应继续")

    try:
        key = jobs.submit("a", "task", work, control)
        assert start.wait(2)
        assert not jobs.remove("b", key)
        assert jobs.remove("a", key)
        release.set()
        with pytest.raises(CancelledError):
            jobs.entries[key].future.result(timeout=3)
        assert jobs.list_for("a")[0]["status"] == "cancelled"
    finally:
        release.set()
        jobs.shutdown()


def test_report_storage(tmp_path):
    record = {"markdown": "## 报告", "total": 8}
    Records(tmp_path).save("reports:a", "one", record)
    assert Records(tmp_path).read("reports:a") == {"one": record}
    assert not Records(tmp_path).read("reports:b")
