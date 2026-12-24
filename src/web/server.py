"""仅监听回环地址的本地资料库，浏览器只能引用服务端分配的文件编号。"""

from collections.abc import Callable
from contextlib import asynccontextmanager
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import RLock
from uuid import NAMESPACE_URL, uuid5

import pymupdf
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.agent.core import execute, plan
from src.agent.workspace import registry
from src.config import DATA_HOME, INDEX
from src.llm.base import LLMError
from src.parsers.visuals import visual
from src.retrieval.search import Mode, Search
from src.services.jobs import Jobs
from src.services.library import Library
from src.storage.workspace import Records
from src.web.actions import actions
from src.web.catalog import Annotation
from src.web.organize import organize
from src.web.tasks import tasks

STATIC = Path(__file__).parent / "static"


class Query(BaseModel):
    """只接收查询文本与媒体类型。"""

    text: str = Field(min_length=1, max_length=1000)
    images: bool = False
    mode: Mode = Mode.HYBRID
    limit: int | None = Field(default=20, ge=1)


def create_app(
    library: Callable[[bool], Library],
    assets: Path = STATIC,
    *,
    root: Path = DATA_HOME / "library",
    db: Path = INDEX,
    homepage: Callable[[], str] | None = None,
    profile: Callable = lambda: None,
) -> FastAPI:
    """创建独立 Web 实例，按需加载索引和模型。

    Args:
        library: 现有资料库构造入口。
        assets: 前端源码目录或独立构建产物。
        root: 受管副本目录。
        profile: 当前桌面模型配置快照。
        db: 对话存储目录。
    Returns:
        绑定当前工作台的本地应用。
    """
    jobs = Jobs()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """工作台关闭时回收执行器。"""
        try:
            yield
        finally:
            for close in app.state.cleanup:
                close()
            jobs.shutdown()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    store = lru_cache(maxsize=2)(library)
    lock = RLock()
    app.state.cleanup = []
    app.state.jobs = jobs
    app.state.store = store
    app.state.index_lock = lock
    files = {}
    records = Records(db)
    tools = registry(store)

    app.include_router(organize(store, files, lock, records))
    app.include_router(tasks(store, files, lock, jobs, records, profile))
    app.include_router(actions(store, files, lock, root, db, profile))

    @app.exception_handler(ValueError)
    @app.exception_handler(LLMError)
    @app.exception_handler(OSError)
    @app.exception_handler(RuntimeError)
    async def failure(request: Request, error: Exception):
        """对外仅展示业务错误，避免回传技术栈和网络响应。"""
        detail = (
            str(error)
            if isinstance(error, (ValueError, LLMError))
            else "处理失败，请检查文件格式、权限和模型配置"
        )
        return JSONResponse({"detail": detail}, status_code=400)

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
        # 写操作和计费请求必须由同源应用主动发起，普通表单无法附加该请求头。
        if (
            request.method == "POST"
            and request.url.path not in {"/api/search", "/api/agent"}
            and request.headers.get("x-zhiyu") != "workspace"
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
        return (
            HTMLResponse(homepage())
            if homepage
            else FileResponse(assets / "index.html")
        )

    @app.get("/api/library")
    def catalog():
        """刷新编号映射，忽略失效路径和符号链接。"""
        with lock:
            rows = []
            fresh = {}
            notes = records.read("annotations")
            for images in (False, True):
                for path, meta in sorted(store(images).index.catalog().items()):
                    if not path.is_file() or path.resolve() != path:
                        continue
                    # SHA-256 指纹随文件移动保持不变；无指纹的旧索引按路径回退。
                    stamp = meta.get("stamp", "")
                    identity = stamp if len(stamp) == 64 else str(path)
                    key = uuid5(NAMESPACE_URL, f"{images}:{identity}").hex
                    fresh[key] = path
                    rows.append(
                        {
                            "id": key,
                            "images": images,
                            "name": path.name,
                            "folder": path.parent.name,
                            "arxiv": meta.get("arxiv", ""),
                            "year": meta.get("year", ""),
                            "doi": meta.get("doi", ""),
                            "venue": meta.get("venue", ""),
                            "title": meta.get("title") or path.name,
                            "authors": meta.get("authors", ""),
                            "abstract": meta.get("abstract", ""),
                            **notes.get(key, {}),
                        }
                    )
            files.clear()
            files.update(fresh)
            return rows

    @app.post("/api/annotation/{key}")
    def annotate(key: str, body: Annotation):
        """仅允许标注当前资料库已登记的论文。"""
        with lock:
            if key not in files or files[key].suffix.lower() != ".pdf":
                raise HTTPException(404, "论文已失效，请刷新")
            if not body.title.strip():
                raise ValueError("标题不可为空")
            records.save("annotations", key, body.model_dump())
            return body

    @app.post("/api/search")
    def search(query: Query):
        """返回匹配编号和定位页码，文字检索使用混合排序。"""
        with lock:
            lib = store(query.images)
            keys = {v: k for k, v in files.items()}
            limit = min(query.limit or len(files), len(files))
            if not limit:
                return []
            hits = (
                lib.search(query.text, limit)
                if query.images
                else Search(lib).search(query.text, limit, query.mode)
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

    pdf_assets = (
        assets / "pdfjs"
        if assets != STATIC
        else STATIC.parent / "node_modules/pdfjs-dist"
    )
    if pdf_assets.is_dir():
        app.mount("/api/pdfjs", StaticFiles(directory=pdf_assets))

    @app.post("/api/pdf/{key}")
    def document(key: str):
        """只向同源阅读器提供已登记的本地 PDF，不接受任意文件路径。"""
        with lock:
            path = files.get(key)
            if (
                not path
                or path.suffix.lower() != ".pdf"
                or path.resolve() != path
                or not path.is_file()
            ):
                raise HTTPException(404, "原文已不可用")
            return Response(
                path.read_bytes(),
                media_type="application/pdf",
                headers={"Content-Disposition": "attachment"},
            )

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
