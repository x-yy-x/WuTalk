# WuTalk · 沪语通

**面向沪语与普通话双向沟通的场景感知智能助手**

> 基于 WenetSpeech-Wu 数据集与开源模型，结合语音识别（ASR）、方言知识增强与大语言模型（LLM），实现「听懂语言 → 理解含义 → 完成沟通」的沪语/普通话双向沟通助手。

[![Paper](https://img.shields.io/badge/Paper-arXiv%3A2601.11027-b31b1b)](https://arxiv.org/abs/2601.11027)
[![Dataset](https://img.shields.io/badge/Dataset-WenetSpeech--Wu--Bench-yellow)](https://huggingface.co/datasets/ASLP-lab/WenetSpeech-Wu-Bench)

---

## 1. 项目简介

沪语（上海话）与普通话在日常交流中经常自然混说。现有翻译工具通常只做整句翻译，既不能保留方言词汇，也无法解释语境。外地学生/新上海人在食堂、社区、家庭等场景中遇到的问题，往往不只是「听不懂字面」，而是：

- 听到的词不知道是什么东西（例如食堂里说的「gang 豆」→ 可能是「豇豆」）；
- 不知道对方语气是在询问、建议还是陈述；
- 想用沪语回应，却不知道怎么表达才自然、礼貌。

**WuTalk（沪语通）** 把产品定位为 **沪语 × 普通话双向智能沟通助手**，围绕三个层次解决问题：

1. **听懂语言**：识别沪语、普通话及自然混说，输出保留方言字的逐字转写。
2. **理解含义**：解释方言词汇、地方文化、隐含语气与场景信息。
3. **完成沟通**：根据用户意图生成适合当前场景的沪语或普通话表达，并支持语音播放。

### 典型用例：食堂点餐

| 环节     | 系统输出                                                                    |
| -------- | --------------------------------------------------------------------------- |
| 原始语音 | 食堂阿姨说「今天有 gang 豆炒肉」                                            |
| 沪语转写 | 今天有 gang 豆炒肉（低置信词高亮）                                          |
| 词汇解释 | `gang豆` 可能指 **豇豆**（常见豆类蔬菜）；证据：沪语词典 + 食堂场景 |
| 场景理解 | 当前场景：食堂点餐；关键信息：菜品 / 食材                                   |
| 推荐回应 | 「这个菜多少钱一份？」                                                      |
| 反向表达 | 普通话「阿姨，今天还有豇豆炒肉吗？」→ 沪语表达建议 + 沪语语音              |

> 低置信度内容会显式标注并要求用户确认，不让 LLM 无依据地编造。

---

## 2. 功能特性（MVP）

| 编号  | 功能                    | 说明                                                                |
| ----- | ----------------------- | ------------------------------------------------------------------- |
| UC-01 | 沪语/混说语音转写与释义 | 语音 → 保留方言字的逐字转写 + 普通话释义 + 置信度                  |
| UC-02 | 方言词汇解释            | 点击「伐 / 忒 / 搿 / 呒没」等词 → 释义、发音、例句、场景、易混淆词 |
| UC-03 | 场景感知沟通卡片        | 场景判断（食堂 / 社区 / 家庭）、关键信息提取、背景解释、推荐回应    |
| UC-04 | 普通话 → 沪语表达建议  | 生成日常 / 礼貌风格的沪语表达与说明                                 |
| UC-05 | 准实时双向轮流对话      | 双方按句轮流说话，每句输出原文与对方语言释义/建议表达               |
| UC-07 | 沪语语音合成播放        | 沪语文本 → 沪语语音（CosyVoice2-Wu-SFT）                           |
| UC-08 | 历史记录与词汇收藏      | 会话历史、生词收藏（可选纠错反馈回写）                              |
| UC-09 | 词典 / 场景卡片维护     | 以 CSV/JSON 文件维护沪语知识库                                      |

可选扩展：UC-06 对话摘要与事项提取。详细用例规格见 [docs/UC_SPEC.md](docs/UC_SPEC.md)。

---

## 3. 系统架构

```
┌──────────────────────────────────────┐
│  前端交互（成员 C）                   │
│  录音 / 上传 / 转写展示 / 词条卡 /    │
│  场景卡片 / 建议回复 / TTS 播放       │
└──────────────────┬───────────────────┘
                   │ REST (JSON)
┌──────────────────▼───────────────────┐
│  后端编排 FastAPI + SQLite（成员 C）  │
└───────┬──────────────────┬───────────┘
        │                  │
┌───────▼────────┐  ┌──────▼────────────────┐
│ 语音模块 (A)   │  │ 智能理解模块 (B)       │
│ · ASR (u2++)   │  │ · 沪语词典 + 场景卡片  │
│ · 方言转写     │  │ · 检索增强 (RAG 简版)  │
│ · 文本规范化   │  │ · 场景/意图/实体抽取   │
│ · 沪语 TTS     │  │ · 词汇解释/消歧        │
│                │  │ · 推荐回应/普→沪表达   │
└───────┬────────┘  └──────┬────────────────┘
        │                  │
┌───────▼──────────────────▼───────────┐
│ 模型与数据底座                         │
│ · WenetSpeech-Wu-Bench (22.2h)        │
│ · Conformer-U2pp-Wu (sherpa-onnx)     │
│ · CosyVoice2-Wu-SFT                   │
│ · 沪语词表（4851 条转写 + 2576 句对）  │
└──────────────────────────────────────┘
```

统一 JSON 结构与 REST 接口见 [docs/API_SCHEMA.md](docs/API_SCHEMA.md)。

- **成员 A** 产出 `asr` 与 TTS 音频；
- **成员 B** 产出 `understanding` 与 `generation.wu_text`；
- **成员 C** 负责编排、持久化、前端展示与超时降级。

---

## 4. 当前进展（已完成的前期复现与基准）

前期已针对参考论文 [WenetSpeech-Wu (ACL 2026 Findings)](https://arxiv.org/abs/2601.11027) 完成推理级复现，详细记录见 [docs/REPRODUCTION.md](docs/REPRODUCTION.md)。

### 4.1 可用数据

论文宣称的 8,000h 训练集目前官方仓库**未上传数据**（仅 README）。目前公开可获取的是 **WenetSpeech-Wu-Bench**，共 22.2h、13,351 条：

| 任务                                  | 条数            | 时长  | 文件                              |
| ------------------------------------- | --------------- | ----- | --------------------------------- |
| ASR（沪语/苏州话/沪普混说逐字转写）   | 4,851           | 9.75h | `understanding/asr.parquet`     |
| 吴语→普通话翻译（AST）               | 3,000           | 4.40h | `understanding/ast.parquet`     |
| 性别                                  | 3,000           | 4.39h | `understanding/gender.parquet`  |
| 年龄                                  | 1,500           | 2.22h | `understanding/age.parquet`     |
| 情感                                  | 1,000           | 1.41h | `understanding/emotion.parquet` |
| TTS / Instruct TTS 测试文本与提示音频 | 242 句 + 27 wav | —    | `generating/`                   |

### 4.2 ASR 复现结果（官方 9.75h 测试集，CER%）

| 模型               | 论文报告 CER | 本仓库实测                                     |
| ------------------ | ------------ | ---------------------------------------------- |
| Paraformer         | 64.92        | —                                             |
| SenseVoice-small   | 46.85        | —                                             |
| Whisper-medium     | 78.24        | —                                             |
| Qwen3-ASR（商用）  | 29.31        | —                                             |
| Step-Audio2-mini   | 26.72        | —                                             |
| Conformer-U2pp-Wu  | 15.14        | **14.17**（sherpa-onnx int8 CTC greedy） |
| Whisper-medium-Wu  | 14.33        | 未跑（模型 3.27GB）                            |
| Step-Audio2-Wu-ASR | 12.85        | 未跑（需 7B 基座，8GB 显存不足）               |

### 4.3 自建的方言/混说细分分析

官方 Benchmark 没有子方言 / 混说标签，以下为项目用启发式词表自行分组后在全量 4,851 条上的实测（**非官方口径**）：

| 分组               | 条数  | 时长  | CER%            | 字符准确率       |
| ------------------ | ----- | ----- | --------------- | ---------------- |
| 吴语为主           | 1,552 | 2.79h | 14.99           | 85.01%           |
| **沪普混说** | 2,647 | 6.03h | **13.36** | **86.64%** |
| 仅普通话 / 中性    | 652   | 0.93h | 16.5–20.4      | 80–84%          |
| 全部               | 4,851 | 9.75h | **14.17** | 85.83%           |

- **沪语专门词汇**：词表覆盖的 19,701 个参考字字符准确率 **88.99%**；高频词整词全对率如 里向 99.1%、辰光 98.6%、哪能 98.4%、事体 97.2%、阿拉 97.1%。
- **书写变体误差**：的↔个、这↔搿、不↔勿、呒没→没、末→么、唻→了 等占显著比例；变体归一化后 CER 从 14.17% 降至 **12.89%**。
- **识别时延（CPU 6 线程，int8 模型）**：模型加载 0.61s，平均 110–126ms/句，RTF ≈ 0.016（约 60 倍实时），峰值内存约 325MB。

### 4.4 典型样本

[samples/](samples/) 中包含 25 条典型样本（wav + manifest.csv），覆盖纯吴语、沪普混说、普通话/中性四类，含参考转写、模型输出、CER 与命中的方言词。

---

## 5. 团队分工

三人围绕 **「语音与语言处理 → 智能理解与知识增强 → 系统开发与应用集成」** 分层协作，各有一块独立技术与实验任务，同时通过统一接口集成为一个完整产品。

| 成员             | 角色                      | 主要职责                                                                                                                           | 交付物                                                                      |
| ---------------- | ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| **成员 A** | 语音处理与双向语言转换    | 接入 ASR 模型；沪语特色转写与文本规范化；普通话→沪语发音/文本支撑；接入沪语 TTS；识别效果与错误分析                               | `/api/asr`、`/api/tts`；转写与规范化模块；CER/错误分析表                |
| **成员 B** | 方言知识库与 LLM 智能理解 | 构建沪语词典与场景卡片；LLM 词汇解释、上下文消歧、场景/意图识别、信息抽取、摘要；推荐回应与普通话→沪语表达生成；Prompt 与幻觉控制 | `/api/understand`、`/api/translate`；词典与场景库；prompt 与输出 schema |
| **成员 C** | 系统开发与应用集成        | 前后端框架、录音/上传/播放、API 编排、SQLite 历史与收藏；mock 先行与联调；部署、异常处理、测试                                     | Web 应用、后端服务、启动文档、集成测试清单                                  |

### 进度安排（3 周）

| 阶段    | 成员 A                      | 成员 B                                         | 成员 C                    |
| ------- | --------------------------- | ---------------------------------------------- | ------------------------- |
| 第 1 周 | ASR 服务跑通；TTS 环境搭建  | 词典 100 条 + 场景卡片 + prompt 初版           | 前后端骨架 + mock 全流程  |
| 第 2 周 | 规范化/纠错；TTS 跑通并封装 | `/api/understand`、`/api/translate` 接 LLM | 接 A/B 真实接口，首次联调 |
| 第 3 周 | 修 bug、冒烟、报告素材      | 词条补全、示例调优                             | 集成、演示、README、答辩  |

详细任务书见 [docs/TASKS.md](docs/TASKS.md)。

---

## 6. 目录结构

```
WuTalk/
├── README.md                 # 项目说明（本文件）
├── docs/
│   ├── UC_SPEC.md            # 用例规格（MVP 边界与验收点）
│   ├── API_SCHEMA.md         # 接口 JSON Schema 与 REST 约定
│   ├── TASKS.md              # 三人任务书与里程碑
│   └── REPRODUCTION.md       # 论文复现与基准实测记录
├── samples/                  # 25 条典型样本 wav + manifest + 说明
├── work/                     # 复现脚本、中间结果（大文件已 gitignore）
│   ├── lexicon.py            # 沪语词表与启发式分组
│   ├── score.py              # CER / 词表准确率统计
│   ├── run_full2.py          # 全量 4851 条推理脚本
│   ├── make_samples.py       # 典型样本识别与 manifest 生成
│   ├── full_results.csv      # 全量识别结果（utt_id, ref, hyp, dur）
│   ├── bench_asr_labels.csv  # 4851 条官方逐字沪语转写
│   ├── bench_asr_categories.csv
│   ├── eval_results.csv      # 300 条分层抽样结果
│   └── model/tokens.txt      # 模型字符表（5949 tokens，含方言字）
├── app/                      # 应用代码（开发中）
│   ├── backend/              # FastAPI + SQLite
│   ├── frontend/             # Web 界面
│   └── tts_service/          # CosyVoice2-Wu 推理封装（独立 Python 3.10 环境）
└── data/
    ├── lexicon/              # 沪语词典（JSON/CSV）
    └── scenarios/            # 场景卡片
```

> **未纳入 Git 的大文件**（体积原因）：`work/asr.parquet`（1.0GB）、`work/full_wav/`（1.1GB）、`work/model/model.int8.onnx`（133MB）、TTS 模型（约 6–8GB）。获取方式见下节。

---

## 7. 快速开始

### 7.1 获取数据与模型

WenetSpeech-Wu-Bench（Apache-2.0）：

```bash
# HuggingFace（国内建议 hf-mirror）
curl -L "https://hf-mirror.com/datasets/ASLP-lab/WenetSpeech-Wu-Bench/resolve/main/understanding/asr.parquet" -o work/asr.parquet
# 或 ModelScope
# https://www.modelscope.cn/datasets/ASLP-lab/WenetSpeech-Wu-Bench
```

ASR 模型（Conformer-U2pp-Wu 的 sherpa-onnx int8 导出）：

```bash
mkdir -p work/model && cd work/model
curl -L "https://hf-mirror.com/csukuangfj2/sherpa-onnx-wenetspeech-wu-u2pp-conformer-ctc-zh-int8-2026-02-03/resolve/main/model.int8.onnx" -o model.int8.onnx
cd ../..
```

Python 依赖：`pyarrow pandas numpy soundfile sherpa-onnx`。

### 7.2 复现评测

```bash
# 仅用纯文本列快速查看转写（不需要下载音频）
py -c "import pandas as pd; df=pd.read_csv('work/bench_asr_labels.csv', encoding='utf-8-sig'); print(df.head())"

# 重新统计现有全量结果的 CER / 分组 / 词表准确率
py work/score.py work/full_results.csv

# 从 parquet 重新跑全量推理（4851 条）
py work/run_full2.py
```

### 7.3 应用启动

#### 先跑演示模式（默认，不需要任何模型文件）

在仓库根目录双击 [`start_app.cmd`](start_app.cmd)，会自动创建/复用 `.venv`、安装 `app/backend/requirements-app.txt` 并启动应用：

- Web 界面：<http://127.0.0.1:8000>
- 接口文档：<http://127.0.0.1:8000/docs>

演示模式（`WUTALK_APP_MODE=mock`，默认）下，ASR 返回固定样例转写、TTS 播放 `samples/tts_demo/` 的预生成音频，理解与翻译调用成员 B 的规则引擎（真实规则结果）；界面会明确标注「演示模式」。应用层说明见 [app/README.md](app/README.md)，进展与验证记录见 [docs/C_PROGRESS.md](docs/C_PROGRESS.md)。

#### 实时模式（先启动 A/B 的真实服务，再 `start_app.cmd live`）

```bash
# ASR 服务（端口 8001，CPU 即可，模型加载 0.6s，约 110–126ms/句）
python -m uvicorn app.backend.asr_service:app --host 0.0.0.0 --port 8001

# TTS 服务（端口 8002，需用 app/tts_service/venv313 的 python，4060 GPU fp16）
app/tts_service/venv313/Scripts/python.exe -m uvicorn app.backend.tts_service:app --host 0.0.0.0 --port 8002

# 理解与翻译（端口 8003，成员 B；规则模式即可）
.venv\Scripts\python.exe -m uvicorn app.backend.understanding_service:app --host 127.0.0.1 --port 8003
```

- 应用后端（端口 8000，成员 C）已完成：接口编排 + SQLite 历史/收藏/纠错反馈 + Web 前端（`app/frontend/`，原生 HTML/CSS/JS 无构建），详见 [app/README.md](app/README.md)；
- 成员 A 的语音模块说明见 [app/backend/README.md](app/backend/README.md)、[docs/A_PROGRESS.md](docs/A_PROGRESS.md)；ASR 模型（133MB）与 TTS 模型（约 3.8GB）未入 Git，获取方式见 [work/model/README.md](work/model/README.md) 与 [app/backend/README.md](app/backend/README.md) 第 2 节，未下载前请先用演示模式；
- 2026-12-22 补记：本机已下载 ASR/TTS 模型、搭好 `venv313` 并**跑通 live 全链路**（真实 ASR → B 理解/翻译 → CosyVoice TTS），新机器重建步骤与实测数据见 [docs/C_PROGRESS.md](docs/C_PROGRESS.md) 的「真实服务联调」；随后已按 B 的本地 Qwen 路线（`start_b.cmd` + llama.cpp Vulkan）接入 LLM 增强（`mode=llm`，与 TTS 共存），详见同文档「LLM 增强」；
- 2026-12-22 收尾：补齐 **UC-06 对话小结/待办/材料**（本地 Qwen，条目标「待确认」并可回跳轮次依据）、**TTS 缓存去重**、**会话搜索**、**导出 Markdown/JSON**；接口与 UI 说明见 [app/README.md](app/README.md) 与 [docs/C_PROGRESS.md](docs/C_PROGRESS.md)；
- 2026-12-22 第三批：补齐 **ASR 声学置信度 / 低置信片段**（`app/backend/asr_confidence.py`：同一 ONNX 的 logits + kaldi fbank + CTC Viterbi 强制对齐；`confidence` 为 0..1 后验均值，低置信 token 在转写中高亮并触发 B 的待确认），说明见 [docs/C_PROGRESS.md](docs/C_PROGRESS.md)「ASR 声学置信度与低置信片段」；
- 沪语 TTS 演示音频已生成在 [samples/tts_demo/](samples/tts_demo/)。

---

## 8. 数据与致谢

本项目使用/参考的公开资源：

- **WenetSpeech-Wu / WenetSpeech-Wu-Bench**：ASLP-lab，Apache-2.0
  - GitHub: [https://github.com/ASLP-lab/WenetSpeech-Wu-Repo](https://github.com/ASLP-lab/WenetSpeech-Wu-Repo)
  - HuggingFace: [https://huggingface.co/datasets/ASLP-lab/WenetSpeech-Wu-Bench](https://huggingface.co/datasets/ASLP-lab/WenetSpeech-Wu-Bench)
  - 论文：Chengyou Wang et al., *WenetSpeech-Wu: Datasets, Benchmarks, and Models for a Unified Chinese Wu Dialect Speech Processing Ecosystem*, Findings of ACL 2026, [arXiv:2601.11027](https://arxiv.org/abs/2601.11027)
- **Conformer-U2pp-Wu sherpa-onnx 转换模型**：`csukuangfj2/sherpa-onnx-wenetspeech-wu-u2pp-conformer-ctc-zh-int8-2026-02-03`
- **CosyVoice2-Wu**：`ASLP-lab/WenetSpeech-Wu-Speech-Generation`
- **Shanghainese Word Frequency**（词典构建计划使用）：`Verbavia/shanghainese-word-frequency`（CC0）
- 参考论文：Yunpeng Liu et al., *Exploration of Whisper fine-tuning strategies for low-resource ASR*, EURASIP J. Audio Speech Music Process. 2024

## 9. 声明

- 本项目为课程项目，仅用于学习与研究；数据与模型遵循其原始许可（Apache-2.0 等）。
- 当前对外发布的 8,000h WenetSpeech-Wu 训练语料官方尚未上传；本项目基于公开的 22.2h Benchmark 与开源模型开展。
- 示例音频来自公开 Benchmark 测试集，引用时请注明来源。
