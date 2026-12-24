"""将工作台的文件编号和显式授权转换为视觉、研究任务。"""

from collections.abc import Callable
from pathlib import Path
from threading import RLock
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.llm import create_provider, create_vision_provider
from src.llm.settings import configured_provider
from src.parsers.visuals import visual
from src.retrieval.search import Mode, Search
from src.services.jobs import Jobs
from src.services.library import Library
from src.services.markdown import escape, render
from src.services.reading import retrieve
from src.services.research import analyze, comparison
from src.services.vision import answer, rank

LABELS = {
    "similar": "以图搜图",
    "vision": "图像问答",
    "compare": "论文对比",
    "review": "主题综述",
}


class Owner(BaseModel):
    """仅允许操作本浏览器标识下的任务。"""

    session: UUID


class Task(Owner):
    """提交时固定用户选择的媒体、问题与提供方。"""

    kind: Literal["similar", "vision", "compare", "review"]
    ids: list[str] = Field(default_factory=list, max_length=6)
    text: str = Field(default="", max_length=1000)
    choices: str = Field(default="", max_length=1000)
    page: int = Field(default=1, ge=1)
    provider: str | None = None
    consent: bool = False


def identity(path: Path) -> tuple[int, int, int, int]:
    """检查文件替换和内容变化，忽略预览更新的访问时间。"""
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def tasks(
    store: Callable[[bool], Library], files: dict[str, Path], lock: RLock, jobs: Jobs
) -> APIRouter:
    """装配任务接口，限制客户端只能引用已登记文件。

    Args:
        store: 按需构造索引及编码器。
        files: 当前文件编号表。
        lock: 共享索引锁。
        jobs: 由应用管理的后台执行器。
    Returns:
        可挂载的任务路由。
    """
    router = APIRouter(prefix="/api/jobs")

    @router.post("/list")
    def listing(owner: Owner):
        """轮询当前会话状态，无需访问索引。"""
        return jobs.list_for(owner.session.hex)

    @router.post("/remove/{key}")
    def remove(key: str, owner: Owner):
        """取消排队任务或删除已完成记录。"""
        if not jobs.remove(owner.session.hex, key):
            raise HTTPException(409, "任务已开始或不可用，请刷新")
        return {"ok": True}

    @router.post("/submit", status_code=202)
    def submit(body: Task):
        """先验证授权与编号；仅在工作线程中读取像素、原文及模型凭据。"""
        kind = body.kind
        cloud = body.provider is not None
        text = body.text.strip()
        if cloud and (
            kind == "similar" or (body.provider != "agent" and not body.consent)
        ):
            raise HTTPException(403, "任务缺少云端授权或仅支持本地执行")
        if kind != "similar" and not text:
            raise ValueError("请输入问题或研究主题")
        if kind == "vision" and not cloud and not body.choices.strip():
            raise ValueError("本地问答需要候选答案")
        if kind == "compare":
            if not 2 <= len(set(body.ids)) == len(body.ids):
                raise ValueError("请选取 2 至 6 篇不同论文")
        elif len(body.ids) != (0 if kind == "review" else 1):
            raise ValueError("任务文件数量不正确")
        with lock:
            paths = []
            for key in body.ids:
                path = files.get(key)
                if not path or not path.is_file() or path.resolve() != path:
                    raise ValueError("文件不可用，请刷新")
                paths.append(path)
            if kind == "compare" and any(p.suffix.lower() != ".pdf" for p in paths):
                raise ValueError("对比仅支持 PDF")
            stamps = [identity(p) for p in paths]

        def run() -> dict:
            """使用最新索引检索，模型网络请求在释放索引锁后执行。"""
            with lock:
                if any(
                    files.get(key) != p or p.resolve() != p or identity(p) != stamp
                    for key, p, stamp in zip(body.ids, paths, stamps)
                ):
                    raise ValueError("排队期间文件已改变，请重新提交")
                ids = {p: k for k, p in files.items()}
                if kind in {"similar", "vision"}:
                    path = paths[0]
                    image = visual(
                        path, body.page if path.suffix.lower() == ".pdf" else None
                    )
                    if kind == "similar":
                        lib = store(True)
                        hits = lib.index.search(lib.encoder.pixels(image), 13)
                        return {
                            "matches": [
                                {
                                    "id": ids[h.path],
                                    "name": h.path.name,
                                    "score": round(h.score, 4),
                                }
                                for h in hits
                                if h.path != path and h.path in ids
                            ][:12]
                        }
                    if not cloud:
                        scores = rank(image, body.choices, store(True).encoder, text)
                        return {
                            "answer": "候选答案按相似度排序\n"
                            + "\n".join(
                                f"{name}  {score:.4f}" for name, score in scores[:5]
                            )
                        }
                else:
                    sources = (
                        comparison(paths)
                        if kind == "compare"
                        else retrieve(Search(store(False)), text, 5, Mode.HYBRID)
                    )
            if kind == "vision":
                return {
                    "answer": answer(
                        image,
                        create_vision_provider(configured_provider(body.provider)),
                        text,
                    )
                }
            if not sources:
                raise ValueError("没有可用证据，请先导入相关论文")
            points = analyze(
                kind,
                text,
                sources,
                create_provider(configured_provider(body.provider)) if cloud else None,
            )
            if not points:
                raise ValueError("证据不足，无法生成报告")
            title = (
                LABELS[kind] + " · " + escape(text) + ("" if cloud else "（原文摘录）")
            )
            refs = {
                (src.path, src.passage.page)
                for point in points
                for src, _ in point.citations
            }
            return {
                "markdown": render(title, kind, sources, points),
                "references": [
                    {"id": ids[path], "name": path.name, "page": page}
                    for path, page in sorted(refs)
                    if path in ids
                ],
            }

        title = LABELS[kind] + " · " + (text or paths[0].name)[:70]
        return {"id": jobs.submit(body.session.hex, title, run)}

    return router
