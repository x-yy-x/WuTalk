# 成员 A 进展记录（语音处理与双向语言转换）

更新：2026-12-16

## 已完成

### 1. ASR 服务（`/api/asr`，端口 8001）
- 封装 sherpa-onnx Conformer-U2pp-Wu int8 CTC 模型（`app/backend/asr_engine.py` + `asr_service.py`）。
- 支持 multipart 上传 / JSON base64 两种输入；wav/flac/ogg 直接读，mp3/m4a/webm 通过 imageio-ffmpeg 转码；自动重采样 16k 单声道。
- 输出字段与 `docs/API_SCHEMA.md` 对齐：`dialect_text`（保留方言字）、`normalized_text`、`mandarin`（规则基线）、`language`（沪语/普通话/混说启发式）、`confidence`、`low_conf_spans`、`duration_s`、`timing_ms`、`rtf`、`tokens`。
- 错误处理：缺文件/坏音频/模型缺失返回结构化 `error`（`MISSING_AUDIO` / `ASR_FAILED` / `MODEL_MISSING` 等）。
- 已用 FastAPI TestClient 验证：multipart、base64、错误分支、`/api/translate` 双向规则基线。

### 2. 文本规范化与规则翻译（`app/backend/dialect.py`）
- 沪语词表（120+ 词）与单字表；语言检测：shanghainese / mandarin / code_mixed。
- 吴→普规则词典基线（如 侬→你、呒没→没有、勿→不、白相→玩、辰光→时候、几钿→多少钱）。
- 普→吴反向规则基线（如 今天→今朝、阿姨请问今天还有没有豇豆炒肉→……今朝还有勿有豇豆炒肉），供 UC-04 在 B 的 LLM 接入前先跑通链路。
- 书写变体归一化 `canonicalize()`（对应复现实验中 14.17%→12.89% 的分析）。

### 3. 沪语 TTS 服务（`/api/tts`，端口 8002）
- 打通官方 `CosyVoice2-Wu-SFT`（zero-shot，prompt 用 Bench 官方 `tts_prompt_wav/A0002_S0003_0_G0003_G0004_33.wav`）。
- 环境：Python 3.13 venv 复用系统 torch 2.11+cu126；CosyVoice 代码固定 commit `c93d3dda...`、Matcha-TTS commit `dd9105b3...`；模型 3.8GB 下载到 `app/tts_service/pretrained_models/CosyVoice2-Wu-SFT/`（脚本 `download_models.py`）。
- 解决的环境问题：
  - `ruamel.yaml` 0.19 与 hyperpyyaml 不兼容 → 固定 `0.18.6`；
  - 缺 hydra-core / lightning / gdown / wget / pyworld / librosa → 逐一补齐；
  - `torchaudio` 2.11 默认走 torchcodec → 在服务里 patch `torchaudio.load` 用 soundfile；
  - fp32 在 4060 8GB 上加载 OOM → 默认 `fp16=True`（峰值显存约 2.9GB，模型加载 13.2s）；
  - CosyVoice2 `inference_zero_shot` 的 prompt 参数需传 wav 路径（与服务内保持一致）。
- 实测合成（fp16，RTF≈1.5–2.2）：3.8s 语音约 9–12s；生成 4 条演示音频到 `samples/tts_demo/`（含 manifest），ASR 回环可听懂：
  - 「阿姨，今朝还有豇豆炒肉伐？」→ ASR「阿姨今朝还有缸头炒肉伐」
  - 「侬先拿身份证过来，再去窗口登记，晓得了伐？」→ ASR 几乎全对
- 失败时返回 503 `TTS_UNAVAILABLE` / `MODEL_MISSING`，前端可降级为文本显示。

### 4. 复现与评测（A 的报告素材）
- 全量 4851 条 CER 14.17%（对比论文 15.14%）；纯吴语 14.99%、沪普混说 13.36%、吴语词表字准确率 88.99%；书写变体归一化后 CER 12.89%。
- 时延：100 条随机句平均 126ms、P50 110ms、P90 183ms、最大 466ms（24.5s 长句），RTF 0.016；全量 9.75h 约 13–14 分钟。

## 待办 / 可选
- `confidence` 与 `low_conf_spans`：当前 sherpa-onnx 导出不暴露 log-prob，暂为 `null`/空；如需可后续用 onnxruntime 自算 CTC 帧置信度（优先级低）。
- `mandarin` 释义与普→吴表达：目前是规则词典基线，接 B 的 LLM 后替换/增强。
- TTS 首字/长句切分质量、是否加 instruct 情绪/语速模型（非 MVP 必需）。
- 可加 Docker/一键启动脚本（等 C 的后端 8000 就位后统一整理）。
