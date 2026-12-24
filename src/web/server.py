"""仅监听回环地址的本地资料库，浏览器只能引用服务端分配的文件编号。"""

from collections.abc import Callable
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import RLock
from uuid import uuid4

import pymupdf
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.agent.core import execute, plan
from src.agent.workspace import registry
from src.parsers.visuals import visual
from src.retrieval.search import Mode, Search
from src.services.library import Library

STATIC = Path(__file__).parent / "static"


class Query(BaseModel):
    """只接收查询文本与媒体类型。"""

    text: str = Field(min_length=1, max_length=1000)
    images: bool = False


def create_app(library: Callable[[bool], Library], assets: Path = STATIC) -> FastAPI:
    """创建独立 Web 实例，按需加载索引和模型。

    Args:
        library: 现有资料库构造入口。
        assets: 前端源码目录或独立构建产物。
    Returns:
        仅注册只读任务的本地应用。
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    store = lru_cache(maxsize=2)(library)
    lock = RLock()
    files = {}
    tools = registry(store)

    @app.middleware("http")
    async def local(request: Request, call_next):
        """阻止跨站请求和非本机 Host，限制静态资源来源。"""
        if (
            request.url.hostname != "127.0.0.1"
            or request.headers.get("sec-fetch-site", "none")
            not in {"none", "same-origin"}
            or request.headers.get("origin", str(request.base_url).rstrip("/"))
            != str(request.base_url).rstrip("/")
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; object-src 'none'"
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health():
        """供桌面启动器检测服务就绪状态，无需加载模型。"""
        return {"status": "ready"}

    @app.get("/")
    def home():
        """返回静态工作台。"""
        return FileResponse(assets / "index.html")

    @app.get("/api/library")
    def catalog():
        """刷新编号映射，忽略失效路径和符号链接。"""
        with lock:
            rows = []
            fresh = {}
            old = {p: k for k, p in files.items()}
            for images in (False, True):
                for path, meta in sorted(store(images).index.catalog().items()):
                    if not path.is_file() or path.resolve() != path:
                        continue
                    key = old.get(path) or uuid4().hex
                    fresh[key] = path
                    rows.append(
                        {
                            "id": key,
                            "images": images,
                            "name": path.name,
                            "title": meta.get("title") or path.name,
                            "authors": meta.get("authors", ""),
                            "abstract": meta.get("abstract", ""),
                        }
                    )
            files.clear()
            files.update(fresh)
            return rows

    @app.post("/api/search")
    def search(query: Query):
        """返回匹配编号和定位页码，文字检索使用混合排序。"""
        with lock:
            lib = store(query.images)
            keys = {v: k for k, v in files.items()}
            hits = (
                lib.search(query.text, 20)
                if query.images
                else Search(lib).search(query.text, 20, Mode.HYBRID)
            )
            return [
                {
                    "id": keys[h.path],
                    "page": h.passage.page,
                    "excerpt": h.passage.text[:280],
                }
                for h in hits
                if h.path in keys
            ]

    @app.post("/api/agent")
    def agent(query: Query):
        """执行本地只读计划，不调用云端。"""
        with lock:
            try:
                steps = plan(query.text, tools)
                return [
                    {"tool": s.tool, "text": r.text}
                    for s, r in zip(steps, execute(steps, tools))
                ]
            except (ValueError, RuntimeError, OSError) as exc:
                raise HTTPException(400, str(exc)) from None

    @app.get("/api/preview/{key}")
    def preview(key: str, page: int = 1, small: bool = False):
        """只返回重新编码的像素，响应头提供物理总页数。"""
        with lock:
            path = files.get(key)
            if not path or path.resolve() != path or not path.is_file():
                raise HTTPException(404)
            try:
                pdf = path.suffix.lower() == ".pdf"
                pages = 1
                if pdf:
                    with pymupdf.open(path) as doc:
                        pages = len(doc)
                img = visual(path, page if pdf else None)
                if small:
                    img.thumbnail((480, 480))
                buf = BytesIO()
                img.save(buf, format="JPEG", quality=87)
                return Response(
                    buf.getvalue(),
                    media_type="image/jpeg",
                    headers={"X-Pages": str(pages)},
                )
            except (ValueError, RuntimeError, OSError):
                raise HTTPException(400, "无法预览该页") from None

    app.mount("/static", StaticFiles(directory=assets))
    return app
