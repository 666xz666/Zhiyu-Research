# 本地 AI 智能文献与图像管理助手 (Local Multimodal AI Agent)

## 1. 项目简介 (Project Introduction)
本项目是一个基于 Python 的本地多模态 AI 智能助手，旨在解决本地大量文献和图像素材管理困难的问题。不同于传统的文件名搜索，本项目利用多模态神经网络技术，实现对内容的**语义搜索**和**自动分类**。本项目可以帮助各位同学理解多模态大模型的实际应用，并且可以在实际日常学习生活中帮助各位同学管理自己的本地知识库。希望各位同学可以不局限于本次作业规定的内容，通过自己的构建、扩展和维护实现自己的本地AI助手。

项目可使用本地化部署，也可以调用云端大模型 API 以获得更强的性能。

## 2. 核心功能要求 (Core Features)

### 2.1 智能文献管理
*   **语义搜索**: 支持使用自然语言提问（如“Transformer 的核心架构是什么？”）。系统需基于语义理解返回最相关的论文文件，进阶要求可返回具体的论文片段或页码。
*   **自动分类与整理**:
    *   **单文件处理**: 添加新论文时，根据指定的主题（如 "CV, NLP, RL"）自动分析内容，将其归类并移动到对应的子文件夹中。
    *   **批量整理**: 支持对现有的混乱文件夹进行“一键整理”，自动扫描所有 PDF，识别主题并归档到相应目录。
*   **文件索引**: 支持仅返回相关文件列表，方便快速定位所需文献。

### 2.2 智能图像管理
*   **以文搜图**: 利用多模态图文匹配技术，支持通过自然语言描述（如“海边的日落”）来查找本地图片库中最匹配的图像。

## 3. 技术选型与模型建议 (Technical Stack)

本项目采用模块化设计，支持替换不同的后端模型。学生可根据自身硬件条件选择本地部署或调用云端 API（如 GPT, DeepSeek 等）。

### 3.1 推荐配置 (轻量级/本地化)
*   **文本嵌入**: `SentenceTransformers` (如 `all-MiniLM-L6-v2`) —— 速度快，内存占用小。
*   **图像嵌入**: `CLIP` (如 `ViT-B-32`) —— OpenAI 开源的经典图文匹配模型。
*   **向量数据库**: `ChromaDB` —— 无需服务器，开箱即用的嵌入式数据库。

### 3.2 进阶配置建议 (高性能/多功能)
如果您拥有较好的硬件资源（如 NVIDIA GPU），可以尝试以下方案：

*   **图像描述与问答**:
    *   **Florence-2 (Microsoft)**: 轻量级全能视觉模型，支持 OCR、检测、描述。
    *   **Moondream**: 专为边缘设备设计的小型视觉语言模型。
    *   **LLaVA**: 开源多模态大模型，支持复杂的图文对话。
*   **文本理解**:
    *   **本地 LLM**: 如 `Llama-3` 或 `Qwen-2` (通过 Ollama 部署)，实现更精准的分类。

## 4. 环境要求 (Environment)

*   **操作系统**: Windows / macOS / Linux
*   **Python 版本**: 建议 Python 3.8 及以上
*   **内存**: 建议 8GB 及以上

## 5. 作业提交要求 (Submission Guidelines)

为规范作业提交与评测流程，请严格按照以下要求提交：

### 5.1 代码提交
*   **GitHub 仓库**: 将完整项目代码上传至 GitHub 个人仓库，并提交仓库链接。
*   **README 文档**: 仓库首页必须包含详细的 `README.md`，内容包括：
    *   项目简介与核心功能列表。
    *   环境配置与依赖安装说明。
    *   **详细的使用说明**（包含具体的命令行示例）。
    *   技术选型说明（使用了哪些模型、数据库等）。

### 5.2 评测接口规范
*   **统一入口**: 项目根目录下必须包含 `main.py` 文件。
*   **一键调用**: 必须支持通过命令行参数调用核心功能。参考格式如下（不限于以下示例）：
    *   导入论文库: `python main.py index_papers <dir_path>`
    *   导入图片库: `python main.py index_images <dir_path>`
    *   添加/分类论文: `python main.py add_paper <path> --topics "Topic1,Topic2"`
    *   批量整理论文: `python main.py organize_papers <dir_path> --topics "Topic1,Topic2"`
    *   搜索论文: `python main.py search_paper <query>`
    *   以文搜图: `python main.py search_image <query>`

