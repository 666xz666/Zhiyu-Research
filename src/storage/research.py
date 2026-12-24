"""按会话和模型隔离的调研检查点，使用版本号防止重复推进。"""

import json
import sqlite3
from contextlib import closing
from uuid import uuid4

from src.agent.research import Research
from src.storage.dialogue import Dialogue


class Checkpoints:
    """在同一 SQLite 事务中更新回答、任务状态和下一步凭证。"""

    def __init__(self, session: Dialogue):
        self.session = session

    def start(self, run: Research) -> str:
        """每个会话、提供方组合最多有一项未结束的调研。"""
        revision = uuid4().hex
        with closing(sqlite3.connect(self.session.db)) as db, db:
            try:
                db.execute(
                    "INSERT INTO turns(name,provider,question,answer,turn_id,research,revision) VALUES(?,?,?,?,?,?,?)",
                    (
                        *self.session.key,
                        run.text,
                        "深度调研待继续",
                        uuid4().hex,
                        json.dumps(run.snapshot(), ensure_ascii=False),
                        revision,
                    ),
                )
            except sqlite3.IntegrityError:
                raise ValueError("当前会话已有调研，请继续或结束后再创建") from None
        return revision

    def current(self) -> tuple[str, Research] | None:
        """只读取匹配当前资料库、浏览器、会话和提供方的检查点。"""
        with closing(sqlite3.connect(self.session.db)) as db:
            row = db.execute(
                "SELECT revision,research FROM turns WHERE name=? AND provider=? AND revision IS NOT NULL",
                self.session.key,
            ).fetchone()
            return (row[0], Research(**json.loads(row[1]))) if row else None

    def save(
        self,
        previous: str,
        run: Research,
        answer: str | None = None,
        report: dict | None = None,
    ) -> str | None:
        """原子消费版本号。已清除或被其他请求推进的任务不能写回。"""
        revision = None if answer is not None else uuid4().hex
        with closing(sqlite3.connect(self.session.db)) as db, db:
            result = db.execute(
                "UPDATE turns SET answer=?,research=?,revision=? WHERE name=? AND provider=? AND revision=?",
                (
                    answer or f"深度调研待继续 · 已用 {run.used}/{run.budget} 次调用",
                    json.dumps(run.snapshot(), ensure_ascii=False)
                    if revision
                    else json.dumps(report, ensure_ascii=False)
                    if report
                    else None,
                    revision,
                    *self.session.key,
                    previous,
                ),
            )
            if not result.rowcount:
                raise ValueError("任务状态已变化，请重新打开会话")
        return revision
