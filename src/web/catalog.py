"""资料库条目和个人标注，文件编号只从本地内容指纹派生。"""

from typing import Literal

from pydantic import BaseModel, Field


class Annotation(BaseModel):
    """可编辑的书目信息与个人阅读记录。"""

    title: str = Field(max_length=1000)
    authors: str = Field(default="", max_length=3000)
    year: str = Field(default="", pattern=r"^(?:[12]\d{3})?$")
    doi: str = Field(default="", max_length=300)
    venue: str = Field(default="", max_length=300)
    tags: str = Field(default="", max_length=500)
    favorite: bool = False
    reading: Literal["未读", "阅读中", "已读"] = "未读"
    notes: str = Field(default="", max_length=50000)
