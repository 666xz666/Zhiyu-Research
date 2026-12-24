# 构建与测试

基础 Python 环境见 [环境准备](../README.md#环境准备)。所有命令均在仓库根目录执行。

## Web 前端构建

开发环境使用 Node.js 24 和 npm，前端依赖锁定在 `src/web/package-lock.json`。以下命令在仓库根目录执行，构建前先停止占用同一端口的服务。

```bash
npm --prefix src/web ci --registry=https://registry.npmmirror.com
npm --prefix src/web run check
npm --prefix src/web run build
python main.py web --built
```

Vite 输出至 `src/web/dist`。独立 Web 模式仅检查本机来源，适用于可信本机环境。

## macOS 桌面客户端打包

构建环境需要 Apple Command Line Tools、Rust stable、Node.js、npm 和 uv。Python 依赖使用清华 PyPI 镜像，npm 依赖由各自锁文件固定，Cargo 镜像仅在 `desktop/` 目录生效。仓库根目录执行以下命令。

```bash
uv run --locked --group desktop python desktop/build.py --dmg
```

省略 `--dmg` 只构建应用。构建脚本按锁文件安装 Web 和 Tauri 依赖，使用 PyInstaller 收集后端，校验应用签名并在临时数据目录中离线启动原生窗口。测试检测研究助手首页和资料库就绪状态并自动关窗。构建目录和交付产物不提交至 Git。其他平台可用 `--resources-only` 单独构建前端与本机 Python 服务，安装器需在相应系统继续验证。

## 测试

```bash
uv run pytest -q
uv run ruff check main.py src tests
```

离线集成测试使用确定性编码器与临时索引目录，覆盖索引维护、检索融合、重复导入、损坏文件、路径安全、归档回滚、计费和指标计算。模型效果需使用真实样本单独验证。
