"""Web 写操作与论文对话，所有路由共享当前工作台的索引和文件编号。"""

from collections.abc import Callable
from pathlib import Path
from threading import RLock
from time import monotonic
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from src.agent.loop import Run
from src.llm import create_provider
from src.llm.settings import configured_provider, history_key
from src.retrieval.search import Mode, Search
from src.services.files import Move, import_copy
from src.services.library import Library
from src.services.reading import read, retrieve
from src.storage.dialogue import Dialogue
from src.web.markdown import render_answer
from src.web.research import research_routes

MAX_UPLOAD = 64 * 1024 * 1024


class Preview(BaseModel):
    """客户端只能选择资料编号及单层目录名。"""

    id: str
    folder: str = Field(min_length=1, max_length=100)


class Session(BaseModel):
    """会话名称限定在独立的 Web 命名空间。"""

    session: UUID
    thread: UUID | None = None
    provider: str | None = None


class Question(Session):
    """兼容旧版单轮接口的授权字段。"""

    text: str = Field(min_length=1, max_length=1000)
    consent: bool = False


def actions(
    store: Callable[[bool], Library],
    files: dict[str, Path],
    lock: RLock,
    root: Path,
    db: Path,
    profile: Callable,
) -> APIRouter:
    """构建可单独装配的文件管理与对话接口。

    Args:
        store: 资料库工厂。
        files: 服务器分配的文件编号。
        lock: 保护共享索引及文件映射。
        root: 上传副本根目录。
        db: 会话存储目录。
        profile: 桌面模型配置入口。
    Returns:
        工作台操作路由。
    """
    router = APIRouter(prefix="/api")
    pending: dict[str, tuple[float, str, Move, tuple[Dialogue, str] | None]] = {}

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
        return prepare(body)

    def prepare(body: Preview, record: tuple[Dialogue, str] | None = None):
        """仅由服务端绑定会话，单独预览不写入对话。"""
        with lock:
            for key in list(pending):
                if pending[key][0] <= monotonic():
                    del pending[key]
            source = files.get(body.id)
            if source is None:
                raise HTTPException(404, "请刷新资料库")
            action = Move.prepare(source, body.folder)
            token = uuid4().hex
            pending[token] = (monotonic() + 120, body.id, action, record)
            return {"token": token, "source": str(source), "target": str(action.target)}

    @router.post("/moves/{token}")
    def resolve(token: str, confirm: bool = False):
        """无明确确认则撤销；确认编号无论成功失败都不重复使用。"""
        with lock:
            entry = pending.pop(token, None)
            if not entry or entry[0] <= monotonic():
                raise HTTPException(409, "计划已过期，请重新预览")
            _, key, action, record = entry
            if confirm:
                if files.get(key) != action.source:
                    raise HTTPException(409, "源文件已改变")
                action.apply(store(action.source.suffix.lower() != ".pdf").index)
                files[key] = action.target
            if record:
                session, turn = record
                session.complete(
                    turn, ("已移动 " if confirm else "已取消移动 ") + action.source.name
                )
            return {"moved": confirm}

    def dialogue(body: Session, selected=None) -> Dialogue:
        """按客户端会话和模型隔离本地记录。"""
        suffix = "-" + body.thread.hex if body.thread else ""
        if body.provider == "agent" and selected is None:
            selected = profile()
        return Dialogue(
            db,
            "web-" + body.session.hex + suffix,
            selected.identity() if selected else history_key(body.provider),
        )

    router.include_router(research_routes(dialogue, profile, store, files, lock))

    @router.post("/threads")
    def threads(body: Session):
        """按浏览器身份获取当前模型的会话目录。"""
        return dialogue(body.model_copy(update={"thread": None})).threads()

    @router.post("/history")
    def history(body: Session):
        """恢复当前会话完整历史。"""
        return [
            {
                **row,
                "html": render_answer(row.get("report", {}).get("text", row["answer"])),
            }
            for row in dialogue(body).history()
        ]

    @router.post("/clear")
    def clear(body: Session):
        """清除当前会话全部模型的本地记录。"""
        dialogue(body).clear()
        return {"cleared": True}

    # 每次推进消费旧令牌，防止重复点击或重放产生额外计费。
    runs: dict[str, tuple[float, Run, Dialogue, str]] = {}

    def advance(run: Run, session: Dialogue, turn: str):
        """执行一步并签发下一步凭证，移动提案交给独立的人工确认接口。"""
        event = run.step(store, files, lock)
        if "proposal" in event:
            event["move"] = prepare(Preview(**event.pop("proposal")), (session, turn))
            event["done"] = True
            session.complete(turn, "已提出移动建议，实际操作需单独确认。")
        elif event.get("done"):
            event["html"] = render_answer(event["text"])
            session.complete(
                turn,
                event["text"]
                + "".join(
                    f"\n[{i['ref']}] {i['name']} {i['quote']}" for i in event["items"]
                ),
            )
        else:
            with lock:
                for key in list(runs):
                    if runs[key][0] <= monotonic():
                        del runs[key]
                if len(runs) >= 64:
                    runs.pop(next(iter(runs)))
                token = uuid4().hex
                runs[token] = (monotonic() + 180, run, session, turn)
                event["next"] = token
        return event

    @router.post("/assistant")
    def start(body: Question):
        """发送即启动本轮 Agent，模型和历史在本次执行期间固定。"""
        if not body.provider:
            body = body.model_copy(update={"provider": "agent"})
        selected = profile() if body.provider == "agent" else None
        model = (
            selected.client()
            if selected
            else create_provider(configured_provider(body.provider))
        )
        session = dialogue(body, selected)
        history, memory = session.context(body.text)
        turn = session.append(body.text, "任务尚未完成或已中断。")
        event = advance(Run(body.text, history, model, memory), session, turn)
        event["compressed"] = bool(memory)
        return event

    @router.post("/assistant/{token}")
    def resume(token: str, stop: bool = False):
        """消费一次性凭证，客户端不能伪造观察结果。"""
        with lock:
            entry = runs.pop(token, None)
        if not entry or entry[0] <= monotonic():
            raise HTTPException(409, "任务已结束或过期")
        if stop:
            entry[2].complete(entry[3], "已停止")
            return {"done": True}
        return advance(entry[1], entry[2], entry[3])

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
