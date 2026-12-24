# 本地多模态文献与图像助手

命令行工具支持 PDF 语义检索、按主题归档和自然语言搜图。模型和索引保存在本机。默认在本地推理，单篇和批量归档可显式启用 DeepSeek 云端分类。

## 环境准备

项目使用 Python 3.11 和 uv。项目依赖由 `uv.lock` 固定，默认从清华 PyPI 镜像安装。以下命令适用于 macOS 和 Linux。

```bash
export UV_PYTHON_INSTALL_MIRROR=https://mirrors.nju.edu.cn/github-release/astral-sh/python-build-standalone
uv python install 3.11
uv sync --locked
source .venv/bin/activate
python main.py --help
```

Windows PowerShell 中使用 `.venv\Scripts\Activate.ps1` 激活环境。未激活时可使用 `uv run python main.py --help`。

首次使用相应功能时按需下载模型。优先访问 ModelScope，失败后使用 Hugging Face 的固定提交。两处来源均校验 SHA-256。五个模型文件共约 1 GB。设置 `HF_HUB_OFFLINE=1` 后只使用本地文件。环境变量 `MULTIMODAL_MODELS` 和 `MULTIMODAL_INDEX` 可分别覆盖默认的 `models/` 和 `indexes/` 目录。

## 使用方法

[作业文档](docs/request.md)附录提供 50 篇论文和 COCO128 下载链接。样例路径为 `data/papers/` 和 `data/coco128/images/train2017/`，数据、权重、索引和本地环境均不提交到 Git。

### 导入与检索

```bash
python main.py index_papers data/papers
python main.py index_images data/coco128/images/train2017
python main.py search_paper "Transformer 的注意力机制如何工作？" --top-k 3
python main.py search_paper "残差网络" --files-only
python main.py search_image "街道上的公交车" -k 5
```

导入会递归扫描，重复运行依据文件大小和修改时间跳过未变化文件。论文按页切分，同一文件只返回一个最相关片段。图片支持 JPG、PNG、WebP、BMP 和 TIFF。检索得分为余弦相似度，分值越高表示匹配程度越高。两个搜索命令均支持 `--files-only`，每行输出一个绝对路径。

### 单篇与批量归档

归档会移动文件。以下示例先创建独立测试目录，在副本上操作。

```bash
mkdir -p tmp/inbox
cp data/papers/1706.03762.pdf data/papers/1512.03385.pdf tmp/inbox/
python main.py add_paper tmp/inbox/1706.03762.pdf --topics "CV,NLP,RL" --dry-run
python main.py add_paper tmp/inbox/1706.03762.pdf --topics "CV,NLP,RL"
python main.py organize_papers tmp/inbox --topics "CV,NLP,RL" --dry-run
python main.py organize_papers tmp/inbox --topics "CV,NLP,RL"
python main.py index_papers tmp/inbox
```

单篇命令在源文件所在目录归档，批量命令统一归入指定根目录的主题子目录。同名文件自动追加数字。已索引论文移动时同步更新路径，未索引论文需执行导入命令。批量操作遇到文件错误会继续处理其他文件，最终以非零状态退出。

### DeepSeek 云端分类

仅 `add_paper` 和 `organize_papers` 的 `--deepseek` 选项启用云端。每篇论文发送候选主题和首个非空文本块（最多 1000 个字符，可能含作者、邮箱等信息）。请求不附加文件路径、PDF 原件或图片。**预览也会发送文本并可能产生费用。** 保密材料应使用默认本地模式。

凭据优先读取进程环境变量 `DEEPSEEK_API_KEY`，其次读取 `MULTIMODAL_KEY_FILE` 指向的文件，默认路径为 `~/Documents/Notes/Private/apikey_llm.txt`。文件按三行一组存储，依次为 `[deepseek]`、`https://api.deepseek.com/v1` 和密钥。POSIX 系统须由当前用户持有文件，建议权限为 `600`。设置 `DEEPSEEK_PROFILE=deepseek-2` 可选择备用分组。密钥文件应保存在仓库外，密钥值不得写入命令行参数或项目配置。

```bash
python main.py add_paper data/papers/1706.03762.pdf --topics "CV,NLP,RL" --deepseek --dry-run
python main.py organize_papers tmp/inbox --topics "CV,NLP,RL" --deepseek --dry-run
```

分类使用 `deepseek-flash`，仅访问固定的 DeepSeek 官方 HTTPS 接口，禁止重定向。响应只能选择本地候选主题编号。请求失败或编号非法时保留对应源文件，不自动切换凭据。移除 `--dry-run` 才执行移动。

## 技术结构

| 模块 | 职责 |
| --- | --- |
| main.py、src/cli | Typer 命令入口、参数校验、Rich 错误提示 |
| src/config | 默认路径、索引集合名 |
| src/parsers | PyMuPDF 解析、页内重叠分块和文件扫描 |
| src/embeddings | ONNX Runtime CPU 推理、BGE-M3 文本编码和 SigLIP 2 Base 图文编码 |
| src/storage | Chroma 持久化向量索引及内置 SQLite 元数据 |
| src/services | 增量导入、文件级去重、主题分类与移动 |

分类采用论文开头最多三个文本块与候选主题的向量相似度，默认单标签。交叉领域论文和主题不匹配的论文仍会选择最接近的候选项，适合先预览。扫描件需先做 OCR。切换模型或分块策略时应更换集合名并重新导入，以免混用不同向量空间。

## 测试

```bash
uv run pytest -q
uv run ruff check main.py src tests
```

离线集成测试使用确定性编码器与临时索引目录，覆盖六条命令、重复导入、损坏文件、路径安全和归档回滚。模型效果需使用真实样本单独验证。
