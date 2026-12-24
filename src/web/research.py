"""深度调研接口。按步推进，关闭界面后不会在后台持续产生费用。"""

from threading import RLock
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.agent.research import Research
from src.llm import create_provider
from src.llm.settings import configured_provider
from src.storage.research import Checkpoints
from src.web.markdown import render_answer


class Scope(BaseModel):
    """模型身份始终来自服务端配置。"""

    session: UUID
    thread: UUID | None = None
    provider: str = Field(default="agent", frozen=True, pattern="^agent$")


class Start(Scope):
    """预算由用户设置，模型不能提升。"""

    text: str = Field(min_length=1, max_length=1000)
    budget: int = Field(default=16, ge=8, le=32, strict=True)


class Continue(Scope):
    """继续和结束操作均校验服务端签发的版本。"""

    revision: str
    cancel: bool = False


def report(run: Research, event: dict) -> str:
    """合并最终回答、阶段结论和引用，历史记录可脱离运行状态阅读。"""
    parts = [event["text"]]
    refs = {i["ref"]: i for i in event["items"]}
    if run.notes:
        parts.append("### 调研记录")
    for note in run.notes:
        marks = " ".join(f"[{i}]" for i in note["refs"]) or "（缺少原文依据）"
        parts.append(f"**{note['step']}** · {note['finding']} {marks}")
        refs.update({i: run.sources[i - 1] for i in note["refs"]})
    if run.pending:
        parts.append("未完成问题：" + "、".join(run.pending))
    if not refs:
        parts.append("本轮未提供可核对的原文引用，结论尚未验证。")
    event["items"] = list(refs.values())
    return "\n\n".join(parts)


def research_routes(dialogue, profile, store, files, lock) -> APIRouter:
    """装配可重入的工作流。并发保护只围绕状态切换，不跨模型网络请求持锁。"""
    router = APIRouter(prefix="/research")
    guard = RLock()
    running = set()

    @router.post("/start")
    def start(body: Start):
        """冻结当前讨论上下文，随后只按持久化状态继续。"""
        session = dialogue(body)
        history, memory = session.context(body.text)
        run = Research(body.text, history, memory, body.budget)
        revision = Checkpoints(session).start(run)
        return dict(revision=revision, **run.progress())

    @router.post("/status")
    def status(body: Scope):
        """刷新或重启后查询待继续的任务，不触发模型。"""
        session = dialogue(body)
        current = Checkpoints(session).current()
        if not current:
            return {}
        revision, run = current
        return dict(revision=revision, **run.progress())

    @router.post("/step")
    def step(body: Continue):
        """单次消费一个版本并执行至多一次决策，结束时固化报告。"""
        selected = profile()
        session = dialogue(body, selected)
        checkpoints = Checkpoints(session)
        with guard:
            current = checkpoints.current()
            if session.key in running or not current or current[0] != body.revision:
                raise HTTPException(409, "任务正在执行或已变化，请刷新进度")
            revision, run = current
            running.add(session.key)
        try:
            if body.cancel:
                event = run.partial()
                event["text"] = "已停止深度调研。"
            elif run.used >= run.budget:
                event = run.partial()
            else:
                model = (
                    selected.client()
                    if selected
                    else create_provider(configured_provider())
                )
                # 先扣预算再调用，断线时无法判断远端是否已计费。
                run.used += 1
                revision = checkpoints.save(revision, run)
                event = run.step(model, store, files, lock)
            if event.get("done"):
                text = report(run, event)
                answer = text + "".join(
                    f"\n\n[{i['ref']}] {i['name']} · 第 {i['page']} 页\n\n> {i['quote']}"
                    for i in event["items"]
                )
                checkpoints.save(
                    revision,
                    run,
                    answer,
                    {"text": text, "items": event["items"], "progress": run.progress()},
                )
                return {
                    **event,
                    "text": text,
                    "html": render_answer(text),
                    "markdown": answer,
                }
            return dict(
                revision=checkpoints.save(revision, run), **run.progress(), **event
            )
        finally:
            with guard:
                running.discard(session.key)

    return router
