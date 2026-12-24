"""项目路径和模型版本。切换编码器时须使用独立的集合名。"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# 打包时由桌面启动器提供可写目录，静态资源和用户数据分离。
DATA_HOME = Path(os.getenv("MULTIMODAL_HOME", ROOT)).expanduser().resolve()
INDEX = Path(os.getenv("MULTIMODAL_INDEX", DATA_HOME / "indexes"))
MODELS = Path(os.getenv("MULTIMODAL_MODELS", DATA_HOME / "models"))
PAPERS = "papers_bge_m3_v1"
IMAGES = "images_siglip2_v1"
