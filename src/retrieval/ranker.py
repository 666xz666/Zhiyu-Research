"""独立交叉编码器按查询与候选片段对打分，不改变持久化向量空间。"""

import numpy as np
from tokenizers import Tokenizer

from src.embeddings.assets import asset
from src.embeddings.onnx import session
from src.storage.index import Hit


class CrossEncoder:
    """基于多语言 mMARCO MiniLM 的 ONNX 精排器。"""

    def __init__(self, resolve=asset) -> None:
        """加载量化参数，分词器自动构造句对特殊符号。"""
        self.model = session(resolve("ranker", "model_qint8_arm64.onnx"))
        self.tokenizer = Tokenizer.from_file(str(resolve("ranker", "tokenizer.json")))
        self.tokenizer.enable_padding(
            pad_token="<pad>", pad_id=self.tokenizer.token_to_id("<pad>")
        )
        self.tokenizer.enable_truncation(max_length=384)

    def rank(
        self, query: str, candidates: list[Hit], titles: dict[str, str]
    ) -> list[Hit]:
        """对文件级候选重排，保留原始证据和页码。

        Args:
            query: 自然语言查询。
            candidates: 召回阶段去重后的候选。
            titles: 路径到标题的映射。
        Returns:
            按原始 logit 降序的候选，仅同一查询内可比。
        """
        ranked = []
        for offset in range(0, len(candidates), 4):
            batch = candidates[offset : offset + 4]
            pairs = [
                (query, titles.get(str(h.path), "") + " " + h.passage.text)
                for h in batch
            ]
            # 步骤1：ids 和 mask 均为 Int64[batch, seq]，填充位的 mask 为 0。
            enc = self.tokenizer.encode_batch(pairs)
            inputs = {
                "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.array(
                    [e.attention_mask for e in enc], dtype=np.int64
                ),
            }
            # 步骤2：Float32[batch, 1] 展平为 Float32[batch]，避免单条时丢失批维。
            logits = self.model.run(["logits"], inputs)[0].reshape(-1)
            for hit, score in zip(batch, logits, strict=True):
                ranked.append(Hit(hit.path, float(score), hit.passage))
        return sorted(ranked, key=lambda h: -h.score)
