"""会话隔离在索引目录中，不把本地对话或其他提供方的历史转发给当前提供方。"""

import sqlite3
from contextlib import closing
from pathlib import Path


class Dialogue:
    """按会话名和模型提供方隔离短期对话，只留最近三轮。"""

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

    def recent(self) -> list[dict[str, str]]:
        """读取同一会话的上下文。

        Returns:
            从旧到新的问题及回答，不含路径。
        """
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute(
                "SELECT question,answer FROM turns WHERE name=? AND provider=? ORDER BY rowid DESC LIMIT 3",
                self.key,
            ).fetchall()
        return [{"question": q, "answer": a} for q, a in reversed(rows)]

    def append(self, question: str, answer: str) -> None:
        """保存已验证的答复，限制下一次请求的上下文长度。

        Args:
            question: 当前问题。
            answer: 答案正文或离线摘录。
        Returns:
            无。
        """
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(
                "INSERT INTO turns VALUES (?,?,?,?)",
                (*self.key, question[:500], answer[:600]),
            )
            db.execute(
                "DELETE FROM turns WHERE name=? AND provider=? AND rowid NOT IN (SELECT rowid FROM turns WHERE name=? AND provider=? ORDER BY rowid DESC LIMIT 3)",
                self.key * 2,
            )

    def clear(self) -> None:
        """清除该会话所有提供方的历史。"""
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM turns WHERE name=?", (self.key[0],))
