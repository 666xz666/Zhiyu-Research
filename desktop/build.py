"""跨平台前端及 Python 构建流程，平台专用交付逻辑集中在独立函数。"""

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

DESKTOP = Path(__file__).resolve().parent
ROOT = DESKTOP.parent
TAURI = DESKTOP / "src-tauri"
WEB = ROOT / "src/web"
OUTPUT = ROOT / "dist"


def run(*args: str | Path, cwd: Path = ROOT) -> None:
    """直接执行构建工具，任一步异常即中止。

    Args:
        args: 可执行文件与参数序列。
        cwd: 此步骤的工作目录。
    Returns:
        无。
    """
    subprocess.run(args, cwd=cwd, check=True)


def build_resources() -> None:
    """锁定依赖并构建静态资源及当前架构的独立 Python 服务。"""
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("需要安装 Node.js 和 npm")
    for directory in (WEB, DESKTOP):
        run(npm, "ci", "--no-audit", "--no-fund", cwd=directory)
    run(npm, "run", "build", "--", "--emptyOutDir", cwd=WEB)
    run(
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--distpath",
        TAURI,
        "--workpath",
        ROOT / "build/pyinstaller",
        DESKTOP / "backend.spec",
    )


def smoke(executable: Path) -> None:
    """在临时用户目录离线启动真实窗口，验证页面渲染后正常退出。

    Args:
        executable: 应用内主程序。
    Returns:
        无，加载失败、超时或异常退出均中断交付。
    """
    with TemporaryDirectory() as temp:
        env = dict(os.environ, MULTIMODAL_HOME=temp, HF_HUB_OFFLINE="1")
        for key in (
            "MULTIMODAL_INDEX",
            "MULTIMODAL_MODELS",
            "MULTIMODAL_KEY_FILE",
            "DEEPSEEK_API_KEY",
            "PYTHONPATH",
            "PYTHONHOME",
        ):
            env.pop(key, None)
        result = subprocess.run(
            [executable, "--smoke-test"],
            cwd=temp,
            env=env,
            stdout=subprocess.PIPE,
            timeout=120,
            check=True,
        )
        if b"ZHIYU_WEBVIEW_READY" not in result.stdout:
            raise RuntimeError("原生 WebView 未完成资料库渲染")


def macos(dmg: bool) -> None:
    """构建并验证本机签名应用，按需生成拖放安装镜像。

    Args:
        dmg: 是否同时输出磁盘镜像。
    Returns:
        无。产物位于 dist 目录。
    """
    npm = shutil.which("npm")
    run(
        npm,
        "run",
        "tauri",
        "--",
        "build",
        "--bundles",
        "app",
        "--ci",
        "--",
        "--locked",
        cwd=DESKTOP,
    )
    app = TAURI / "target/release/bundle/macos/Zhiyu.app"
    # Tauri 复制资源时会展开 Python 的动态库链接。保留链接以避免重复分发。
    backend = app / "Contents/Resources/backend"
    shutil.rmtree(backend)
    shutil.copytree(TAURI / "backend", backend, symlinks=True)
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)
    smoke(app / "Contents/MacOS/zhiyu")
    OUTPUT.mkdir(exist_ok=True)
    target = OUTPUT / app.name
    if target.exists():
        if target.is_symlink() or not (target / "Contents/MacOS/zhiyu").is_file():
            raise RuntimeError("输出路径已存在，无法识别为本项目应用")
        shutil.rmtree(target)
    shutil.copytree(app, target, symlinks=True)
    run("codesign", "--verify", "--deep", "--strict", target)
    if dmg:
        image = OUTPUT / f"Zhiyu-macOS-{platform.machine()}.dmg"
        with TemporaryDirectory() as temp:
            stage = Path(temp)
            shutil.copytree(target, stage / app.name, symlinks=True)
            (stage / "Applications").symlink_to("/Applications")
            run(
                "hdiutil",
                "create",
                "-ov",
                "-volname",
                "Zhiyu",
                "-srcfolder",
                stage,
                "-format",
                "UDZO",
                image,
            )
        run("hdiutil", "verify", image)


def main() -> None:
    """从仓库任意工作目录调用，平台打包器独立选择。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--resources-only", action="store_true")
    parser.add_argument("--dmg", action="store_true")
    args = parser.parse_args()
    if not shutil.which("cargo"):
        os.environ["PATH"] += os.pathsep + str(Path.home() / ".cargo/bin")
    if sys.platform != "darwin" and not args.resources_only:
        parser.error("当前安装包只验证 macOS，其他平台可使用 --resources-only")
    build_resources()
    if not args.resources_only:
        macos(args.dmg)


if __name__ == "__main__":
    main()