### 5.3 演示文档
请准备一份 PDF 格式的演示报告放在仓库中（或直接包含在 README 中），内容需包括：
*   **运行截图**: 关键功能的运行结果截图（如搜索结果、分类后的文件夹结构）。
*   **演示视频 (可选)**: 录制一段屏幕录像，演示从环境启动到功能使用的全过程。

最终只需要提交一份 GitHub 仓库链接即可。

---

# Local Multimodal AI Agent (English Version)

## 1. Project Introduction
This project is a Python-based local multimodal AI assistant designed to solve the difficulty of managing large collections of local documents and images. Unlike traditional filename-based searches, this project utilizes multimodal neural network technology to achieve **semantic search** and **automatic classification** of content.

The project is designed to be flexible, supporting both fully offline local deployment (for privacy) and cloud-based large model API integration for enhanced performance.

## 2. Core Features

### 2.1 Intelligent Document Management
*   **Semantic Search**: Supports natural language queries (e.g., "What is the core architecture of Transformer?"). The system should return the most relevant paper documents based on semantic understanding. Advanced implementations can return specific snippets or page numbers.
*   **Automatic Classification & Organization**:
    *   **Single File Processing**: When adding a new paper, the system automatically analyzes the content based on specified topics (e.g., "CV, NLP, RL") and moves it to the corresponding subfolder.
    *   **Batch Organization**: Supports "one-click organization" for existing messy folders, automatically scanning all PDFs, identifying topics, and archiving them into appropriate directories.
*   **File Indexing**: Supports returning only a list of relevant files for quick location.

### 2.2 Intelligent Image Management
*   **Text-to-Image Search**: Utilizes multimodal text-image matching technology to allow users to find the best-matching images in the local library using natural language descriptions (e.g., "sunset by the sea").

## 3. Technical Stack & Recommendations

This project adopts a modular design, allowing for the replacement of different backend models. Students can choose between local deployment or calling cloud APIs (such as Gemini, GPT-4o) based on their hardware conditions.

### 3.1 Recommended Configuration (Lightweight/Local)
*   **Text Embedding**: `SentenceTransformers` (e.g., `all-MiniLM-L6-v2`) — Fast speed, low memory usage.
*   **Image Embedding**: `CLIP` (e.g., `ViT-B-32`) — OpenAI's classic open-source text-image matching model.
*   **Vector Database**: `ChromaDB` — Serverless, out-of-the-box embedded database.

### 3.2 Advanced Configuration (High Performance)
If you have better hardware resources (such as NVIDIA GPUs), consider the following options:

*   **Image Captioning & QA**:
    *   **Florence-2 (Microsoft)**: Lightweight yet powerful vision model supporting OCR, detection, and captioning.
    *   **Moondream**: Small vision-language model designed for edge devices.
    *   **LLaVA**: Open-source multimodal large model supporting complex image-text dialogue.
*   **Text Understanding**:
    *   **Local LLM**: Such as `Llama-3` or `Qwen-2` (deployed via Ollama) for more precise classification.

## 4. Environment Requirements

*   **OS**: Windows / macOS / Linux
*   **Python Version**: Recommended Python 3.8+
*   **Memory**: Recommended 8GB+ (for loading basic Embedding models)

## 5. Submission Guidelines

To standardize the submission and evaluation process, please strictly follow these requirements:

### 5.1 Code Submission
*   **GitHub Repository**: Upload the complete project code to a personal GitHub repository and submit the link.
*   **README**: The repository homepage must include a detailed `README.md` containing:
    *   Project introduction and core feature list.
    *   Environment configuration and dependency installation instructions.
    *   **Detailed usage instructions** (including specific command-line examples).
    *   Technical stack explanation (models, databases used, etc.).

### 5.2 Evaluation Interface Specification
*   **Unified Entry Point**: The project root directory must contain a `main.py` file.
*   **One-Click Execution**: Core features must be callable via command-line arguments. Reference format (not limited to):
    *   Import Paper Library: `python main.py index_papers <dir_path>`
    *   Import Image Library: `python main.py index_images <dir_path>`
    *   Add/Classify Paper: `python main.py add_paper <path> --topics "Topic1,Topic2"`
    *   Batch Organize Papers: `python main.py organize_papers <dir_path> --topics "Topic1,Topic2"`
    *   Search Paper: `python main.py search_paper <query>`
    *   Search Image: `python main.py search_image <query>`

