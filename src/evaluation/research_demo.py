"""离线调研样例。用可检查的领域规则代替付费推理，实际执行检索、逐页阅读和比较。"""

import os
import shutil
from functools import partial
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from src.config import ROOT
from src.llm import PROVIDERS
from src.llm.base import Completion
from src.services.library import open_library
from src.web.server import create_app

TOPIC = "视觉表征学习中，网络结构与监督信号分别改变了什么？对比 ResNet、ViT 和 CLIP，说明实验边界。"
CORPUS = {
    "1512.03385.pdf": (
        "ResNet",
        "residual functions",
        "ResNet 将学习目标改写为相对输入的残差函数，关注深层网络的优化难度。",
    ),
    "2010.11929.pdf": (
        "ViT",
        "image patches",
        "ViT 把图像分块形成序列，用 Transformer 建模图像块之间的关系。",
    ),
    "2103.00020.pdf": (
        "CLIP",
        "predicting which caption",
        "CLIP 从图像与描述的配对关系获得监督，使训练信号超出固定的类别集合。",
    ),
}


def call(tool: str, **args) -> Completion:
    """按正式工具协议构造一个动作。"""
    return Completion({"tool": tool, "args": args})


class OfflineStudy:
    """只面向指定三篇论文的规则策略，结论模板必须由检索回来的原文触发。"""

    def generate(self, system: str, data: dict, max_tokens: int) -> Completion:
        """根据当前计划和观察选择下一步，缺失论文或关键证据时中止演示。"""
        obs = data["observations"]
        if not obs:
            return call(
                "plan", steps=["核对三篇论文的研究问题", "按原文对比结构与监督信号"]
            )
        if obs[-1]["tool"] == "error":
            raise ValueError("调研工具执行失败")
        if not any(o["tool"] == "papers" for o in obs):
            return call("papers", query=data["request"])
        hits = {
            r["name"]: r["ref"]
            for o in obs
            if o["tool"] == "papers"
            for r in o["result"]
        }
        if hits.keys() != CORPUS.keys():
            raise ValueError("独立库需恰好命中三篇指定论文")
        if len(obs) == 2:
            # 拿到实际命中后细化计划，阅读顺序随检索排序变化。
            return call(
                "plan",
                steps=["核对 " + CORPUS[n][0] + " 的研究问题" for n in hits]
                + ["跨论文比较与实验边界"],
            )
        notes = data["notes"]
        if len(notes) < len(hits):
            name = list(hits)[len(notes)]
            if obs[-1]["tool"] != "page":
                return call("page", ref=hits[name], page=1)
            _, phrase, conclusion = CORPUS[name]
            rows = [
                r
                for r in obs[-1]["result"]
                if r["name"] == name and phrase in r.get("quote", "").lower()
            ]
            if not rows:
                raise ValueError("未找到预期原文，停止生成模板结论")
            return call("record", finding=conclusion, refs=[rows[0]["ref"]])
        if len(notes) == len(hits):
            if obs[-1]["tool"] != "compare":
                return call(
                    "compare",
                    refs=list(hits.values()),
                    question="ImageNet training visual classification pre-training",
                )
            evidence = {
                r["name"]: r["ref"]
                for r in obs[-1]["result"]
                if "imagenet" in r.get("quote", "").lower()
            }
            if evidence.keys() != hits.keys():
                raise ValueError("比较证据没有覆盖全部文献")
            return call(
                "record",
                finding="三篇论文都讨论 ImageNet。共同的数据集名称不足以说明训练数据、标签和评测协议一致。",
                refs=list(evidence.values()),
            )
        refs = [r for note in notes for r in note["refs"]]
        return call(
            "finish",
            text="## 结构选择与监督信号是两个维度\n\n"
            + "ResNet 与 ViT 关注视觉特征如何计算，CLIP 关注模型通过什么信号学习。架构选择和图文监督可以组合，不能仅凭论文发表顺序推断方案优劣。"
            + "\n\n**实验建议**：固定训练数据和评测协议，分别改变骨干网络和监督信号，再比较迁移表现。",
            refs=refs,
        )


def demo_app(directory: Path):
    """在专用目录建立样例库，注册仅存在于演示进程的离线提供方。"""
    papers = directory / "papers"
    papers.mkdir(exist_ok=True, parents=True)
    index = directory / "index"
    library = partial(open_library, directory=index)
    store = library(False)
    for name in CORPUS:
        path = papers / name
        if not path.exists():
            shutil.copyfile(ROOT / "data/papers" / name, path)
        store.ingest(path)
    if set(store.index.catalog()) != {papers / n for n in CORPUS}:
        raise ValueError("演示索引包含其他资料，请使用独立目录")
    PROVIDERS["offline-study"] = OfflineStudy
    os.environ["MULTIMODAL_LLM_PROVIDER"] = "offline-study"
    return create_app(library, db=index, root=directory / "imports")


def run(directory: Path) -> None:
    """通过正式工作台接口执行调研，并在本地导出 Markdown 报告。"""
    with TestClient(
        demo_app(directory),
        base_url="http://127.0.0.1",
        headers={"X-Zhiyu": "workspace"},
    ) as client:
        client.get("/api/library").raise_for_status()
        scope = {"session": str(uuid4()), "thread": str(uuid4())}
        result = (
            client.post("/api/research/start", json={**scope, "text": TOPIC})
            .raise_for_status()
            .json()
        )
        while result.get("revision"):
            response = client.post(
                "/api/research/step", json={**scope, "revision": result["revision"]}
            )
            result = response.json()
            print(result.get("label", ""), result.get("detail", ""))
            response.raise_for_status()
        if len(result["items"]) != 6:
            raise ValueError("调研报告证据数量异常")
        output = directory / "report.md"
        output.write_text(
            "# 离线规则调研示例\n\n" + TOPIC + "\n\n" + result["markdown"],
            encoding="utf8",
        )
        print(output)


if __name__ == "__main__":
    run(ROOT / "tmp/research-demo")
