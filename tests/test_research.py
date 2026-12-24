"""深度调研的服务重启、证据传递、预算和权限边界。"""

from uuid import uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient

from src.agent.research import Research
from src.llm import PROVIDERS
from src.llm.base import Completion, LLMError
from src.web.server import create_app


@pytest.fixture
def research(tmp_path, monkeypatch):
    """每次重建服务，保留同一目录的 SQLite 数据和两篇临时论文。"""
    paths = []
    for name in ("alpha", "beta"):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text(
                (30, 40), f"{name} study: visual classification using labeled images."
            )
            path = tmp_path / f"{name}.pdf"
            pdf.save(path)
            paths.append(path)

    class Index:
        def __init__(self, images):
            self.images = images
            self.index = self

        def catalog(self):
            return {} if self.images else {key: {} for key in paths}

    calls = []
    queue = []

    class Mock:
        def generate(self, system, data, max_tokens):
            assert str(tmp_path) not in str(data)
            assert "move" not in data["tools"]
            calls.append(data)
            value = queue.pop(0)
            if isinstance(value, Exception):
                raise value
            tool, args = value
            return Completion({"tool": tool, "args": args})

    monkeypatch.setenv("MULTIMODAL_LLM_PROVIDER", "mock-study")
    monkeypatch.setitem(PROVIDERS, "mock-study", Mock)

    def client():
        return TestClient(
            create_app(Index, db=tmp_path),
            base_url="http://127.0.0.1",
            headers={"X-Zhiyu": "workspace"},
        )

    return (
        client,
        queue,
        calls,
        {"session": str(uuid4()), "thread": str(uuid4()), "provider": "agent"},
    )


def post(c, scope, action, **kwargs):
    """使用同一身份推进，调用失败时展示服务端响应。"""
    response = c.post("/api/research/" + action, json={**scope, **kwargs})
    assert response.is_success, response.text
    return response.json()


def test_resume_and_replan(research):
    """跨进程状态重建后按编号取证，改写计划，拒绝无效引用和旧凭证。"""
    client, queue, calls, scope = research
    queue.extend(
        [
            ("plan", {"steps": ["检索", "总结"]}),
            ("find", {"query": ".pdf"}),
            ("move", {"ref": 1, "folder": "危险操作"}),
            ("record", {"finding": "只看文件名", "refs": [1]}),
            ("compare", {"refs": [1, 2], "question": "visual"}),
            ("record", {"finding": "两篇论文都有 visual", "refs": [3, 4]}),
            ("plan", {"steps": ["核对原文"]}),
            ("page", {"ref": 3, "page": 1}),
            ("record", {"finding": "原文可核对", "refs": [5]}),
            ("finish", {"text": "引用错误 [88]", "refs": [5]}),
            ("finish", {"text": "核验完成 [5]", "refs": [5]}),
        ]
    )
    with client() as c:
        c.get("/api/library")
        start = post(c, scope, "start", text="对比")
        state = post(c, scope, "step", revision=start["revision"])
        assert (
            c.post(
                "/api/research/step", json={**scope, "revision": start["revision"]}
            ).status_code
            == 409
        )
        assert not post(c, {**scope, "thread": str(uuid4())}, "status")
        assert not post(c, {**scope, "session": str(uuid4())}, "status")
        post(c, scope, "step", revision=state["revision"])
    with client() as c:
        c.get("/api/library")
        state = post(c, scope, "status")
        assert state["used"] == 2
        while queue:
            state = post(c, scope, "step", revision=state["revision"])
        assert state["done"] and len(state["items"]) == 3
        assert len(calls) == 11 and calls[-1]["notes"][1]["refs"] == [5]
        assert calls[-1]["observations"][4]["result"][0]["quote"]
        assert not post(c, scope, "status")
        row = c.post("/api/history", json=scope).json()[0]
        assert row["report"]["progress"]["log"].count("需调整工具调用") == 3
        assert row["answer"] == state["markdown"] and "alpha.pdf" in row["answer"]


def test_budget_and_failure(research):
    """失败请求也消耗预算，断线后可恢复，最后一步不允许继续搜索。"""
    client, queue, calls, scope = research
    queue.extend([LLMError("连接失败")] + [("find", {"query": "a"})] * 7)
    with client() as c:
        assert (
            c.post(
                "/api/research/start", json={**scope, "text": "x", "budget": 33}
            ).status_code
            == 422
        )
        state = post(c, scope, "start", text="研究", budget=8)
        assert (
            c.post("/api/research/start", json={**scope, "text": "重复"}).status_code
            == 400
        )
        assert (
            c.post(
                "/api/research/step", json={**scope, "revision": state["revision"]}
            ).status_code
            == 400
        )
        state = post(c, scope, "status")
        assert state["used"] == 1
        while queue:
            state = post(c, scope, "step", revision=state["revision"])
        assert "上限" in state["text"] and len(calls) == 8
        assert set(calls[-1]["tools"]) == {"finish"}


def test_cancel_and_clear(research):
    """结束和清空均不触发模型，清空后无法从检查点恢复。"""
    client, _, calls, scope = research
    with client() as c:
        state = post(c, scope, "start", text="取消")
        assert (
            "已停止"
            in post(c, scope, "step", revision=state["revision"], cancel=True)["text"]
        )
        post(c, scope, "start", text="清空")
        assert c.post("/api/clear", json=scope).is_success
        assert not post(c, scope, "status")
        assert calls == []


def test_observation_compression():
    """只压缩模型输入，未引用的旧段落仍保留在检查点内。"""
    run = Research("调研", [], [], 16)
    run.sources = [
        {"ref": 1, "name": "a.pdf", "quote": "原文", "page": 1, "id": "private"}
    ]
    run.observations = [{"tool": "page", "refs": [1], "detail": "a.pdf"}] + [
        {"tool": "error", "detail": "重试"}
    ] * 3
    view = run.context()["observations"][0]["result"][0]
    assert "quote" not in view and "id" not in view
    assert run.snapshot()["sources"][0]["quote"] == "原文"