### 5.3 Demonstration Documentation
Please submit a PDF demonstration report (or include it in the README), which must include:
*   **Screenshots**: Screenshots of key function results (e.g., search results, folder structure after classification).
*   **Demo Video (Optional)**: Record a screen capture video demonstrating the entire process from environment startup to feature usage.

---

# 附录：测试数据 (Appendix: Test Data)

为方便各位同学进行项目开发与功能测试，本次作业提供统一的参考数据，包括 50 篇论文和 128 张图片。上述数据仅用于基础功能测试，无需训练模型。鼓励各位同学自行添加其他论文和图片，根据实际需求扩展项目功能，构建自己的本地 AI 智能助手。

To facilitate project development and functional testing, this assignment provides a common reference dataset of 50 papers and 128 images. No model training is required. Students are encouraged to add their own papers and images, extend the system according to their needs, and build their own local AI assistants.

## A. 论文数据 (Paper Dataset)

以下 50 篇论文涵盖计算机视觉、自然语言处理、多模态学习、生成模型、强化学习和具身智能等方向。同学们可根据论文标题和 PDF 链接自行下载，并导入本地文献库。

The following 50 papers cover computer vision, natural language processing, multimodal learning, generative models, reinforcement learning, and embodied intelligence. Students can download the PDFs from the links below and import them into their local paper libraries.

