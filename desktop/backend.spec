# -*- mode: python ; coding: utf-8 -*-
"""只收集运行后端所需的依赖和前端构建资源，禁止递归收集工作区。"""

from pathlib import Path
from PyInstaller.utils.hooks import (
    collect_submodules,
    collect_data_files,
    collect_dynamic_libs,
    copy_metadata,
)

root = Path(SPECPATH).parent
data = [(str(root / "src/web/dist"), "src/web/dist")]
data += collect_data_files("chromadb", includes=["migrations/**/*.sql"])
for package in ("chromadb", "onnxruntime", "tokenizers", "pymupdf"):
    data += copy_metadata(package)
hidden = collect_submodules(
    "chromadb",
    filter=lambda n: (
        not n.startswith(
            (
                "chromadb.test",
                "chromadb.cli",
                "chromadb.server",
                "chromadb.experimental",
            )
        )
    ),
)
a = Analysis(
    [str(root / "src/desktop.py")],
    pathex=[str(root)],
    binaries=collect_dynamic_libs("onnxruntime"),
    datas=data,
    hiddenimports=hidden,
    excludes=["pytest", "tkinter", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="zhiyu-service",
    console=True,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="backend", upx=False)
