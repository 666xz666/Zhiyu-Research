"""项目路径和模型版本。切换编码器时须使用独立的集合名。"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INDEX = Path(os.getenv("MULTIMODAL_INDEX", ROOT / "indexes"))
MODELS = Path(os.getenv("MULTIMODAL_MODELS", ROOT / "models"))
PAPERS = "papers_bge_m3_v1"
IMAGES = "images_siglip2_v1"
