"""隔离验证会话持久化、按需压缩与逐步工具调用。"""

import sqlite3
from threading import RLock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.agent.loop import LIMIT, Run
from src.llm import PROVIDERS
from src.llm.base import Completion
from src.storage.dialogue import Dialogue
from src.web.server import create_app


def test_context_budget(tmp_path):
    """迁移旧表，预算内不截断，超限后仍能从早期记录召回关键词。"""
    with sqlite3.connect(tmp_path / "dialogue.sqlite3") as db:
        db.execute(
            "CREATE TABLE turns(name TEXT,provider TEXT,question TEXT,answer TEXT)"
        )
        db.execute("INSERT INTO turns VALUES ('test','','目标','综述')")
    history = Dialogue(tmp_path, "test", None)
    history.append("早期", "a" * 900 + "丹顶鹤" + "b" * 700)
    for i in range(12):
        history.append(str(i), "c" * 850)
    full = history.history()
    size = sum(len(row["question"]) + len(row["answer"]) + 32 for row in full)
    assert history.context("丹顶鹤", size) == (full, [])
    recent, memory = history.context("丹顶鹤", size - 1)
    assert memory[0] == full[0]
    assert any("丹顶鹤" in row["answer"] for row in memory)
    assert recent[-1] == full[-1]
    assert (
        sum(len(row["question"]) + len(row["answer"]) + 32 for row in recent + memory)
        < size
    )
    assert Dialogue(tmp_path, "test", None).history() == full
    assert len(full) == 14
    assert not Dialogue(tmp_path, "test", "stub").history()


def test_loop_guard():
    """模型不能执行确认操作，重复异常调用受总步数约束。"""

    class Invalid:
        def generate(self, *args):
            return Completion({"tool": "confirm", "args": {}})

    run = Run("test", [], Invalid())
    for _ in range(LIMIT - 1):
        assert not run.step(None, {}, RLock())["items"]
    with pytest.raises(ValueError, match="上限"):
        run.step(None, {}, RLock())


def test_feedback(tmp_path, monkeypatch):
    """按真实观察动态选择工具，验证会话隔离、一次性令牌与停止。"""

    class Model:
        def generate(self, system, data, max_tokens):
            assert str(tmp_path) not in str(data)
            observations = data["observations"]
            if not observations:
                return Completion({"tool": "find", "args": {"query": "Cedar"}})
            item = observations[0]["result"][0]
            assert "id" not in item
            return Completion(
                {
                    "tool": "finish",
                    "args": {"text": item["name"], "refs": [item["ref"]]},
                }
            )

    monkeypatch.setitem(PROVIDERS, "stub", Model)
    path = tmp_path / "Cedar.pdf"
    path.write_bytes(b"test")

    class Index:
        def catalog(self):
            return {} if self.images else {path: {}}

    class Library:
        def __init__(self, images):
            self.index = Index()
            self.index.images = images

    app = create_app(Library, db=tmp_path)
    with TestClient(
        app, base_url="http://127.0.0.1", headers={"X-Zhiyu": "workspace"}
    ) as c:
        c.get("/api/library")
        body = {
            "session": str(uuid4()),
            "thread": str(uuid4()),
            "text": "查资料",
            "provider": "stub",
        }
        assert c.post("/api/assistant", json=body).status_code == 403
        body["consent"] = True

        def start():
            return (
                "/api/assistant/" + c.post("/api/assistant", json=body).json()["next"]
            )

        url = start()
        assert c.post(url).json()["text"] == path.name
        assert c.post(url).status_code == 409
        assert not c.post("/api/history", json={**body, "thread": str(uuid4())}).json()
        assert len(c.post("/api/threads", json=body).json()) == 1
        assert c.post(start() + "?stop=true").json()["done"]
        assert c.post("/api/history", json=body).json()[-1]["answer"] == "已停止"
        body.update(provider=None, text="把 Cedar.pdf 移到 待读")
        event = c.post(start()).json()
        token = event["move"]["token"]
        assert path.exists()
        assert not c.post("/api/moves/" + token).json()["moved"]
        assert "已取消" in c.post("/api/history", json=body).json()[0]["answer"]


def test_model_context_and_restore(tmp_path, monkeypatch):
    """按实际模型输入验证超限触发以及重启后的原文恢复。"""
    seen = []

    class Model:
        def generate(self, system, data, max_tokens):
            seen.append(data)
            return Completion({"tool": "finish", "args": {"text": "答" * 2000}})

    monkeypatch.setitem(PROVIDERS, "stub", Model)
    body = {
        "session": str(uuid4()),
        "thread": str(uuid4()),
        "provider": "stub",
        "consent": True,
    }

    def client():
        return TestClient(
            create_app(lambda _: None, db=tmp_path),
            base_url="http://127.0.0.1",
            headers={"X-Zhiyu": "workspace"},
        )

    with client() as c:
        for i in range(8):
            event = c.post("/api/assistant", json={**body, "text": f"问题{i}"}).json()
            assert event["compressed"] == (i >= 6)
        assert len(seen[5]["history"]) == 5
        assert seen[6]["older_excerpts"][0]["question"] == "问题0"
    with client() as c:
        history = c.post("/api/history", json=body).json()
        assert len(history) == 8 and all(len(t["answer"]) == 2000 for t in history)
        assert not c.post("/api/threads", json={**body, "session": str(uuid4())}).json()


def test_markdown_reply(tmp_path, monkeypatch):
    """即时和历史回复使用一致的排版，原文可恢复且不加载外部资源。"""
    text = """## 对比

| 模型 | 结果 |
| --- | --- |
| **A** | 89 |

```python
print(1)
```

<script>alert(1)</script> ![外部](https://example.org/x)
[本机](/api/library) [网页](https://example.org) [危险](javascript:alert(1))
"""

    class Model:
        def generate(self, *args):
            return Completion({"tool": "finish", "args": {"text": text}})

    monkeypatch.setitem(PROVIDERS, "stub", Model)
    body = {
        "session": str(uuid4()),
        "provider": "stub",
        "consent": True,
        "text": "对比",
    }
    with TestClient(
        create_app(lambda _: None, db=tmp_path),
        base_url="http://127.0.0.1",
        headers={"X-Zhiyu": "workspace"},
    ) as c:
        event = c.post("/api/assistant", json=body).json()
        row = c.post("/api/history", json=body).json()[0]
        assert event["text"] == row["answer"] == text.strip()
        html = event["html"]
        assert html == row["html"]
        assert all(
            tag in html
            for tag in ("<h2>", "<strong>", "<table>", "<pre>", "&lt;script&gt;")
        )
        assert not any(
            tag in html for tag in ("<img", "<script", 'href="/', 'href="javascript:')
        )
        assert 'rel="noopener noreferrer"' in html
