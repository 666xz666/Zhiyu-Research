# 知屿 · 本地多模态文献与图像助手

用一句“长颈鹿”从本地图库找到照片，再用这张照片搜索相似图片，或询问“画面中是什么动物？”。知屿通过 **SigLIP 2** 将文字和图片映射到同一向量空间，按余弦相似度完成匹配。PDF 页面和嵌入插图也可作为视觉输入。

论文正文由 **BGE-M3** 独立编码，支持语义检索、页码定位和主题归档。六个课程核心接口默认在本机运行，命令行、Web 工作台和 macOS 客户端共用检索服务。

[环境准备](#环境准备) · [核心功能与截图](#课程核心功能与运行演示) · [Web 工作台](#本地-web-工作台) · [桌面客户端](#macos-桌面客户端) · [命令行用法](#使用方法) · [技术结构](#技术结构) · [评测结果](#自动化评测)

[![知屿多模态架构：SigLIP 2 图文匹配、论文检索与视觉问答](docs/architecture.svg)](docs/architecture.svg)

图中图片名仅保留末三位数字和扩展名。绿色菱形和蓝色圆点分别表示文本和图片向量，位置为示意。文件匹配结果与候选答案得分来自 [COCO128 本地实测](#图文检索与视觉问答)。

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

首次使用相应功能时按需下载模型。优先访问 ModelScope，失败后使用 Hugging Face 的固定提交。两处来源均校验 SHA-256。基础模型约 1 GB，首次使用精排时下载约 136 MB 的多语言交叉编码器和分词器。设置 `HF_HUB_OFFLINE=1` 后只使用本地文件。环境变量 `MULTIMODAL_MODELS` 和 `MULTIMODAL_INDEX` 可分别覆盖默认的 `models/` 和 `indexes/` 目录。

## 课程核心功能与运行演示

六个接口共用根目录的 `main.py`，默认采用本地模型，无需 API 密钥。归档命令会移动文件，示例中的 `tmp/inbox` 应仅存放待整理的副本。

| 功能 | 命令示例 |
| --- | --- |
| 递归导入论文 | `python main.py index_papers data/papers` |
| 导入图片 | `python main.py index_images data/coco128/images/train2017` |
| 按语义定位论文和页码 | `python main.py search_paper "残差网络如何缓解深层网络的退化？" -k 1` |
| 用中文描述搜图 | `python main.py search_image "长颈鹿" -k 1 --files-only` |
| 单篇分类、归档和索引 | `python main.py add_paper tmp/inbox/1512.03385.pdf --topics CV,NLP,RL` |
| 批量整理并同步索引 | `python main.py organize_papers tmp/inbox --topics CV,NLP,RL` |

### 一键验收

按[课程要求附录](docs/request.md)准备样例。完整论文库含 50 篇 PDF。独立验收仅需将 `1512.03385.pdf`、`1706.03762.pdf`、`1707.06347.pdf` 放入 `data/papers/`，并将 COCO128 的 128 张图片解压至 `data/coco128/images/train2017/`。

```bash
python -m src.evaluation.course
```

脚本在临时目录从空索引开始，复制三篇论文并只读访问图片。任一命令失败或断言不符时以非零状态退出，结束后自动清理临时目录。完整数据集的检索指标见[评测说明](docs/evaluation.md)。

### 图文检索与视觉问答

在 COCO128 的 128 张图片上，用同一个样例连续验证三种任务。

| 任务 | 输入 | 首位结果 | 余弦相似度 |
| --- | --- | --- | ---: |
| 以文搜图 | 中文查询“长颈鹿” | `000000000072.jpg` | 0.1265 |
| 以图搜图 | 上一步命中的照片，排除原图 | `000000000144.jpg` | 0.8456 |
| 图像问答 | 原图与问题“画面中是什么动物？” | 长颈鹿 | 0.1316 |

![图片库中文检索结果](docs/demo/images.png)

本地问答将问题分别与“长颈鹿”“斑马”“大象”拼接，比较三条文本和图片的相似度。分值只用于同一任务内排序，不代表识别概率。开放式回答需配置视觉语言模型服务。

<details>
<summary>查看图像问答截图和三步复现命令</summary>

![本地图像问答的候选答案排序](docs/demo/vision.png)

```bash
img=data/coco128/images/train2017/000000000072.jpg
python main.py search_image "长颈鹿" -k 3
python main.py similar_image "$img" -k 3
python main.py ask_image "$img" "画面中是什么动物？" --choices "长颈鹿,斑马,大象"
```

[视觉检索与问答](#视觉检索与问答)列出 PDF 页面、嵌入插图和视觉模型的使用方式。

</details>

### 论文检索与自动归档

在 50 篇论文中检索残差网络的退化问题，首条结果为《Deep Residual Learning for Image Recognition》第 2 页。

![论文库语义检索结果](docs/demo/papers.png)

独立验收中，三篇论文分别归入 CV、NLP、RL 目录。归档前后文件哈希一致，检索返回移动后的路径，失效路径为零。下图展示验收脚本的输出，省略公共路径前缀。

![单篇预览、实际归档、批量分类及归档后的检索路径](docs/demo/archive.png)

### Agent 深度调研示例

[视觉表征学习专题报告与复现步骤](docs/research-demo.md)使用独立的 ResNet、ViT 和 CLIP 论文库，比较骨干网络与监督信号的作用。离线规则策略驱动 Agent 完成 12 次决策，实际执行检索、按页阅读和跨论文比较，形成 4 项阶段记录和 6 条引用。结论使用预设模板，真实模型的调研质量尚未评测。

![独立论文库的调研执行过程与结果](docs/demo/research.png)

### 拓展功能演示

以下截图由浏览器连接桌面客户端的本地后端和打包前端采集，使用独立样例索引。研究助手采用模拟模型服务，其余演示均在本地运行。

<details>
<summary>研究助手 · 多轮追问与工具调用</summary>

首轮检索深层网络的退化问题，第二轮追问残差块的工作原理。展开检索过程可查看混合检索和分节原句提取，点击引用可定位到 ResNet 论文第 2 页。工具调用指令和回答由模拟服务提供，检索、原文提取和引用匹配实际执行。该示例仅验证对话流程与界面交互。

![研究助手追问与工具执行过程](docs/demo/agent.png)

</details>

<details>
<summary>论文对比与自动综述 · 从结论回到原文</summary>

在论文库勾选 ResNet 和 Mask R-CNN 两篇论文，选择「论文对比」。本地模式将摘录按论文和对比维度排列，单元格可跳转至原文。“未找到证据”表示当前提取范围内没有匹配片段。

![两篇论文的对比矩阵和页码引用](docs/demo/compare.png)

以“深层网络中的残差连接”为主题提交自动综述。报告保留文献编号和页码，支持下载 Markdown。本地报告采用原文摘录，需结合原文判断片段与主题的相关性。

![本地主题综述与原文出处](docs/demo/review.png)

</details>

<details>
<summary>桌面设置 · 本地模型管理</summary>

「设置 → 本地模型」展示模型用途、大小、缓存位置与完整性校验状态。演示环境复用已有权重，论文编码、图文检索和论文精排三个模型均通过校验。

![桌面模型管理与校验结果](docs/demo/models.png)

</details>

## 本地 Web 工作台

环境准备完成后执行 `python main.py web`，浏览器打开 [知屿](http://127.0.0.1:8765/)。端口可通过 `--port` 指定。源码模式直接加载本地 HTML、CSS 与 JavaScript。运行 `npm ci --prefix src/web` 安装 PDF.js 后，可使用离线连续阅读、目录、缩略图、跳页、文本选择与查找。缺少组件时回退到单页图片。文内查找按页导航，单个文本块内的匹配可高亮，跨块短语可能漏检。“摘录到笔记”将页码和所选原文放入可编辑的笔记，需保存后生效，不修改 PDF。

- 论文库支持混合检索、原文片段、命中页预览和翻页。
- 图片库支持自然语言检索、缩略图浏览和大图预览。
- “导入文件”支持多选或拖放 PDF 与图片，每个文件最多 64 MiB。服务端按顺序保存至 `MULTIMODAL_HOME` 下的 `library/papers` 或 `library/images` 并建立索引。未设置环境变量时，副本位于项目根目录的 `library/`。内容重复时跳过，重名文件自动编号。
- 打开文件预览后选择“移动文件”，填写当前目录下的一级子目录，预览实际源路径及目标路径，再选择“确认移动”。计划在两分钟后失效，源内容或目标路径发生变化时需重新预览。**移动作用于索引指向的磁盘文件**。通过浏览器导入时移动受管副本，通过 CLI 建库时可能直接移动原件。
- 勾选资料后可批量整理。单个目录名表示直接移动，多个候选主题表示按论文开头的语义向量进行分类。确认前可排除单项，批次最多 500 个文件，预览有效期为两分钟。记录按成功项保存，原位置未占用且文件未改变时可逐项撤销。
- 顶栏支持浅色、深色、跟随系统三种模式。水滴按钮独立切换液态玻璃和不透明外观。
- 首页“研究助手”支持新建、切换和清除会话。发送消息直接运行 Agent，可输入“查论文 Transformer，然后总结第一篇”“搜图片 海边日落”或“把 example.pdf 移到 待读”。回复和历史记录支持 Markdown 排版。每轮检索过程默认折叠，展开后可逐步查看命中内容，点击引用打开原文。移动建议只生成两分钟有效的预览，确认后才会移动实际文件。
- 旧的离线会话以只读归档显示，不会作为模型上下文。普通对话根据工具返回结果选择后续动作，每轮最多 7 次决策，包含最终回答和无效调用。工具包括论文检索、图片检索、文件名查找、分节原句提取和移动提议。停止会阻止后续步骤，已发出的请求仍可能计费。文件路径和确认凭证不作为工具结果发给模型。
- 普通对话中模型服务收到的输入包括当前问题、同一会话的历史和本轮工具结果（文件名、页码及最多 30 段原文，每段最多 600 字符）。历史预算为 12,000 字符，每轮预留 32 字符结构开销。预算内完整传入，超限时保留近期完整问答，从更早的内容中提取首轮和关键词相关片段，最多四条。每次按问题从原始记录重新选择，摘录可能遗漏细节。预算独立于模型的总 token 窗口。
- 每个资料库的 SQLite 按客户端、会话和提供方明文保存完整问答，不按条数或长度自动清理。刷新后恢复问答及引用文本，临时工具面板和确认按钮不恢复。清除会话会永久删除当前编号下所有提供方的记录。浏览器身份保存在当前站点的本地存储，切换主机或端口不会自动继承。桌面端使用持久化的客户端编号。

### 深度调研

在研究助手输入框下方选择「深度调研」及 8、16 或 32 次调用上限。模型先拆解问题，随后按检索结果调整计划。调研模式只读，支持混合检索、文件名查找、图片检索、分节摘录、指定页阅读、跨论文对比和结论记录。

- **进度与恢复**　每个会话和模型组合可有一项待继续的调研。选择「暂停」后，当前请求完成时停止推进。刷新、重启或请求失败后，回到同一资料库、浏览器身份、模型和会话即可继续。关闭界面后不自动发起下一步。
- **预算与数据**　规划、工具选择、无效回答和报告生成均计入调用上限。请求前先扣一次预算，网络中断也可能消耗额度。服务接收历史、计划、阶段结论与工具返回的文件名、页码和片段。最近三步的每段原文最多 600 字符，较早已引用片段最多 160 字符，其他旧片段保留编号与来源。调用上限不能替代费用限额。
- **报告与边界**　「结束并保留记录」保存已完成的发现和未解决问题。报告可从会话中导出 Markdown，引用可跳转原文。系统校验编号和片段是否存在，结论与原文是否相符仍需复核。按页读取优先选择较长正文，每页至多六段。跨篇比较按原文关键词匹配，每篇至多两个段落。

### 研究助手模型配置

桌面端从“设置 → 模型服务”管理兼容服务。填写接口基址、文本模型和可选的视觉模型后保存。测试连接只发送固定 JSON 探针，可能计费，不读取文献内容。启用配置会刷新页面，同一宿主的资料库共享服务列表，模型服务之间隔离会话。切换回默认服务可恢复后端环境配置。

桌面端保存的密钥通过系统凭据后端访问，macOS 使用钥匙串，密钥不可回显。非密钥配置保存在应用数据目录的 workspace.sqlite3。接口基址不应包含凭据。相同基址和模型组合使用同一凭据项，保存会覆盖对应配置。移除服务前需先切换至其他服务。源码运行桌面功能需要安装 desktop 依赖组。

研究助手和后台任务的“模型服务”共用后端配置。默认使用内置提供方及其独立密钥。切换到兼容 OpenAI Chat Completions 的服务时，在启动后端的环境中设置以下变量。

| 环境变量 | 用途 |
| --- | --- |
| `MULTIMODAL_LLM_PROVIDER` | 设置为 `compatible`，也可指定已注册的提供方 |
| `MULTIMODAL_LLM_BASE_URL` | API 基址，如 `https://example.org/v1`，程序会追加 `/chat/completions` |
| `MULTIMODAL_LLM_MODEL` | 服务端模型名称，需支持 JSON 对象输出，图像问答还需支持图像输入 |
| `MULTIMODAL_LLM_API_KEY` | 该接口专用的 Bearer 密钥，从私密环境注入，不复用内置服务凭据 |

远程服务要求 HTTPS，本机回环服务支持 HTTP 和无密钥调用。兼容接口按基址和模型隔离会话。切换配置后重启服务，恢复原配置可查看对应记录。macOS 从终端启动桌面端时，在设置环境变量的同一终端运行 `./dist/Zhiyu.app/Contents/MacOS/zhiyu`。配置错误会直接报错，本地论文与图片检索不受影响。

### 后台任务与报告

| 入口 | 操作 | 输出 |
| --- | --- | --- |
| 论文库 → 论文对比 | 勾选至少两篇论文，填写对比维度 | 带页码与引用的报告 |
| 论文库 → 自动综述 | 输入主题，预览并调整候选论文 | 带原文证据的主题报告 |
| 图片或 PDF 预览 → 以图搜图 | 使用当前画面在本机匹配图片，排除同一路径 | 按设置返回 1 至 500 张相似图片及得分 |
| 图片或 PDF 预览 → 图像问答 | 输入问题，本地模式另需至少两个候选答案 | 本地相似度排序或云端自由回答 |

论文库支持表格与卡片浏览、四种检索策略、结果筛选与分页。跨页勾选后可直接发起研究任务或导出 JSON 清单。详情中的个人书目修正、收藏、阅读状态、标签与笔记保存在当前库的 workspace.sqlite3 中，不修改原件或重算向量。文件内容不变时，索引指纹用于关联移动后的文献。

研究面板提供手动选择、全部论文、指定数量和智能推荐。智能推荐取论文总数平方根向上取整作为两路候选宽度，优先勾选语义检索与关键词检索共同命中的论文，没有交集时提示核对首项。推荐属于启发式筛选，提交前可预览和增删。全部论文指当前库的全部论文，不受页面筛选影响。单任务最多 5000 篇。

快速、标准、深入模式每篇最多取 1、3、6 段，深入模式补充全文词项匹配。默认本地整理原句。选择模型服务时，每段最多 1000 字符，每次发送最多六段，跨批次使用各批代表原文再次综合，可能重复计费。模型窗口由任务设置声明，按 UTF-8 字节保守估算输入，预留输出空间。填写每百万 Token 单价可估算满窗口成本，实际费用以服务商为准。对比矩阵展示有出处的引文，覆盖率反映被引用的论文占比，不衡量结论正确性。图像问答选择模型服务时将发送问题及处理后的图片或整页 PDF 渲染图。

任务中心按客户端编号隔离，单进程串行执行，临时队列保留最多 32 条。研究任务在论文、批次或综合步骤之间检查取消请求，已发起的网络调用无法撤回。临时任务随服务退出清空。已完成的对比和综述独立保存在报告库中，支持正文搜索、重新生成、Markdown 下载及引用跳转。重新生成会重新读取当前资料，模型调用可能计费。

## macOS 桌面客户端

`dist/Zhiyu.app` 可直接打开。磁盘镜像 `dist/Zhiyu-macOS-arm64.dmg` 包含应用及 Applications 快捷方式，安装时将应用拖入 Applications。当前目标为 Apple Silicon，最低系统设为 macOS 14，与所用 ONNX Runtime 动态库的最低要求一致。应用使用本地 ad hoc 签名，未使用 Developer ID 签名或进行 Apple 公证。

应用内置 Web 界面和独立 Python 运行环境，运行时无需系统 Python、Node.js、Rust 或单独启动 Web 服务。安装包不含论文、图片、权重、索引或密钥。空资料库可以离线打开，首次使用编码模型时会下载对应权重。模型服务由后端按需读取环境变量或仓库外的密钥文件。

### 资料库与原路径索引

点击桌面工具栏左侧的资料库名称可新建或切换资料库。切换会重新加载页面，未提交的输入不会保留。默认库继续使用已有索引和导入副本。其他库分别保存在 `spaces/<标识>/`，各有独立的索引、会话、导入目录和任务中心。所有库共享本机模型。当前库及来源记录保存在应用数据目录的 `workspaces.json`。

| 操作 | 文件位置 | 适合场景 |
| --- | --- | --- |
| 导入文件 | 应用管理的副本 | 保留原件、独立归档 |
| 索引文件夹 | 选择的原始目录 | 已有论文和图片目录，避免重复占用空间 |

“索引文件夹”通过系统对话框选择目录，递归统计 PDF 和支持的图片，跳过隐藏文件及符号链接。核对目录、文件数量及目标库后开始索引。授权确认在两分钟内有效。每次只处理一个维护任务，面板关闭后任务仍继续，顶栏显示处理进度。已登记目录可在资料库面板中“重新扫描”，内容未变或重复的文件会跳过。未启用自动监听。移动或删除原件会影响可用性，断开的外置盘需要重新连接。

**原路径索引不会复制原件。预览中的移动操作会直接移动所索引的原始文件。** 若需隔离操作，应使用副本导入。系统授予的目录访问权限由本机操作系统管理；Python 服务只接受原生管道返回的目录和已登记的来源编号。

### 模型管理中心

点击桌面工具栏的“设置 → 本地模型”，可查看 BGE-M3、SigLIP 2 和 mMARCO MiniLM 的文件位置、大小、缺失项及校验状态。

- “复用已有模型”支持选择项目 `models/` 总目录或其中的 `bge/`、`siglip/`、`ranker/`。仅接入与应用清单一致且通过 SHA-256 校验的完整模型，外部目录只读。无需重算现有向量。
- “切回缓存”恢复本机缓存路径，不删除外部文件。已加载的相同权重可继续在内存中使用。切换目录后重启会从当前配置重新加载。
- “下载”补齐缓存缺失文件，支持进度显示。默认优先 ModelScope，可固定仅用 ModelScope 或 Hugging Face。下载通过校验后才写入正式文件。设置 `HF_HUB_OFFLINE=1` 会禁止联网下载。
- “校验”重新读取全部必需文件。若出现摘要错误，应检查文件来源，移走损坏的缓存文件后再下载，或重新选择有效目录。

### 数据与进程

- 默认数据目录为 `~/Library/Application Support/com.xz.zhiyu/`，可由 `MULTIMODAL_HOME` 覆盖。相对目录 `library/`、`indexes/`、`models/` 分别存放导入副本、索引和模型。外观与会话编号保存在 `desktop.json`。
- 桌面端默认使用独立资料库。下列命令仅复用开发目录的模型缓存，保留独立的桌面索引。使用自定义 `MULTIMODAL_INDEX` 时，应避免多个进程同时写入同一 Chroma 目录。
- Tauri 在启动时通过标准管道接收动态回环地址和随机路径，健康检查通过后加载系统 WebView。主窗口仅允许当前服务的页面导航。关闭应用后管道通知子进程退出，超时则回收该进程。
- 系统目录选择通过 Rust 的 rfd 适配层完成。浏览器版仅保留副本导入。自动升级及其他平台安装包尚未实现。

```bash
MULTIMODAL_MODELS="$PWD/models" dist/Zhiyu.app/Contents/MacOS/zhiyu
```

## 使用方法

[作业文档](docs/request.md)附录提供 50 篇论文和 COCO128 下载链接。样例路径为 `data/papers/` 和 `data/coco128/images/train2017/`，数据、权重、索引和本地环境均不提交到 Git。

### 导入与检索

```bash
python main.py index_papers data/papers
python main.py index_images data/coco128/images/train2017
python main.py search_paper "Transformer 的注意力机制如何工作？" --top-k 3
python main.py search_paper "残差网络" --files-only
python main.py search_paper "Q-Former 如何连接冻结的编码器？" --mode hybrid
python main.py search_paper "用自然语言监督学习图像特征" --mode rerank
python main.py search_image "街道上的公交车" -k 5
python main.py search_image "长颈鹿" --photo
```

导入会递归扫描，按 SHA-256 跳过未变化文件和字节相同的副本。相同内容保留一个可访问路径，原文件移除后再次导入可接管副本路径。论文按页切分，同一文件只返回一个最相关片段。图片支持 JPG、PNG、WebP、BMP 和 TIFF。各模式独立打分，同一查询和模式中分数越高表示排名越靠前。不同模式的分数不可直接比较。两个搜索命令均支持 `--files-only`，每行输出一个绝对路径。

| 论文检索模式 | 排序依据 | 适合的查询 |
| --- | --- | --- |
| `dense`（默认） | BGE-M3 余弦相似度 | 自然语言和跨语言检索 |
| `bm25` | SQLite FTS5，标题权重 2，正文权重 1 | 术语、缩写和专名 |
| `hybrid` | 语义与词法各取至少 10 篇，按文件做 RRF，常数 60 | 同时含语义描述与关键词 |
| `rerank` | 对融合候选的标题和代表片段使用多语言 mMARCO MiniLM 联合打分 | 可接受更高延迟的查询 |

词法索引由 Chroma 中的正文按需载入内存，需要 SQLite 启用 FTS5。一个 `Search` 实例复用一次只读快照，写入后应重新创建。单次 CLI 启动包含加载模型和构建快照的耗时。图片检索使用 SigLIP 2，`--photo` 适用于单个类别名称，完整描述可直接输入。

### 索引维护

```bash
python main.py index_status --details
python main.py index_status --images
python main.py remove_index tmp/inbox/example.pdf
python main.py index_papers tmp/inbox --rebuild
python main.py index_images data/coco128/images/train2017 --rebuild
```

`index_status` 显示文件数、分块数和失效路径数。论文详情包含从 PDF 元数据及前两页提取的标题、作者、摘要和 arXiv 编号。版式推断可能混入机构、截断作者或摘要，缺失字段允许为空。首次导入旧索引时依据文件大小和修改时间复用原向量并补齐元数据。

`remove_index` 按路径移除记录，图片需附加 `--images`，源文件保持不变。`--rebuild` 强制重新编码指定目录中的有效文件，整批成功后清理该目录下已不存在的路径。目录外的索引保持不变。批量命令在交互终端显示文件进度，结束时报告耗时和失败数。

### 论文问答与摘要

```bash
python main.py ask "Transformer 如何替代循环网络？" --mode hybrid -k 3
python main.py summarize data/papers/1706.03762.pdf
python main.py ask "Transformer 如何替代循环网络？" --mode rerank --llm deepseek
python main.py summarize data/papers/1706.03762.pdf --llm deepseek
```

`ask` 在已导入的论文中选择证据，每篇最多一个片段，默认返回三篇，支持与论文检索相同的四种模式。`summarize` 直接处理本地 PDF，优先抽取贡献、方法、结果、局限和结论等内容，无需建库。两条命令默认返回原文摘录及 PDF 物理页码，不调用云端。

指定 `--llm deepseek` 或 `--deepseek` 会发送问题或摘要指令，以及最多六段、每段最多 1000 个字符的原文。片段可能含敏感信息，调用可能计费。请求不附加本地文件路径，模型仅接收编号。返回结果逐条校验编号及原文子串，再由本地程序关联文件和页码。该校验只能确认引文存在，不能验证推理正确性。摘要基于所选片段，长文档的细节可能遗漏。

### 多轮问答和研究报告

```bash
python main.py ask "Transformer 的核心机制是什么？" --session reading
python main.py ask "它如何处理位置？" --session reading
python main.py clear_session reading
python main.py summarize data/papers/1706.03762.pdf --structured
python main.py compare data/papers/1512.03385.pdf data/papers/1706.03762.pdf --focus "架构差异"
python main.py review "视觉注意力" --mode hybrid --output review.md
```

指定会话后，索引目录下的 dialogue.sqlite3 按会话名和提供方明文保存完整问答，不自动清理。命令行问答使用最近三轮作为上下文。检索拼接最近两次提问，云端会收到同一提供方最近三轮的问题和答案摘要，每轮分别限制为 500 和 600 字符。清除命令删除该名称下所有提供方的记录。

对比接受 2 至 6 篇不同论文。综述按主题检索最多 6 篇。离线报告按关键词归类原句，指定 `--llm deepseek` 后模型根据主题或对比维度生成分栏论点。报告可指定 `--output` 写入新的 Markdown 文件，摘要指定输出时自动使用结构化模式。

### 视觉检索与问答

```bash
img=data/coco128/images/train2017/000000000072.jpg
python main.py similar_image "$img" -k 5
python main.py describe_image "$img" --labels "cat,giraffe,dog"
python main.py ask_image "$img" "What animal is pictured?" --choices "cat,giraffe,dog"
python main.py list_figures data/papers/1706.03762.pdf --page 3 --output-dir tmp/figures
python main.py similar_image data/papers/1706.03762.pdf --page 3 --figure 1
```

以图搜图复用 `index_images` 的索引，默认排除同一路径，可用 `--include-self` 包含原图。标签和候选答案按 SigLIP 2 余弦相似度排序，分值不代表概率。未提供标签时使用内置的常见类别。位图可导出至新目录，再通过 `index_images` 导入。

以下命令会上传图像并可能计费。

```bash
python main.py describe_image "$img" --llm deepseek
python main.py ask_image data/papers/1706.03762.pdf "图中包含哪些模块？" --page 3 --figure 1 --llm deepseek
```

视觉命令指定 `--llm` 时上传重新编码的 JPEG（长边最多 1600 像素）和任务或问题，不附带路径、EXIF 或 PDF 原件。PDF 只指定 `--page` 时渲染整页，包含正文和矢量图。加上 `--figure` 时读取完整嵌入位图，可能包含页面裁剪或遮挡的部分。序号按页内位图出现顺序从 1 开始，与论文图号可能不同。矢量图需使用整页模式。视觉模型可能误读细节和数字。

### 单篇与批量归档

归档会移动文件。以下示例先创建独立测试目录，在副本上操作。

```bash
mkdir -p tmp/inbox
cp data/papers/1706.03762.pdf data/papers/1512.03385.pdf tmp/inbox/
python main.py add_paper tmp/inbox/1706.03762.pdf --topics "CV,NLP,RL" --dry-run
python main.py add_paper tmp/inbox/1706.03762.pdf --topics "CV,NLP,RL"
python main.py organize_papers tmp/inbox --topics "CV,NLP,RL" --dry-run
python main.py organize_papers tmp/inbox --topics "CV,NLP,RL"
```

单篇命令在源文件所在目录归档，批量命令统一归入指定根目录的主题子目录。同名文件自动追加数字。默认在移动前索引新论文，移动后同步已有索引路径。相同内容已有可访问原件时，检索仍返回该原件。使用 `--no-index` 可跳过新论文入库，已有索引仍同步路径。`--dry-run` 仅预览分类，不移动文件或写入论文记录。批量操作遇到文件错误会继续处理其他文件，最终以非零状态退出。

### DeepSeek 云端分类

归档使用 `--llm deepseek` 显式选择提供方，兼容快捷参数 `--deepseek`。评测命令独立使用 `--deepseek`。每篇论文发送候选主题和首个非空文本块（最多 1000 个字符，可能含作者、邮箱等信息）。请求不附加文件路径、PDF 原件或图片。**预览也会发送文本并可能产生费用。** 保密材料应使用默认本地模式。

凭据优先读取进程环境变量 `DEEPSEEK_API_KEY`，其次读取 `MULTIMODAL_KEY_FILE` 指向的文件，默认路径为 `~/Documents/Notes/Private/apikey_llm.txt`。文件按三行一组存储，依次为 `[deepseek]`、`https://api.deepseek.com/v1` 和密钥。POSIX 系统须由当前用户持有文件，建议权限为 `600`。设置 `DEEPSEEK_PROFILE=deepseek-2` 可选择备用分组。密钥文件应保存在仓库外，密钥值不得写入命令行参数或项目配置。

```bash
python main.py add_paper data/papers/1706.03762.pdf --topics "CV,NLP,RL" --deepseek --dry-run
python main.py organize_papers tmp/inbox --topics "CV,NLP,RL" --deepseek --dry-run
```

分类使用 `deepseek-flash`，仅访问固定的 DeepSeek 官方 HTTPS 接口，禁止重定向。响应只能选择本地候选主题编号。请求失败或编号非法时保留对应源文件，不自动切换凭据。移除 `--dry-run` 才执行移动。

### 模型接口

[LanguageModel](src/llm/base.py) 定义 `generate(system, data, max_tokens) -> Completion`。业务层负责筛选输入与验证结果，适配器负责独立鉴权、固定端点、超时、结构化输出解析和脱敏错误。返回值包含 `data` 和可选的 `usage`，失败时抛出 `LLMError`。每个请求独立返回用量。

视觉协议 `VisionModel.generate_visual(system, data, images, max_tokens)` 接收按顺序排列的 `ImageInput` 元组，每项包含图片字节和 MIME 类型，返回相同的 `Completion`。提供方可实现任一协议或同时实现两者。`create_provider` 和 `create_vision_provider` 分别检查能力，缺少能力时直接报错。命令行每次选择一个视觉对象。

实现新供应商时，在 `src/llm/` 下实现协议并在 [PROVIDERS](src/llm/__init__.py) 注册无参工厂。注册时不读凭据，只有选择该提供方时才创建实例。未知名称与冲突选项直接报错。分类器通过构造参数接收模型，无需继承具体客户端。评测中的 DeepSeek 费用口径仅适用于对应模型。

### 自然语言任务

```bash
python main.py agent "先查论文 Transformer，然后总结第一篇"
python main.py agent "搜图片 海边日落；查论文 多模态检索"
python main.py agent "把 1706.03762.pdf 移动到 NLP" --plan-only
```

本地规则支持查论文、搜图片、总结和移动，可用分号或“然后”串联至多六步。指定 `--llm deepseek` 时只将指令和工具说明发送给模型规划，指令中可能含文件名。工具在本机执行。计划中的移动只能位于最后一步，要求索引中存在唯一同名文件，目标限定在源文件当前目录的一级子目录。去掉 `--plan-only` 后仍需在终端核对完整路径并输入 y，默认取消。移动同步索引，重名目标自动编号。

命令行工具由 `src/agent/workspace.py` 注册，描述、匹配规则和执行函数与规划器分离。调用方不提供确认入口时，仅注册只读工具。

## 技术结构

| 模块 | 职责 |
| --- | --- |
| main.py、src/cli | Typer 命令入口、参数校验、Rich 错误提示 |
| desktop/src-tauri | 桌面窗口、导航范围、启动握手与子进程生命周期 |
| desktop/build.py、desktop/backend.spec | 前后端打包、签名、原生启动验证及磁盘镜像 |
| src/workspace | 原生目录选择、资料库隔离、增量扫描、模型校验与来源配置 |
| src/desktop.py、src/web | 桌面访问隔离、工作台 API、静态页面和后台任务 |
| src/config | 默认路径、索引集合名 |
| src/parsers | PyMuPDF 解析、页内重叠分块、位图提取、页面渲染和文件扫描 |
| src/embeddings | ONNX Runtime CPU 推理、BGE-M3 文本编码和 SigLIP 2 Base 图文编码 |
| src/storage | Chroma 持久化向量索引及独立的 SQLite 对话存储 |
| src/retrieval | BM25、RRF、多语言交叉编码器和图片提示模板 |
| src/evaluation | 语料校验、分类和检索评测、离线复算 |
| src/agent | 普通对话循环、调研计划、证据工具与模型上下文管理 |
| src/llm | 结构化生成接口、提供方工厂与 Chat Completions 适配器 |
| src/services | 增量导入、文件级去重、主题分类与移动、文献报告、引用核验与视觉问答 |

分类采用论文开头最多三个文本块与候选主题的向量相似度，默认单标签。交叉领域论文和主题不匹配的论文仍会选择最接近的候选项，适合先预览。扫描件需先做 OCR。切换模型或分块策略时应更换集合名并重新导入，以免混用不同向量空间。

## 自动化评测

| 本地检索方式 | 测试范围 | 首位命中率 | 前五命中率 |
| --- | --- | ---: | ---: |
| 论文语义检索（BGE-M3） | 38 条查询 | 78.9% | 89.5% |
| 论文混合检索（RRF） | 38 条查询 | 76.3% | 92.1% |
| 图片检索（中文类别名） | 61 个类别 | 57.4% | 80.3% |
| 图片检索（英文类别名） | 61 个类别 | 63.9% | 91.8% |

前五命中率统计前五条结果中至少有一条匹配的查询比例。论文混合检索比语义检索多命中一条查询。图片测试仅覆盖物体类别，未评估复杂场景。

[评测报告](docs/evaluation.md)包含检索消融、图像双语对照、主题分类与资源消耗。运行 `python -m src.evaluation.verify benchmarks/results` 可离线复核[逐条结果](benchmarks/results/)。

评测使用 [论文清单](benchmarks/papers.tsv) 中的 50 个 arXiv ID、手工编写的问题与单标签，以及 [COCO 类别表](benchmarks/images.tsv) 和原始 YOLO 标注。目录下的论文应命名为 `<arXiv ID>.pdf`，评测前需导入完整语料。程序校验文件路径、分块数量和 SHA-256，拒绝混入其他文件或使用过期索引。

```bash
python main.py index_papers data/papers
python main.py index_images data/coco128/images/train2017
python -m src.evaluation --output tmp/eval
python -m src.evaluation.verify tmp/eval
```

`--data` 可指定同时包含 `papers/` 和 `coco128/` 的目录。自有资料库与参考语料混用时，可在导入与评测前统一设置 `MULTIMODAL_INDEX` 指向独立目录。所有检索策略使用同一批文件。结果包含逐样本 JSONL 与 `summary.json`，按开发集、测试集和全集分组。

```bash
python -m src.evaluation --output tmp/eval --deepseek
```

云端对比最多提交 50 次分类请求，按 API 用量计费。同一输出目录按论文 ID 和文件内容复用已成功的分类预测，失败样本再次运行时重试。更改模型、主题、分类提示词或测量延迟时应使用全新的输出目录。检索每次重新执行。离线核验可直接读取已提交的评测明细，不调用云端。

## 相关文档

[课程要求](docs/request.md) · [评测报告](docs/evaluation.md) · [构建与测试](docs/development.md) · [开发待办与验收清单](docs/TODO.md)
