# 三人任务书（MVP，快速搭出可用应用）

目标：先把应用搭起来、功能都有；评测从简（用现有 4851 条 CER 结果和基本冒烟测试即可）。时间按 3 周、每周每人 12–15h 估算。

## 成员 A：语音处理（ASR + 规范化 + TTS）

- **A1 ASR 服务**：用已有 `work/model/model.int8.onnx`（sherpa-onnx，CPU，6 线程）封装 `/api/asr`；模型启动加载一次（0.6s）；支持 wav/mp3 输入转 16k；返回 `dialect_text`、`confidence`（低置信片段可先留占位）、耗时。参考 `work/run_full2.py`。
- **A2 沪语转写与规范化**：保留方言字直接输出；加基础后处理（标点/空格清理、可选规则纠错）；`mandarin` 释义先走简单词典映射/占位，完整翻译由 B/LLM 接口补。
- **A3 沪语 TTS（本次加入 MVP，最高风险项）**：
  - 方案：clone `WenetSpeech-Wu-Repo` 的 `Generation/` 或官方 CosyVoice2-Wu-SFT；用 `uv` 建独立 Python 3.10 环境（本机有 `uv.exe`）；模型从 `hf-mirror`/ModelScope 下载 `ASLP-lab/WenetSpeech-Wu-Speech-Generation`（CosyVoice2 基座 + CosyVoice2-Wu-SFT，约 6–8GB，可放 D:/E 盘，D 当前约 10GB、E 约 18GB）。按 README：`ln -s CosyVoice2/* CosyVoice2-Wu-SFT/` + `mv SFT.pt llm.pt`，用 `inference_zero_shot` 配 prompt wav/text。
  - 封装成 `POST /api/tts`（8002 端口独立进程）；前端可播放/下载 wav；失败返回明确错误，前端降级为文本。
  - **时间盒 2 天**；若环境/显存卡死，降级为预生成 20–30 条演示音频 + 文本展示，并记录问题。
- **A4 评测（从简）**：沿用已有全量结果（CER 14.17%，分组：纯吴语 14.99% / 混说 13.36% / 吴语词表字准确率 88.99% / 归一化后 12.89%），整理成报告表格即可；冒烟测试：抽 20 条 Bench wav 跑通服务接口。

## 成员 B：方言知识库 + LLM 理解

- **B1 沪语词典（先 100–200 条）**：来源 `work/bench_asr_labels.csv` 词频、2576 组 ASR↔AST 平行句对、HF `Verbavia/shanghainese-word-frequency`（2524 词，CC0，带拼音/词性/英文释义）。字段：词/写法、拼音（有则填）、普通话释义、例句、使用场景、易混淆词。存 `data/lexicon/*.json|csv`。
- **B2 场景卡片**：先做食堂点餐（菜品/食材/数量/价格/礼貌回应），另备社区/家庭各几条示例；JSON 存 `data/scenarios/`。
- **B3 LLM 理解接口**：实现 `/api/understand` 与 `/api/translate?direction=cmn2wu`；输入转写+历史上下文 → 输出结构化 JSON（scene/intent/entities/explanations+evidence/confidence/suggested_response/wu_text）；低置信不编造；接 DeepSeek/Qwen API（key 放 `.env`，不提交），保留本地小模型备用接口。
- **B4 词典检索**：简单关键词/最长匹配命中词条，拼进 prompt 作为证据（RAG 简版）；无需向量库。
- **B5 评测（从简）**：手工抽 30–50 条场景句看输出是否合理即可，不做正式盲评。

## 成员 C：系统开发与集成

- **C1 接口与后端**：FastAPI（8000 端口）+ SQLite；按 `docs/API_SCHEMA.md` 实现 `/api/dialogue/turn` 编排、`/api/history`、`/api/favorites`、`/api/feedback`；请求超时与降级（understand 超时 10s 只回 asr）。
- **C2 前端**：单页 Web：录音（MediaRecorder）/上传、转写展示（方言字高亮/低置信标注）、普通话释义、点击词条弹卡、场景卡片、建议回复、TTS 播放按钮、对话历史、收藏。先用最简 HTML/JS 或模板，别过度设计。
- **C3 Mock 先行**：第 1 周用 `mock/` 固定 JSON 跑通全流程；第 2 周替换 A/B 真实接口。
- **C4 集成与部署**：本地脚本一键启动（后端+ASR+TTS）；异常处理、日志、CORS；写 README 启动说明；冒烟测试清单（每个 UC 至少一条路径）。
- **C5 用户小测（可选/从简）**：找 3–5 位同学走一遍食堂场景，记录问题清单即可。

## 里程碑

| 时间 | A | B | C |
|---|---|---|---|
| 第 1 周 | ASR 服务接口跑通；TTS 环境开始搭 | 词典 100 条 + 场景卡片 + LLM prompt 初版 | 后端/前端骨架 + mock 全流程 |
| 第 2 周 | 规范化/纠错；TTS 跑通并封装（或触发降级） | `/api/understand`、`/api/translate` 接真实 LLM | 接 A/B 接口，联调一次 |
| 第 3 周 | 修 bug、冒烟、报告素材 | 词条补全、示例对话调优 | 集成、演示录屏、README、答辩 PPT |

## 风险与兜底
- TTS 环境重：独立 venv、时间盒 2 天、失败降级预生成音频。
- 磁盘：D 盘约 10GB 空闲，E 盘约 18GB；必要时把模型放 E 盘。
- LLM 无 key：先本地 Qwen 小模型兜底；`.env` 不入库。
- 不要让评测挤占搭建时间：功能跑通优先，数字直接用已测好的 CER/BLEU 结果。
