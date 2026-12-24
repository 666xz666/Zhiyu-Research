"""宿主专用接口。每个库使用独立工作台实例，旧请求始终绑定提交时的库。"""

from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI
from pydantic import BaseModel, Field

from src.embeddings.onnx import OnnxEncoder
from src.services.library import open_library
from src.web.server import create_app
from src.workspace.catalog import Catalog, originals
from src.workspace.models import NAMES
from src.workspace.profiles import Profiles


class Create(BaseModel):
    """仅接受资料库显示名称。"""

    name: str = Field(min_length=1, max_length=48)


class Selection(BaseModel):
    """已登记的资料库编号。"""

    space: str


class Folder(Selection):
    """首次授权票据或已保存来源的序号。"""

    ticket: str | None = None
    position: int | None = Field(default=None, ge=0)


class ModelAction(BaseModel):
    """只允许对清单内的模型执行维护。"""

    action: Literal["download", "verify", "reset"]
    kind: Literal["bge", "siglip", "ranker"]


class Source(BaseModel):
    """限制可用下载站点。"""

    mirror: Literal["auto", "modelscope", "huggingface"]


def workspace(
    home: Path,
    assets: Path,
    db: Path,
    models: Path,
    homepage: Callable,
    choose: Callable,
    encoder=OnnxEncoder,
) -> FastAPI:
    """构建桌面宿主和隔离的资料库路由。

    Args:
        home: 应用数据目录。
        assets: 前端资源。
        db: 默认索引目录。
        models: 模型缓存。
        homepage: 注入当前库标识的渲染函数。
        choose: 原生目录选择回调。
        encoder: 可替换的本地编码器。
    Returns:
        具有桌面专用管理端点的工作台。
    """
    manager = Catalog(home, models)
    config = manager.config
    cache = manager.models
    profiles = Profiles(home)
    spaces = {}
    tickets = {}

    @lru_cache(maxsize=2)
    def shared(images: bool):
        """不同库只共享不可变权重，不共享向量集合。"""
        return encoder(images, resolve=cache.resolve)

    def make(key: str) -> FastAPI:
        root = home if key == "default" else home / "spaces" / key
        directory = db if key == "default" else root / "indexes"

        def library(images: bool):
            return open_library(images, directory, shared)

        return create_app(
            library,
            assets,
            root=root / "library",
            db=directory,
            homepage=lambda: homepage(config.active),
            profile=profiles.active,
        )

    app = spaces["default"] = make("default")

    app.include_router(profiles.routes())

    def mount(key: str):
        """每个独立路径绑定固定服务，避免切换时串库。"""
        if key != "default" and key not in spaces:
            if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
                raise ValueError("资料库标识无效")
            child = spaces[key] = make(key)
            app.mount("/spaces/" + key, child)
            app.state.cleanup.append(child.state.jobs.shutdown)

    for key in config.spaces:
        mount(key)
    app.state.cleanup.append(manager.pool.shutdown)

    @app.get("/api/desktop")
    def state():
        """返回当前库和模型状态，不暴露原生选择授权票据。"""
        with manager.lock:
            return {
                "active": config.active,
                "spaces": config.spaces,
                "models": cache.inspect(),
                "root": str(models),
                "mirror": config.mirror,
                "progress": manager.progress,
            }

    @app.post("/api/desktop/create")
    def create(body: Create):
        """新建后切换，默认库不受影响。"""
        with manager.lock:
            key = manager.create(body.name)
            mount(key)
            return switch(Selection(space=key))

    @app.post("/api/desktop/switch")
    def switch(body: Selection):
        """切换只影响下次首页加载。"""
        with manager.lock:
            if body.space not in spaces:
                raise ValueError("未知资料库")
            config.active = body.space
            manager.save()
            return {"active": body.space}

    @app.post("/api/desktop/pick")
    def pick(body: Selection):
        """仅原生选择器决定授权范围，预览通过后再签发一次性票据。"""
        if body.space != config.active:
            raise ValueError("请重新加载当前资料库")
        path = choose("source")
        if not path:
            return None
        folder = path.resolve(strict=True)
        files = originals(folder)
        pdf = sum(p.suffix.lower() == ".pdf" for p in files)
        with manager.lock:
            tickets.clear()
            token = uuid4().hex
            tickets[token] = (body.space, folder, monotonic() + 120)
        return {
            "ticket": token,
            "path": str(folder),
            "papers": pdf,
            "images": len(files) - pdf,
        }

    @app.post("/api/desktop/index")
    def index(body: Folder):
        """只接受当前库的授权票据或之前确认的来源序号。"""
        with manager.lock:
            if body.space != config.active:
                raise ValueError("资料库已切换")
            folders = config.spaces[body.space].folders
            if body.ticket:
                entry = tickets.pop(body.ticket, None)
                if not entry or entry[0] != body.space or entry[2] < monotonic():
                    raise ValueError("目录授权已失效，请重新选择")
                folder = entry[1]
            elif body.position is not None and body.position < len(folders):
                folder = folders[body.position]
            else:
                raise ValueError("请先选择目录")
            target = spaces[body.space].state
            manager.submit(
                lambda: manager.index(folder, target.store, target.index_lock)
            )
            if folder not in folders:
                folders.append(folder)
                manager.save()
        return {"ok": True}

    @app.post("/api/desktop/mirror")
    def mirror(body: Source):
        """仅在内置来源间切换，不接受自定义 URL。"""
        with manager.lock:
            cache.source = config.mirror = body.mirror
            manager.save()
        return {"ok": True}

    @app.post("/api/desktop/reuse")
    def reuse():
        """只读复用本机目录，验证失败时保留原配置。"""
        folder = choose("models")
        if not folder:
            return None

        def link():
            names = cache.link(folder.resolve(strict=True))
            manager.save()
            return "已核验并复用 " + "、".join(names)

        manager.submit(link)
        return {"ok": True}

    @app.post("/api/desktop/model")
    def model(body: ModelAction):
        """后台校验、补齐缺失文件或恢复默认目录。"""
        kind = body.kind

        def work():
            if body.action == "reset":
                with cache.lock:
                    cache.external.pop(kind, None)
                manager.save()
                return "已切回受管缓存，外部文件保留"
            for name in cache.names(kind):
                label = f"{NAMES[kind]} · {name}"
                manager.update("正在校验 " + label, 0, 0)
                cache.resolve(
                    kind,
                    name,
                    lambda n, total, label=label: manager.update(
                        "正在下载 " + label, n, total
                    ),
                    download=body.action == "download",
                )
            return NAMES[kind] + " · 文件校验通过"

        manager.submit(work)
        return {"ok": True}

    return app
