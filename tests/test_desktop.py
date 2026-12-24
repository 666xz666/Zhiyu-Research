"""桌面宿主无需依赖原生 GUI 的协议测试。"""

import json

from fastapi.testclient import TestClient

from src.desktop import desktop_app


def test_desktop_session(tmp_path):
    """启动凭据每次变化，偏好与会话独立于临时端口。"""
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "index.html").write_text('<html lang="zh"><base href="/static/"></html>')
    (assets / "app.js").write_text("test")
    home = tmp_path / "profile"
    with TestClient(
        desktop_app("first", assets, home), base_url="http://127.0.0.1:9998"
    ) as client:
        assert client.get("/api/health").status_code == 404
        assert client.get("/first/api/health").status_code == 200
        assert client.get("/first/static/app.js").text == "test"
        assert "/first/static/" in client.get("/first/").text
        assert client.post("/first/api/preferences", json={}).status_code == 403
        headers = {"X-Zhiyu": "workspace"}
        assert (
            client.post(
                "/first/api/preferences",
                headers=headers,
                json={"theme": "dark", "glass": "off"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/first/api/preferences", headers=headers, json={"theme": "invalid"}
            ).status_code
            == 422
        )
    profile = json.loads((home / "desktop.json").read_text())
    with TestClient(
        desktop_app("second", assets, home), base_url="http://127.0.0.1:9999"
    ) as client:
        assert client.get("/first/").status_code == 404
        html = client.get("/second/").text
        assert profile["session"] in html and 'data-appearance="dark"' in html


def test_isolated_spaces_and_native_folders(tmp_path):
    """同一宿主切换两个真实 Chroma 库，独立索引、不复制且不越过符号链接。"""
    from time import sleep

    import numpy as np
    import pymupdf
    from PIL import Image

    class Encoder:
        def __init__(self, images, resolve):
            self.resolve = resolve

        def texts(self, batch):
            return np.ones((len(batch), 2), dtype=np.float32)

        def image(self, path):
            return self.texts(["image"])

    assets = tmp_path / "static"
    assets.mkdir()
    (assets / "index.html").write_text('<html lang="zh"></html>')
    home = tmp_path / "home"
    source = tmp_path / "source"
    source.mkdir()
    Image.new("RGB", (8, 8)).save(source / "red.png")
    pdf = source / "a.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), "A study on vision and robotics.")
        doc.save(pdf)
    (source / "skip.pdf").symlink_to(pdf)
    data = pdf.read_bytes()

    def client():
        app = desktop_app(
            "token", assets, home, choose=lambda purpose: source, encoder=Encoder
        )
        return TestClient(
            app,
            base_url="http://127.0.0.1:8999",
            headers={"X-Zhiyu": "workspace", "Origin": "http://127.0.0.1:8999"},
        )

    base = "/token/api/desktop"
    with client() as c:
        key = c.post(base + "/create", json={"name": "新资料库"}).json()["active"]
        space = {"space": key}
        assert (
            c.post(base + "/index", json={**space, "path": str(source)}).status_code
            == 400
        )
        selected = c.post(base + "/pick", json=space).json()
        assert selected["papers"] == selected["images"] == 1
        request = {**space, "ticket": selected["ticket"]}
        assert c.post(base + "/index", json=request).status_code == 200
        for _ in range(200):
            progress = c.get(base).json()["progress"]
            if not progress["busy"]:
                break
            sleep(0.02)
        assert "写入 2" in progress["message"]
        assert c.post(base + "/index", json=request).status_code == 400
        assert c.get("/token/api/library").json() == []
        root = f"/token/spaces/{key}/api/"
        assert len(c.get(root + "library").json()) == 2
        assert c.post(root + "search", json={"text": "vision"}).json()[0]["page"] == 1
        assert not (home / "spaces" / key / "library").exists()
        assert pdf.read_bytes() == data
    with client() as c:
        assert c.get(base).json()["active"] == key
        assert key in c.get("/token/").text
        assert len(c.get(root + "library").json()) == 2
        assert c.post(base + "/switch", json={"space": "default"}).status_code == 200
        assert c.get("/token/api/library").json() == []


def test_external_assets_and_integrity(tmp_path, monkeypatch):
    """完整外部目录可只读复用，摘要异常不切换路径。"""
    import hashlib

    import pytest

    from src.embeddings.assets import DIGESTS
    from src.workspace.models import Models

    cache = Models(tmp_path / "cache", {}, "auto")
    folder = tmp_path / "existing" / "bge"
    folder.mkdir(parents=True)
    for name in cache.names("bge"):
        (folder / name).write_bytes(name.encode())
        monkeypatch.setitem(
            DIGESTS, ("bge", name), hashlib.sha256(name.encode()).hexdigest()
        )
    assert cache.link(folder.parent) == ["BGE-M3"]
    assert cache.resolve("bge", "tokenizer.json") == folder / "tokenizer.json"
    assert not cache.root.exists()
    (folder / "tokenizer.json").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="校验失败"):
        cache.resolve("bge", "tokenizer.json")
    assert not next(r for r in cache.inspect() if r["kind"] == "bge")["verified"]


def test_model_download(tmp_path, monkeypatch):
    """模拟受管缓存下载，检查来源选择、进度、失败清理及成功写入。"""
    import hashlib

    import httpx
    import pytest

    from src.embeddings.assets import DIGESTS
    from src.workspace.models import Models

    cache = Models(tmp_path, {}, "modelscope")
    content = b"model"
    key = ("bge", "tokenizer.json")
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setitem(DIGESTS, key, hashlib.sha256(content).hexdigest())
    received = []
    from contextlib import contextmanager

    @contextmanager
    def stream(method, url, **kwargs):
        assert url.startswith("https://modelscope.cn/")
        yield httpx.Response(200, content=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "stream", stream)
    payload = b"invalid"
    with pytest.raises(RuntimeError):
        cache.resolve(*key)
    assert not list((tmp_path / "bge").iterdir())
    payload = content
    result = cache.resolve(*key, progress=lambda n, total: received.append((n, total)))
    assert result.read_bytes() == content
    assert received[-1] == (5, 5)