| Paper Title | PDF Link |
| --- | --- |
| Deep Residual Learning for Image Recognition | [PDF](https://arxiv.org/pdf/1512.03385) |
| An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale | [PDF](https://arxiv.org/pdf/2010.11929) |
| You Only Look Once: Unified, Real-Time Object Detection | [PDF](https://arxiv.org/pdf/1506.02640) |
| End-to-End Object Detection with Transformers | [PDF](https://arxiv.org/pdf/2005.12872) |
| Mask R-CNN | [PDF](https://arxiv.org/pdf/1703.06870) |
| Masked Autoencoders Are Scalable Vision Learners | [PDF](https://arxiv.org/pdf/2111.06377) |
| DINOv2: Learning Robust Visual Features without Supervision | [PDF](https://arxiv.org/pdf/2304.07193) |
| DINOv3 | [PDF](https://arxiv.org/pdf/2508.10104) |
| Segment Anything | [PDF](https://arxiv.org/pdf/2304.02643) |
| SAM 3: Segment Anything with Concepts | [PDF](https://arxiv.org/pdf/2511.16719) |
| Attention Is All You Need | [PDF](https://arxiv.org/pdf/1706.03762) |
| BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding | [PDF](https://arxiv.org/pdf/1810.04805) |
| Language Models are Few-Shot Learners | [PDF](https://arxiv.org/pdf/2005.14165) |
| Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks | [PDF](https://arxiv.org/pdf/1908.10084) |
| Dense Passage Retrieval for Open-Domain Question Answering | [PDF](https://arxiv.org/pdf/2004.04906) |
| Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks | [PDF](https://arxiv.org/pdf/2005.11401) |
| The Llama 3 Herd of Models | [PDF](https://arxiv.org/pdf/2407.21783) |
| DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning | [PDF](https://arxiv.org/pdf/2501.12948) |
| Qwen3 Technical Report | [PDF](https://arxiv.org/pdf/2505.09388) |
| DeepSeek-V4: Towards Highly Efficient Million-Token Context Intelligence | [PDF](https://arxiv.org/pdf/2606.19348) |
| Learning Transferable Visual Models From Natural Language Supervision | [PDF](https://arxiv.org/pdf/2103.00020) |
| BLIP: Bootstrapping Language-Image Pre-training for Unified Vision-Language Understanding and Generation | [PDF](https://arxiv.org/pdf/2201.12086) |
| BLIP-2: Bootstrapping Language-Image Pre-training with Frozen Image Encoders and Large Language Models | [PDF](https://arxiv.org/pdf/2301.12597) |
| Flamingo: a Visual Language Model for Few-Shot Learning | [PDF](https://arxiv.org/pdf/2204.14198) |
| Visual Instruction Tuning | [PDF](https://arxiv.org/pdf/2304.08485) |
| Sigmoid Loss for Language Image Pre-Training | [PDF](https://arxiv.org/pdf/2303.15343) |
| Florence-2: Advancing a Unified Representation for a Variety of Vision Tasks | [PDF](https://arxiv.org/pdf/2311.06242) |
| GPT-4 Technical Report | [PDF](https://arxiv.org/pdf/2303.08774) |
| SigLIP 2: Multilingual Vision-Language Encoders with Improved Semantic Understanding, Localization, and Dense Features | [PDF](https://arxiv.org/pdf/2502.14786) |
| Qwen3-VL Technical Report | [PDF](https://arxiv.org/pdf/2511.21631) |
| Auto-Encoding Variational Bayes | [PDF](https://arxiv.org/pdf/1312.6114) |
| Generative Adversarial Networks | [PDF](https://arxiv.org/pdf/1406.2661) |
| Denoising Diffusion Probabilistic Models | [PDF](https://arxiv.org/pdf/2006.11239) |
| Denoising Diffusion Implicit Models | [PDF](https://arxiv.org/pdf/2010.02502) |
| High-Resolution Image Synthesis with Latent Diffusion Models | [PDF](https://arxiv.org/pdf/2112.10752) |
| Scalable Diffusion Models with Transformers | [PDF](https://arxiv.org/pdf/2212.09748) |
| Flow Matching for Generative Modeling | [PDF](https://arxiv.org/pdf/2210.02747) |
| Flow Straight and Fast: Learning to Generate and Transfer Data with Rectified Flow | [PDF](https://arxiv.org/pdf/2209.03003) |
| Wan: Open and Advanced Large-Scale Video Generative Models | [PDF](https://arxiv.org/pdf/2503.20314) |
| Mage-Flow: An Efficient Native-Resolution Foundation Model for Image Generation and Editing | [PDF](https://arxiv.org/pdf/2607.19064) |
| Playing Atari with Deep Reinforcement Learning | [PDF](https://arxiv.org/pdf/1312.5602) |
| Proximal Policy Optimization Algorithms | [PDF](https://arxiv.org/pdf/1707.06347) |
| Soft Actor-Critic: Off-Policy Maximum Entropy Deep Reinforcement Learning with a Stochastic Actor | [PDF](https://arxiv.org/pdf/1801.01290) |
| World Models | [PDF](https://arxiv.org/pdf/1803.10122) |
| RT-2: Vision-Language-Action Models Transfer Web Knowledge to Robotic Control | [PDF](https://arxiv.org/pdf/2307.15818) |
| OpenVLA: An Open-Source Vision-Language-Action Model | [PDF](https://arxiv.org/pdf/2406.09246) |
| π₀: A Vision-Language-Action Flow Model for General Robot Control | [PDF](https://arxiv.org/pdf/2410.24164) |
| V-JEPA 2: Self-Supervised Video Models Enable Understanding, Prediction and Planning | [PDF](https://arxiv.org/pdf/2506.09985) |
| V-JEPA 2.1: Unlocking Dense Features in Video Self-Supervised Learning | [PDF](https://arxiv.org/pdf/2603.14482) |
| Qwen-VLA: Unifying Vision-Language-Action Modeling across Tasks, Environments, and Robot Embodiments | [PDF](https://arxiv.org/pdf/2605.30280) |

## B. 图像数据 (Image Dataset)

使用完整的 COCO128 数据集，包含 128 张真实场景图片，用于以文搜图功能测试。

*   **数据集介绍 (Dataset Overview)**: [COCO128](https://docs.ultralytics.com/datasets/detect/coco128)
*   **下载链接 (Download)**: [coco128.zip](https://github.com/ultralytics/assets/releases/download/v0.0.0/coco128.zip)
*   **数据准备**: 下载并解压后，直接使用 `coco128/images/train2017/` 目录中的全部图片即可，无需使用 `labels/` 目录中的标注文件。

Use the complete COCO128 dataset of 128 images for text-to-image retrieval testing. After downloading and extracting the archive, use all images in `coco128/images/train2017/`. The annotation files in `labels/` are not required.
