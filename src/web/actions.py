"""Web 写操作与论文对话，所有路由共享当前工作台的索引和文件编号。"""

from collections.abc import Callable
from pathlib import Path
from threading import RLock
from time import monotonic
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from src.llm import create_provider
from src.retrieval.search import Mode, Search
from src.services.files import Move, import_copy
from src.services.library import Library
from src.services.reading import read, retrieve
from src.storage.dialogue import Dialogue

MAX_UPLOAD = 64 * 1024 * 1024


class Preview(BaseModel):
    """客户端只能选择资料编号及单层目录名。"""

    id: str
    folder: str = Field(min_length=1, max_length=100)


class Session(BaseModel):
    """会话名称限定在独立的 Web 命名空间。"""

    session: UUID
    provider: str | None = None


class Question(Session):
    """只有本次显式授权时才允许外发文本。"""

    text: str = Field(min_length=1, max_length=1000)
    consent: bool = False


def actions(
    store: Callable[[bool], Library],
    files: dict[str, Path],
    lock: RLock,
    root: Path,
    db: Path,
) -> APIRouter:
    """构建可单独装配的文件管理与对话接口。

    Args:
        store: 资料库工厂。
        files: 服务器分配的文件编号。
        lock: 保护共享索引及文件映射。
        root: 上传副本根目录。
        db: 会话存储目录。
    Returns:
        工作台操作路由。
    """
    router = APIRouter(prefix="/api")
    pending: dict[str, tuple[float, str, Move]] = {}

    def ingest(name: str, data: bytes):
        """在工作线程中串行写入向量库。"""
        with lock:
            path = import_copy(root, name, data, store)
            return {"name": path.name if path else None}

    @router.post("/import")
    async def upload(request: Request, name: str):
        """分块限制请求大小，禁止客户端指定目标路径。"""
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_UPLOAD:
                raise HTTPException(413, "单个文件不能超过 64 MiB")
            data.extend(chunk)
        if not data:
            raise HTTPException(400, "文件为空")
        return await run_in_threadpool(ingest, name, data)

    @router.post("/moves")
    def preview(body: Preview):
        """签发两分钟内有效的单次确认编号。"""
        with lock:
            for key in list(pending):
                if pending[key][0] <= monotonic():
                    del pending[key]
            source = files.get(body.id)
            if source is None:
                raise HTTPException(404, "请刷新资料库")
            action = Move.prepare(source, body.folder)
            token = uuid4().hex
            pending[token] = (monotonic() + 120, body.id, action)
            return {"token": token, "source": str(source), "target": str(action.target)}

    @router.post("/moves/{token}")
    def resolve(token: str, confirm: bool = False):
        """无明确确认则撤销；确认编号无论成功失败都不重复使用。"""
        with lock:
            entry = pending.pop(token, None)
            if not entry or entry[0] <= monotonic():
                raise HTTPException(409, "计划已过期，请重新预览")
            _, key, action = entry
            if confirm:
                if files.get(key) != action.source:
                    raise HTTPException(409, "源文件已改变")
                action.apply(store(action.source.suffix.lower() != ".pdf").index)
                files[key] = action.target
            return {"moved": confirm}

    def dialogue(body: Session) -> Dialogue:
        """按客户端会话和模型隔离本地记录。"""
        return Dialogue(db, "web-" + body.session.hex, body.provider)

    @router.post("/history")
    def history(body: Session):
        """恢复同一提供方最近三轮上下文。"""
        return dialogue(body).recent()

    @router.post("/clear")
    def clear(body: Session):
        """清除当前会话全部模型的本地记录。"""
        dialogue(body).clear()
        return {"cleared": True}

    @router.post("/chat")
    def chat(body: Question):
        """检索并核对回答的引文，网络推理不占用索引锁。"""
        if body.provider is not None and not body.consent:
            raise HTTPException(403, "需要明确同意发送文本")
        session = dialogue(body)
        turns = session.recent()
        query = " ".join([body.text] + [t["question"][:150] for t in turns[-2:][::-1]])
        with lock:
            sources = retrieve(Search(store(False)), query, 3, Mode.HYBRID)
            ids = {v: k for k, v in files.items()}
        model = create_provider(body.provider) if body.provider is not None else None
        claims = read(body.text, sources, model, turns)
        if claims:
            session.append(body.text, " ".join(c.text or c.quote for c in claims))
        return [
            {
                "id": ids.get(c.source.path),
                "name": c.source.path.name,
                "page": c.source.passage.page,
                "text": c.text,
                "quote": c.quote,
            }
            for c in claims
        ]

    return router
