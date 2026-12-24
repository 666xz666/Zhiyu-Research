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
