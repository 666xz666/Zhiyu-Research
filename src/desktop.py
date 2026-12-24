"""独立桌面服务入口。仅通过父进程管道公布临时访问地址。"""

import os
import secrets
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Thread
from typing import Literal
from uuid import UUID, uuid4

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.config import DATA_HOME, INDEX, MODELS
from src.embeddings.onnx import OnnxEncoder
from src.web.server import STATIC
from src.workspace.native import FolderPicker
from src.workspace.routes import workspace


class Preferences(BaseModel):
    """仅保存界面偏好，不持久化网络授权与密钥。"""

    theme: Literal["auto", "light", "dark"] = "auto"
    glass: Literal["on", "off"] = "on"


class Profile(Preferences):
    """不同启动端口复用同一桌面会话编号。"""

    session: UUID = Field(default_factory=uuid4)


def desktop_app(
    token: str,
    assets: Path,
    home: Path = DATA_HOME,
    *,
    choose=None,
    encoder=OnnxEncoder,
) -> FastAPI:
    """将完整 API 和静态资源限制在一次启动的随机路径下。

    Args:
        token: 本进程生成的高熵路径段。
        assets: 构建后的静态文件目录。
        home: 桌面应用可写目录。
        choose: 原生选择器入口。
        encoder: 测试或宿主的编码器工厂。
    Returns:
        带访问边界的 ASGI 应用。
    """
    prefix = "/" + token
    home.mkdir(parents=True, exist_ok=True)
    path = home / "desktop.json"
    template = (
        (assets / "index.html")
        .read_text(encoding="utf8")
        .replace('"/static/', f'"{prefix}/static/')
    )

    def save(profile: Profile) -> None:
        """在同一文件系统内原子替换偏好文件。"""
        with NamedTemporaryFile("w", dir=home, delete=False, encoding="utf8") as stream:
            stream.write(profile.model_dump_json())
        Path(stream.name).replace(path)

    if not path.exists():
        save(Profile())

    def homepage(space: str) -> str:
        """客户端初始化只读取受限枚举与随机会话号。"""
        profile = Profile.model_validate_json(path.read_bytes())
        return template.replace(
            "<html ",
            f'<html data-space="{space}" data-session="{profile.session}" data-appearance="{profile.theme}" data-glass="{profile.glass}" ',
            1,
        )

    app = workspace(
        home,
        assets,
        INDEX if home == DATA_HOME else home / "indexes",
        MODELS if home == DATA_HOME else home / "models",
        homepage,
        choose or (lambda _: None),
        encoder=encoder,
    )

    @app.post("/api/preferences")
    def preferences(body: Preferences):
        """仅桌面进程提供偏好同步，浏览器版继续使用本地存储。"""
        profile = Profile.model_validate_json(path.read_bytes())
        save(Profile(session=profile.session, **body.model_dump()))
        return {"ok": True}

    @app.middleware("http")
    async def authenticate(request, call_next):
        """未携带随机路径的访问一律拒绝，不把地址写入访问日志。"""
        path = request.scope["path"]
        if not path.startswith(prefix + "/"):
            return HTMLResponse(status_code=404)
        request.scope["path"] = path[len(prefix) :]
        request.scope["raw_path"] = request.scope["path"].encode()
        response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    return app


def run() -> None:
    """绑定本机空闲端口，父进程关闭标准输入时结束服务。"""
    if not os.getenv("MULTIMODAL_HOME"):
        raise RuntimeError("桌面启动器未指定数据目录")
    token = secrets.token_urlsafe(32)
    picker = FolderPicker()
    app = desktop_app(token, STATIC.parent / "dist", choose=picker.select)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        access_log=False,
        log_level="error",
        proxy_headers=False,
        ws="none",
        http="h11",
        loop="asyncio",
    )
    server = uvicorn.Server(config)

    def monitor() -> None:
        """只依赖跨平台标准管道，父进程异常退出也会触发 EOF。"""
        picker.listen(sys.stdin.buffer)
        server.should_exit = True

    with config.bind_socket() as sock:
        Thread(target=monitor, daemon=True).start()
        print(f"http://127.0.0.1:{sock.getsockname()[1]}/{token}/", flush=True)
        server.run(sockets=[sock])


if __name__ == "__main__":
    run()
