"""批量整理采用预览、逐项确认和按内容校验的反向移动。"""

from collections.abc import Callable
from pathlib import Path
from threading import RLock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.services.files import Move, fingerprint
from src.services.library import Library
from src.services.organizer import LocalClassifier, move_file, parse_topics
from src.storage.workspace import Records


class Batch(BaseModel):
    """一个主题表示直接移动，多主题由本地分类器决定。"""

    ids: list[str] = Field(min_length=1, max_length=500)
    topics: str = Field(min_length=1, max_length=1000)


class Decision(BaseModel):
    """确认时只能缩小预览范围，不能添加新文件或重写目标。"""

    ids: list[str] = Field(min_length=1, max_length=500)


def organize(
    store: Callable[[bool], Library],
    files: dict[str, Path],
    lock: RLock,
    records: Records,
) -> APIRouter:
    """装配仅作用于本库的批量整理与撤销路由。"""
    router = APIRouter(prefix="/api/organize")
    pending = {}

    @router.post("/preview")
    def plan(body: Batch):
        """先确定真实路径与内容指纹，不创建文件夹。"""
        topics = parse_topics(body.topics)
        with lock:
            if len(set(body.ids)) != len(body.ids) or any(
                key not in files for key in body.ids
            ):
                raise ValueError("文件重复或已失效，请刷新资料库")
            if len(topics) > 1 and any(
                files[k].suffix.lower() != ".pdf" for k in body.ids
            ):
                raise ValueError("图片请指定单个目标文件夹")
            classifier = (
                LocalClassifier(store(False).encoder, topics)
                if len(topics) > 1
                else None
            )
            entries = {}
            for key in body.ids:
                path = files[key]
                if path.resolve() != path or not path.is_file():
                    raise ValueError("来源变化，请刷新")
                topic = classifier.classify(path) if classifier else topics[0]
                entries[key] = Move.prepare(path, topic)
            token = uuid4().hex
            for k in list(pending):
                if pending[k][0] < monotonic():
                    del pending[k]
            pending[token] = (monotonic() + 120, entries)
            return {
                "token": token,
                "rows": [
                    {"id": k, "source": str(v.source), "target": str(v.target)}
                    for k, v in entries.items()
                ],
            }

    @router.post("/apply/{token}")
    def apply(token: str, body: Decision):
        """每个成功项单独记账，部分失败时明确返回可撤销的成功项。"""
        with lock:
            entry = pending.pop(token, None)
            if not entry or entry[0] < monotonic():
                raise HTTPException(409, "预览已失效")
            if (
                len(set(body.ids)) != len(body.ids)
                or not set(body.ids) <= entry[1].keys()
            ):
                raise ValueError("请重新预览")
            done = []
            failed = []
            for key in body.ids:
                action = entry[1][key]
                if files.get(key) != action.source:
                    failed.append(action.source.name)
                    continue
                try:
                    action.apply(store(action.source.suffix.lower() != ".pdf").index)
                except (OSError, RuntimeError, ValueError):
                    failed.append(action.source.name)
                    continue
                files[key] = action.target
                event = uuid4().hex
                records.save(
                    "moves",
                    event,
                    {
                        "event": event,
                        "id": key,
                        "source": str(action.source),
                        "target": str(action.target),
                        "stamp": action.stamp,
                        "undone": False,
                    },
                )
                done.append(event)
            return {"done": done, "failed": failed}

    @router.post("/history")
    def history():
        """按新到旧显示文件变动记录。"""
        return list(records.read("moves").values())

    @router.post("/undo/{event}")
    def undo(event: str):
        """反向移动必须仍指向原有父目录且内容未变，禁止覆盖。"""
        with lock:
            row = records.read("moves").get(event)
            if not row or row["undone"]:
                raise HTTPException(409, "记录已失效")
            key = row["id"]
            source, target = Path(row["source"]), Path(row["target"])
            index = store(target.suffix.lower() != ".pdf").index
            if (
                files.get(key) != target
                or target.resolve() != target
                or not target.is_file()
                or source.resolve() != source
                or source.parent != target.parent.parent
                or source.exists()
                or source.is_symlink()
                or target not in index.catalog()
                or fingerprint(target) != row["stamp"]
            ):
                raise ValueError("文件已变化或原位置被占用，无法撤销")
            move_file(target, source)
            try:
                index.relocate(target, source)
            except Exception:
                move_file(source, target)
                raise
            files[key] = source
            row["undone"] = True
            records.save("moves", event, row)
            return {"undone": True}

    return router
