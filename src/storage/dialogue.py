"""会话隔离在索引目录中，不把本地对话或其他提供方的历史转发给当前提供方。"""

import heapq
import itertools
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4


class Dialogue:
    """按会话名和模型提供方隔离完整历史，单独构造有限上下文。"""

    def __init__(self, directory: Path, name: str, provider: str | None) -> None:
        """初始化会话存储。

        Args:
            directory: 本地索引目录。
            name: 会话名，仅用作 SQL 参数。
            provider: 云端名称，空值表示本地模式。
        """
        if not name.strip() or len(name) > 80:
            raise ValueError("会话名长度须为 1 至 80 个字符")
        directory.mkdir(parents=True, exist_ok=True)
        self.db = directory / "dialogue.sqlite3"
        self.key = (name, provider or "")
        with closing(sqlite3.connect(self.db)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS turns(name TEXT, provider TEXT, question TEXT, answer TEXT)"
            )

            db.execute("CREATE INDEX IF NOT EXISTS by_session ON turns(name,provider)")
            # 原库只有四列，事务内检测并迁移，保留已有问答。
            db.execute("BEGIN IMMEDIATE")
            if "turn_id" not in {
                col[1] for col in db.execute("PRAGMA table_info(turns)")
            }:
                db.execute("ALTER TABLE turns ADD COLUMN turn_id TEXT")
            # 检查点跟随会话行，清除会话时同步删除，不留下可恢复的副本。
            columns = {col[1] for col in db.execute("PRAGMA table_info(turns)")}
            for field in ("research", "revision"):
                if field not in columns:
                    db.execute(f"ALTER TABLE turns ADD COLUMN {field} TEXT")
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS active_research ON turns(name,provider) WHERE revision IS NOT NULL"
            )
            db.commit()

    def recent(self) -> list[dict[str, str]]:
        """读取同一会话的上下文。

        Returns:
            从旧到新的问题及回答，不含路径。
        """
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute(
                "SELECT substr(question,1,500),substr(answer,1,600) FROM turns WHERE name=? AND provider=? ORDER BY rowid DESC LIMIT 3",
                self.key,
            ).fetchall()
        return [{"question": q, "answer": a} for q, a in reversed(rows)]

    def append(self, question: str, answer: str) -> str:
        """保存完整内容，允许长任务先记录问题再更新结果。

        Args:
            question: 当前问题。
            answer: 答案正文或离线摘录。
        Returns:
            当前消息唯一编号。
        """
        key = uuid4().hex
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "INSERT INTO turns(name,provider,question,answer,turn_id) VALUES (?,?,?,?,?)",
                (*self.key, question, answer, key),
            )
        return key

    def complete(self, key: str, answer: str) -> None:
        """只更新当前会话的指定轮次，已被手动清除的记录不会重新创建。"""
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "UPDATE turns SET answer=? WHERE name=? AND provider=? AND turn_id=?",
                (answer, *self.key, key),
            )

    def history(self) -> list[dict]:
        """按写入顺序恢复所有原始问答。"""
        with closing(sqlite3.connect(self.db)) as db:
            return [
                {
                    "question": q,
                    "answer": a,
                    **({"report": json.loads(report)} if report else {}),
                }
                for q, a, report in db.execute(
                    "SELECT question,answer,CASE WHEN revision IS NULL THEN research END FROM turns WHERE name=? AND provider=? ORDER BY rowid",
                    self.key,
                )
            ]

    def context(self, query: str, budget: int = 12000) -> tuple[list, list]:
        """用中英文词项匹配压缩较早的对话，保留首轮目标与相关原句。

        Args:
            query: 当前任务，不写入历史。
            budget: 历史文本字符预算，每轮预留 32 字符结构开销。
        Returns:
            完整近期记录和超限时生成的早期摘录。
        """
        if budget < 1600:
            raise ValueError("历史预算至少需 1600 字符")
        terms = set(
            re.findall(r"[a-z0-9_]+", query.lower())
            + re.findall(r"(?=([一-鿿]{2}))", query)
        )

        def excerpt(text, limit):
            """优先截取包含匹配词的片段。"""
            words = text.lower()
            start = max(
                0,
                next((i for i in sorted(words.find(t) for t in terms) if i >= 0), 0)
                - 40,
            )
            return text[start : start + limit]

        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute(
                "SELECT rowid,question,answer FROM turns WHERE name=? AND provider=? ORDER BY rowid DESC",
                self.key,
            )
            recent = []
            remaining = budget
            for idx, q, a in rows:
                remaining -= len(q) + len(a) + 32
                if remaining < 0:
                    break
                recent.append((idx, q, a))
            else:
                return [
                    {"question": q, "answer": a} for _, q, a in reversed(recent)
                ], []
            # 仅在超限后给压缩摘录留出空间，原始记录始终只读。
            old = [(idx, q, a)]
            remaining += len(q) + len(a) + 32
            while recent and remaining < 1600:
                record = recent.pop()
                remaining += len(record[1]) + len(record[2]) + 32
                old.insert(0, record)
            first = None

            def ranked():
                """流式打分，避免长会话全量载入内存。"""
                nonlocal first
                for idx, q, a in itertools.chain(old, rows):
                    first = (idx, q, a)
                    text = (q + " " + a).lower()
                    yield sum(t in text for t in terms), idx, q, a

            best = heapq.nlargest(3, ranked())
        chosen = {(idx, q, a) for _, idx, q, a in best}
        if first:
            chosen.add(first)
        return [{"question": q, "answer": a} for _, q, a in reversed(recent)], [
            {"question": excerpt(q, 120), "answer": excerpt(a, 240)}
            for _, q, a in sorted(chosen)
        ]

    def clear(self) -> None:
        """清除该会话所有提供方的历史。"""
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM turns WHERE name=?", (self.key[0],))

    def threads(self) -> list[dict]:
        """按最近活动列出同一浏览器、同一提供方的会话及标题。"""
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute(
                """SELECT name,substr(question,1,36) FROM turns JOIN (SELECT min(rowid) AS first_id,max(rowid) AS last_id FROM turns WHERE provider=? AND (name=? OR name LIKE ?) GROUP BY name) ON turns.rowid=first_id ORDER BY last_id DESC""",
                (self.key[1], self.key[0], self.key[0] + "-%"),
            ).fetchall()
        return [
            {"thread": name[len(self.key[0]) + 1 :] or None, "title": q[:36]}
            for name, q in rows
        ]
