"""按资料库保存独立于向量索引的个人标注和研究成果。"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path


class Records:
    """每次操作独立连接，允许后台任务与界面并发访问。"""

    def __init__(self, directory: Path):
        self.path = directory / "workspace.sqlite3"

    def connect(self):
        """按需创建表，兼容已有索引。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.execute(
            "CREATE TABLE IF NOT EXISTS records(space TEXT,id TEXT,data TEXT,PRIMARY KEY(space,id))"
        )
        return db

    def read(self, space: str) -> dict:
        """按最近写入时间倒序读取指定分区。"""
        with closing(self.connect()) as db:
            return {
                k: json.loads(v)
                for k, v in db.execute(
                    "SELECT id,data FROM records WHERE space=? ORDER BY rowid DESC",
                    (space,),
                )
            }

    def save(self, space: str, key: str, data: dict) -> None:
        """仅更新指定记录，原始文件和向量不随个人标注改变。"""
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO records VALUES(?,?,?)",
                (space, key, json.dumps(data, ensure_ascii=False)),
            )
