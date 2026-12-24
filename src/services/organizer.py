"""按主题分类和安全归档。分类决策与实际文件操作相互独立。"""

from itertools import islice
from pathlib import Path
from shutil import copyfileobj, copystat
from typing import Protocol

import numpy as np

from src.embeddings.onnx import Encoder
from src.parsers.files import passages
from src.services.library import Library

ALIASES = {
    "cv": "computer vision, image recognition, object detection",
    "nlp": "natural language processing, sentence embeddings, language models and machine translation",
    "rl": "reinforcement learning, rewards and policies",
    "multimodal": "multimodal learning, vision-language models, joint image and text representations",
    "generative": "generative models for image synthesis, diffusion and flow matching",
    "embodied": "embodied intelligence, robot manipulation and vision-language-action policies",
}


# 复用同一主题描述，归档时仍保留命令传入的目录名称。
for label, key in {
    "计算机视觉": "cv",
    "自然语言处理": "nlp",
    "强化学习": "rl",
    "多模态": "multimodal",
    "多模态学习": "multimodal",
    "生成模型": "generative",
    "具身智能": "embodied",
}.items():
    ALIASES[label] = ALIASES[key]


def parse_topics(raw: str) -> list[str]:
    """解析中英文逗号分隔的主题，同时阻止目录穿越。"""
    topics = list(dict.fromkeys(t.strip() for t in raw.replace("，", ",").split(",")))
    if any(
        not t or t in {".", ".."} or any(c in t for c in '/\\:*?"<>|') for t in topics
    ):
        raise ValueError("主题须为非空的合法子目录名称")
    return topics


def destination(source: Path, root: Path, topic: str) -> Path:
    """生成不覆盖已有文件的目标路径，并拒绝指向外部的目录链接。"""
    folder = root / topic
    if folder.is_symlink() or folder.resolve().parent != root.resolve():
        raise ValueError(f"不安全的归档目录 {folder}")
    if source.parent == folder:
        return source
    target = folder / source.name
    number = 1
    while target.exists() or target.is_symlink():
        target = folder / f"{source.stem} ({number}){source.suffix}"
        number += 1
    return target


def move_file(source: Path, target: Path) -> None:
    """排他创建目标文件，完成复制后才移除源文件，失败时清理未完成副本。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as reader:
        writer = target.open("xb")
        try:
            with writer:
                copyfileobj(reader, writer)
            copystat(source, target)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    try:
        source.unlink()
    except OSError:
        target.unlink()
        raise


class Classifier(Protocol):
    """分类器只负责选择候选主题，不具备文件操作权限。"""

    def classify(self, source: Path) -> str: ...


class LocalClassifier:
    """复用主题向量，根据论文开头的标题和摘要选择最相似的主题。"""

    def __init__(self, encoder: Encoder, topics: list[str]) -> None:
        self.encoder = encoder
        self.topics = topics
        labels = [f"Research paper on {ALIASES.get(t.lower(), t)}" for t in topics]
        self.vectors = encoder.texts(labels)

    def classify(self, source: Path) -> str:
        """以首个分块为主，合并最多三个分块的分类得分。"""
        chunks = [c.text for c in islice(passages(source), 3)]
        scores = self.encoder.texts(chunks) @ self.vectors.T
        return self.topics[int(np.argmax(scores[0] + scores.mean(axis=0)))]


class Organizer:
    """统一处理本地及云端分类后的文件操作。"""

    def __init__(
        self,
        classifier: Classifier,
        library: Library,
        topics: list[str],
        *,
        ingest: bool = True,
    ) -> None:
        self.classifier = classifier
        self.library = library
        self.ingest = ingest
        self.topics = topics

    def organize(self, source: Path, root: Path, dry_run: bool) -> Path:
        """预览或执行移动。更新索引失败时尝试恢复源文件。"""
        topic = self.classifier.classify(source)
        if topic not in self.topics:
            raise ValueError("分类结果不在候选主题中")
        # 已处于目标主题目录时仍允许补齐索引，但不创建嵌套目录。
        target = (
            source
            if source.parent == root and root.name == topic
            else destination(source, root, topic)
        )
        if dry_run:
            return target
        # 在移动前完成编码，解析或模型失败时原件仍在原位。
        if self.ingest:
            self.library.ingest(source)
        if source == target:
            return target
        move_file(source, target)
        try:
            self.library.index.relocate(source, target)
        except Exception:
            move_file(target, source)
            raise
        return target
