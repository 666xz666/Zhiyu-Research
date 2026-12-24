"""CPU 量化推理。各编码器按需加载，搜索图片时无需加载视觉分支。"""

from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from onnxruntime import InferenceSession
    from PIL.Image import Image as Pixels
    from tokenizers import Tokenizer

import numpy as np

from src.embeddings.assets import asset


class Encoder(Protocol):
    """检索和分类服务共用的编码接口，输出逐行归一化的二维数组。"""

    def texts(self, texts: list[str]) -> np.ndarray: ...
    def image(self, path: Path) -> np.ndarray: ...


def normalize(matrix: np.ndarray) -> np.ndarray:
    """按行做 L2 归一化，使内积等价于余弦相似度。"""
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError("模型输出了无效向量")
    return matrix / norms


def session(path: Path) -> "InferenceSession":
    """限制 CPU 线程，避免多个推理会话争抢全部核心。"""
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


class OnnxEncoder:
    """封装 BGE-M3 文本编码和 SigLIP 2 图文双塔编码。"""

    def __init__(self, images: bool = False, resolve=asset) -> None:
        """Args:
        images: 是否使用图文编码。
        resolve: 从受管缓存或外部已校验目录解析权重。
        """
        self.resolve = resolve
        self.kind = "siglip" if images else "bge"

    @cached_property
    def tokenizer(self) -> "Tokenizer":
        """SigLIP 2 固定填充至 64 位，BGE 按当前批次最长序列填充。"""
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(str(self.resolve(self.kind, "tokenizer.json")))
        sig = self.kind == "siglip"
        tok.enable_truncation(max_length=64 if sig else 512)
        tok.enable_padding(
            length=64 if sig else None,
            pad_id=tok.token_to_id("<pad>"),
            pad_token="<pad>",
        )
        return tok

    @cached_property
    def language(self) -> "InferenceSession":
        """首次请求文本向量时初始化语言模型。"""
        name = (
            "text_model_quantized.onnx"
            if self.kind == "siglip"
            else "model_quantized.onnx"
        )
        return session(self.resolve(self.kind, name))

    @cached_property
    def vision(self) -> "InferenceSession":
        """首次导入图片时初始化视觉模型。"""
        return session(self.resolve("siglip", "vision_model_quantized.onnx"))

    def texts(self, texts: list[str]) -> np.ndarray:
        """批量编码文本，BGE 使用 CLS，SigLIP 使用投影后的文本向量。"""
        if self.kind == "siglip":
            texts = [t.strip().lower() for t in texts]
        tokens = self.tokenizer.encode_batch(texts)
        inputs = {
            "input_ids": np.array([t.ids for t in tokens], dtype=np.int64),
            "attention_mask": np.array(
                [t.attention_mask for t in tokens], dtype=np.int64
            ),
        }
        feeds = {i.name: inputs[i.name] for i in self.language.get_inputs()}
        output = "pooler_output" if self.kind == "siglip" else "last_hidden_state"
        out = self.language.run([output], feeds)[0]
        return normalize(out[:, 0] if out.ndim == 3 else out)

    def image(self, path: Path) -> np.ndarray:
        """按 SigLIP 2 预处理参数转换方向、颜色、尺寸及通道顺序。"""
        from src.parsers.visuals import visual

        return self.pixels(visual(path))

    def pixels(self, rgb: "Pixels") -> np.ndarray:
        """将内存中的 RGB 图像编码为归一化向量。

        Args:
            rgb: 已校正方向的图像。
        Returns:
            形状为 (1, D) 的特征矩阵。
        """
        from PIL import Image

        pixels = np.asarray(
            rgb.resize((224, 224), Image.Resampling.BILINEAR), dtype=np.float32
        )
        # (H,W,C) 转为模型输入 (1,C,H,W)。
        batch = (pixels / 127.5 - 1).transpose(2, 0, 1)[None]
        return normalize(self.vision.run(["pooler_output"], {"pixel_values": batch})[0])
