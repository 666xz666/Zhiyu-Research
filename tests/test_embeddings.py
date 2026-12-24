"""验证模型输出选择及归一化，不下载模型权重。"""

from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from src.embeddings.onnx import OnnxEncoder, normalize


class StubSession:
    """复现两个 ONNX 导出格式的输出形状。"""

    def get_inputs(self):
        return [SimpleNamespace(name="input_ids")]

    def run(self, outputs, inputs):
        if outputs == ["pooler_output"]:
            return [np.array([[3.0, 4.0]])]
        assert outputs == ["last_hidden_state"]
        return [np.array([[[3.0, 4.0], [0.0, 1.0]]])]


@pytest.mark.parametrize("images", [True, False])
def test_text_output(images):
    encoder = OnnxEncoder(images)
    encoder.language = StubSession()
    token = SimpleNamespace(ids=[1, 2], attention_mask=[1, 1])
    encoder.tokenizer = SimpleNamespace(encode_batch=lambda texts: [token])
    np.testing.assert_allclose(encoder.texts(["查询"]), [[0.6, 0.8]])


def test_image_output(tmp_path):
    path = tmp_path / "sample.png"
    Image.new("L", (80, 60)).save(path)
    encoder = OnnxEncoder(images=True)
    encoder.vision = StubSession()
    np.testing.assert_allclose(encoder.image(path), [[0.6, 0.8]])


@pytest.mark.parametrize("value", [0.0, np.nan, np.inf])
def test_invalid_vectors(value):
    with pytest.raises(ValueError):
        normalize(np.array([[value]]))


def test_photo_prompt():
    """确认图片提示模板不会混用中英文句式。"""
    from src.retrieval.images import photo_prompt

    assert photo_prompt(" 长颈鹿 ") == "一张长颈鹿的照片"
    assert photo_prompt("elephant") == "a photo of an elephant"
    assert photo_prompt("train") == "a photo of a train"
