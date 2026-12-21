# 成员 C ｜ 应用开发与集成

更新：2026-12-21

## 已完成

### 1. 应用后端（`app/backend/main.py`，端口 8000）

- FastAPI 编排：`POST /api/dialogue/turn` 把 ASR、理解、翻译串成两种对话流程，并托管 `app/frontend/` 静态页面（`/`）与接口文档（`/docs`）。
  - **对方说沪语（`speaker=other`）**：音频 → A `/api/asr` → `asr.dialect_text` + `low_conf_spans` + 最近 4 轮历史 → B `/api/understand`；把 B 的 `asr.mandarin` 合并回已有 `asr`，`understanding` 原样保存。
  - **我说普通话（`speaker=me`）**：音频（可选）→ A `/api/asr`；文本 → B `/api/translate`（`cmn2wu`，`polite/casual`）→ `generation.wu_text/style/note`。沪语语音由前端点击时调用 `/api/tts`，成功后回写该轮 `generation.tts_audio_url`。
  - 输入方式：JSON `{text}`、JSON `{audio_base64, filename}`、multipart `file` 都支持；首轮不带 `session_id` 自动建会话。
- 其余接口：`POST /api/translate`（独立翻译，不写历史）、`POST /api/tts`、`GET /api/tts/files/{name}`、`GET /api/media/{turn_id}`、`GET /api/history`、`DELETE /api/history/{session_id}`、`GET/POST /api/favorites`、`DELETE /api/favorites/{id}`、`POST /api/feedback`、`GET /api/lexicon`、`GET /api/lexicon/{term}`、`GET /api/scenarios`、`GET /api/health`。
- 超时与降级：ASR 30s、B 10s、TTS 65s；下游失败将被隔离成对应块的 `null` 与 `error:{code,message,stage}`，HTTP 200 保留其余结果并照常落库；校验错误 4xx JSON；上传上限 20MB；`trust_env=False` 避免系统代理影响本机服务调用。
- 环境变量：`WUTALK_APP_MODE`（默认 `mock`）、`WUTALK_DB_PATH`、`WUTALK_RUNTIME_DIR`、`WUTALK_ASR_URL`、`WUTALK_UNDERSTAND_URL`、`WUTALK_TTS_URL` 及各超时。完整表格见 `app/README.md`。

### 2. SQLite 持久化（`app/backend/db.py`）

- 表：`sessions`、`turns`（JSON 存 asr/understanding/generation/error，另存 mode、audio_file、corrected_text）、`favorites`（按 term 去重）、`feedback`。
- 默认 `app/backend/runtime/wutalk.db`，上传音频 `app/backend/runtime/uploads/`（均已 gitignore）。
- 会话标题取首轮文本前 24 字；`context.history` 用最近 4 轮（优先 corrected_text）。
- 纠错反馈回写 `corrected_text`，原始 `text` 保留；删除会话级联删轮次并清理上传文件。

### 3. 下游客户端与两种模式（`app/backend/providers.py`）

- `LiveProvider`：HTTP 调 A（8001 ASR、8002 TTS）与 B（8003 understand/translate），统一错误对象、把 TTS 返回的相对地址重写为 8000 同源地址并代理音频文件。
- `MockProvider`：演示模式不需要模型 —— ASR 循环返回 4 条固定样例转写；TTS 按文本场景挑选 `samples/tts_demo/` 的 4 条预生成沪语音频；理解与翻译在进程内通过 ASGI 调用成员 B 的规则引擎（真实规则结果，不联网）。
- `GET /api/health` 在 live 模式并发探测三个下游 `/health`，mock 模式返回各模拟服务的说明。

### 4. Web 前端（`app/frontend/`，原生 HTML/CSS/JS，无构建）

- 三个页签：**对话**、**普→沪表达**、**词典 · 收藏**；会话历史侧栏；海派暖纸色 + 朱砂红/墨绿风格，桌面与移动端响应式。
- 对话：切换说话人、点击说话（MediaRecorder，再点停止自动发送，上限 60s）、上传音频、文字输入、示例句；对方轮次展示转写（方言词下划线可点）、普通话释义、场景/意图/实体、词条 chip、建议回应与依据、置信度；我方轮次展示沪语表达并合成播放/下载 WAV；`needs_confirmation` 时提示并禁用 TTS；转写可纠错。
- 词条弹窗：释义、读音、例句、使用场景、易混淆词、依据、置信度、收藏按钮。
- 普→沪表达：文本 + 礼貌/日常 → 沪语表达、说明、置信度、依据、合成播放、复制（不写历史）。
- 词典检索（158 条，按常用度）、收藏列表、收藏/取消。
- 所有动态文本经过 HTML 转义；录音权限失败、TTS 失败、网络错误均有中文提示。

### 5. 启动脚本与依赖

- `start_app.cmd`：默认演示模式；缺 `.venv` 时用 `py -3.13` 创建并安装 `app/backend/requirements-app.txt`，再启动 8000。`start_app.cmd live` 为实时模式（需先启动三个下游服务）。
- `app/backend/requirements-app.txt`：fastapi/uvicorn/httpx/pydantic/python-dotenv/python-multipart/pytest（版本与 B 的 requirements-b 对齐，便于进程内调用 B 规则引擎）。

### 6. 自动化测试（`tests/test_app.py` 13 个 + `tests/test_app_live.py` 1 个 + B 原有用例 6 个 = 20 个）

覆盖：健康检查；沪语文字轮次与历史；候选词 `gang 豆` 低置信确认；multipart 音频轮次 + 原声媒体；普通话→沪语 + TTS 回写 + 历史；独立翻译；收藏/查词/纠错反馈；输入校验与路径安全；删除会话清理音频；live 模式下游不可用降级；live 替身/真 B 全链路；TTS 连接超时收紧。

## 本机验证记录

- 环境：Windows，RTX 4060 Laptop 8GB；E 盘约 797GB 可用；`E:\Projects\WuTalk\.venv`（Python 3.13，应用依赖已装）。
- 测试：`.venv\Scripts\python.exe -m pytest -q tests\test_app.py tests\test_app_live.py tests\test_b.py tests\test_asr_confidence.py` → **25 passed**（应用 13 + live 联调 1 + B 原有用例 6 + ASR 置信度 5）。
- 浏览器：用无头 Edge（1440×1000 桌面、390×844 移动）实际操作界面并截图：首页 → 示例句发送 → 词条弹窗 → 收藏 → 词典检索 → 切「我说普通话」→ 生成沪语 → 合成播放（结束后按钮复位）→ 纠正转写 → 用建议回复 → 普→沪表达 → 刷新后会话/收藏/纠错仍在 → 新建会话 → 上传音频与原声播放。全程无 console error；移动端无横向溢出。
- live 链路：`tests/test_app_live.py` 通过 uvicorn 线程启动替身 ASR / 替身 TTS / 真正的 B 服务，经真实 HTTP 验证了 multipart 上传、`low_conf_spans` 透传、候选词确认、普通话→沪语、TTS 地址重写与 wav 代理；另用不可达地址验证了下游失败时的降级。

## 真实服务联调（2026-12-22 补记）

本机（RTX 4060 Laptop 8GB）已把三套服务都准备成真实可用的，并在 `live` 模式完成联调：

| 服务 | 端口 | 结果 |
| --- | --- | --- |
| ASR（Conformer-U2pp-Wu int8） | 8001 | `work/model/model.int8.onnx`（133,299,736 字节，从 hf-mirror 下载）+ 仓内 `tokens.txt`；样本 5.9s 音频识别 88.8ms（首次）、RTF≈0.0151，转写与 A 的记录一致 |
| 理解与翻译（成员 B，当时为规则模式） | 8003 | `.venv` 直接启动 `understanding_service`；158 词条 / 4 场景，无 `.env` → `mode=rules`（LLM 接入见下一节） |
| TTS（CosyVoice2-Wu-SFT，fp16） | 8002 | `venv313` + torch 2.11.0+cu126（`torch.cuda.is_available()=True`）；12 个模型文件共 3.79GB；首次加载模型 10.5–15.1s，合成 3.1–3.8s 语音约 3.9–6.1s（RTF≈1.0–1.6） |

### 新机器重建 live 环境的要点（本次实际操作）

- `.venv`：`pip install -r app/backend/requirements.txt`（本次装了 sherpa-onnx 2.0.4、soundfile 0.14.0、scipy 1.18.1 等）。
- ASR 模型：按 `work/model/README.md` 从 hf-mirror 下载到 `work/model/model.int8.onnx`。
- TTS 代码：`FunAudioLLM/CosyVoice @ c93d3dda01ae69fde8a4b2372f0e4260135599c3` 与 `Matcha-TTS @ dd9105b34bf2be2230f4aa1e4769fb586a3c824e`。本次直接下载 codeload 的 commit zip 解压到 `app/tts_service/upstream/Generation/CosyVoice` 与 `.../third_party/Matcha-TTS`（github.com 连接不稳定；`upstream/` 已 gitignore）。
- TTS 模型：按 `app/tts_service/download_models.py` 的 12 个文件清单从 hf-mirror 下载到 `app/tts_service/pretrained_models/CosyVoice2-Wu-SFT/`（共 3.79GB，已 gitignore）。
- `venv313`：`py -3.13 -m venv --system-site-packages app/tts_service/venv313`，然后：
  - `torch==2.11.0+cu126`、`torchaudio==2.11.0+cu126`（PyTorch cu126 索引；本机经系统代理下载大轮子会卡，最终用 curl 断点/分段下载到 `E:\DevCache\wutalk_wheels` 并校验 sha256 后本地安装）；
  - A 的依赖清单：`transformers==4.51.3 diffusers==0.29.0 conformer==0.3.2 einops hyperpyyaml==1.2.2 omegaconf==2.3.0 inflect==7.3.1 modelscope librosa==0.10.2 ruamel.yaml==0.18.6 hydra-core==1.3.2 lightning==2.2.4 gdown wget pyworld rich==13.7.1`；
  - 另外补齐（新 venv 无 system-site 包）：`fastapi==0.115.12 uvicorn==0.34.3`、`onnxruntime 1.32.0`、`x-transformers==2.11.24`、`openai-whisper 20250625`（旧 pin 20231117 在 py3.13 构建失败）、`tiktoken`、`matplotlib 3.11.2`、`pyarrow 27.0.0`、`pandas 3.1.2`、`numpy 2.5.5`、`soundfile` 及 torch 的基础依赖（filelock/typing-extensions/sympy/networkx/jinja2/fsspec）。
- 启动：`venv313\Scripts\python.exe -m uvicorn app.backend.tts_service:app --host 127.0.0.1 --port 8002`（建议 `PYTHONIOENCODING=utf-8`）；`start_app.cmd live` 启动 8000。

### 联调结果

- `GET /api/health`（live）→ asr/understanding/tts 三项 `reachable=true`。
- 通过 8000 上传 `samples/tts_demo/food.wav`（真实音频）→ 真 ASR「阿姨今朝还有缸头炒肉伐」→ B 规则释义「阿姨今天还有缸头炒肉吗」；0.7s 内完成首轮。
- 「我说普通话：这个小笼多少钱一份？」→ 真 B 翻译「请问，搿个小笼几钿一份？」（0.1s）。
- `POST /api/tts` → 真 CosyVoice 返回 `tts_2dd53b0b28.wav`，3.12s 音频，`timing_ms=3890.6`，`/api/tts/files/...` 走 8000 代理取回 149,804 字节 RIFF wav；音频地址回写历史。浏览器 live 模式下实测点「合成并播放沪语」：4.1s 合成 3.4s 音频并自动播放成功；截图 `docs/screenshots/app-live.png`。
- 联调中发现并修复：live 模式 TTS 读超时 65s，下游未启动时 connect 会等满 65s → LiveProvider 把 connect 超时收紧到 ≤3s、health 探测 0.8s；新增 `test_live_tts_fails_fast_when_service_down`（当时全套 18 passed，最终 25 passed）。
- 说明：真实 ASR 把「豇豆」识别为「缸头」是模型误差（A 的记录里回环也有类似错字），B 因此没命中食堂场景；当时声学置信度尚未实现（后由 C 补上，见下文「ASR 声学置信度」），源文本可纠错，不归因于编排。

## LLM 增强（2026-12-22 补记）

采用成员 B 的本地 Qwen 路线（无需 API Key），按 `docs/B_PROGRESS.md` 的约定准备在仓库上一级 `E:\Projects`：

| 组件 | 位置 / 版本 | 说明 |
| --- | --- | --- |
| llama.cpp 运行时 | `E:\Projects\llama-runtime\`（b13368, Windows Vulkan x64） | `llama-server.exe --list-devices` → `Vulkan1: NVIDIA GeForce RTX 4060 Laptop GPU` |
| 模型 | `E:\Projects\qwen2.5-3b-instruct-q4_k_m.gguf` | 2,104,932,768 字节，sha256 `626b4a66…15c62d`，hf-mirror `Qwen/Qwen2.5-3B-Instruct-GGUF` |
| B 运行环境 | `E:\Projects\.venv-b` | `py -3.13 -m venv` + `requirements-b.txt` |

- 启动：`start_b.cmd` → `work.start_b` 启动 llama-server（`--device Vulkan1 -ngl 99 -c 4096 -np 1`，127.0.0.1:18083，随机 API key）并起 B 8003。**没有写 `.env`**，密钥只在进程内；`GET 8003/health` 的 `llm_configured=true`。app 8000 无需重启，`/api/health` 自动显示 `llm_configured: true`。
- **冷启动问题与修复**：llama-server 初始 4-token 的预热之后，首个真实 understand 请求仍需 8.14s，超过 `wu_llm` 的 8s 上限，回退 `rules_fallback`。在 `work/start_b.py` 用 B 自己的 `messages()` 构造真实结构 prompt 再预热一次（`max_tokens=384`, `response_format=json_object`）。重启后**第一句** 0.92s、`mode=llm`；随后 understand 0.56–0.94s、translate 0.24–0.34s。
- 实测（本地 Qwen 与 TTS 同时加载，RTX 4060 8GB：used 4.96GB / free 3.0GB）：
  - B understand：「阿姨，今朝还有豇豆炒肉伐？」→ mode=llm，食堂点餐/询问菜品；「姆妈，侬啥辰光回屋里？」→ family/询问时间；「办居住证要带啥材料？」的普通话释义为自然语言清单。
  - B cmn2wu：「这个小笼多少钱一份？」→「请问，搿个小笼几钿一份？」；「来两碗牛肉面，不要放香菜。」→「麻烦侬，来两碗牛肉面，覅放香菜。」；「谢谢你！」→「麻烦侬了！」（均 mode=llm）。
  - 经 app 8000：文字沪语轮次 0.83s、mode=llm；普通话→沪语 0.43s、mode=llm；真音频轮次 1.28s、mode=llm；同时调真 TTS 仍成功（6.23s → 3.16s wav，status 200）。浏览器里重测：两个轮次的标签都显示「LLM 生成」，无 console error；截图 `docs/screenshots/app-live-llm.png`。
- 仍需注意：真实 ASR 把「豇豆」识别为「缸头」时，即便用了 LLM，理解仍给 general/询问 + 通用回应（输入本身有错字，模型无法纠正）；`gang 豆` 这类低置信候选按 B 的规则跳过 LLM、走确认流程。LLM 输出仍受 B 的 evidence/数字/否定校验约束。

## 收尾功能：UC-06 小结 / TTS 缓存 / 会话搜索 / 导出（2026-12-22 第二批）

- **UC-06 对话小结**：新增 B `POST /api/summarize`（`SummaryModel` 结构化输出 summary/todos/facts/materials；每条必须带轮次 id 的 `evidence`，服务端过滤无效依据，结果条目标「待确认」）与 app `POST /api/summary`（取当前会话最近 12 轮，只发送用户原话/纠正后的转写，不发送 LLM 释义）。前端侧栏新增「📋 对话小结」按钮与小结面板：`LLM 生成` 标签、轮次依据按钮（点击滚动并高亮对应轮次）、关闭按钮。`wu_llm.complete` 增加 `max_tokens` 参数（摘要用 512，默认仍 384）。
  - 实测（live + 本地 Qwen）：「办居住证要带啥材料？」3 轮社区对话 → `mode=llm`、2.7–3.8s；返回摘要 + facts + materials（身份证/户口本/两张照片），每条 `待确认` 且 `evidence` 为正确轮次 id；界面小结面板正常、点击「第 2 轮」高亮对应 turn。
  - **内容可靠性修复**：最初把 B 的 `asr.mandarin` 也发给摘要，LLM 扩写的材料清单于是被当成用户原话引用 → 已改为只发送原始文本，重新验证内容只来自对话原文（摘要输入模型 `SummaryTurn` 也移除了 `mandarin` 字段）。
  - 规则兜底：未配 LLM 时 `/api/summarize` 返回轮次统计、`mode=rules`、各项为空数组（有测试覆盖）。
- **TTS 缓存去重**：SQLite 新表 `tts_cache(cache_key = sha256(style+"\n"+wu_text), wu_text, style, result_json, created_at)`；`/api/tts` 命中即返回原 `tts_audio_url` 并带 `cached: true`，不再调用 TTS；不同语气/文本为不同键。live 实测：首次合成 4.28s 音频 6.44s，第二次请求 0.00s（cached=true）。
- **会话搜索**：`GET /api/history?q=` 按标题或任意轮次正文匹配（LIKE，转义 `%` `_` `\`）；前端侧栏搜索框 250ms 防抖。测试覆盖跨轮次正文命中、无结果、通配符按字面匹配。
- **导出**：`GET /api/history/{session_id}/export?format=md|json`（附件下载）；Markdown 含原文/纠正后/普通话释义/场景意图/关键信息/方言词语/建议回应/沪语表达/TTS 地址，JSON 为 `{exported_at, session, turns}`（含完整结构化数据）。前端侧栏有「导出 MD」「JSON」按钮，随当前会话启用/禁用。
- 测试：新增 `test_session_search_export_and_summary`、`test_tts_cache_dedupe`，并在 live 替身测试里加入缓存命中不重复调 TTS、`/api/summary` 与导出断言；当时全套 20 passed（加置信度测试后 **25 passed**）。浏览器实测搜索、小结、依据回跳、导出链接，均无 console error；截图 `docs/screenshots/app-summary.png`。

## ASR 声学置信度与低置信片段（2026-12-22 第三批）

- 背景：sherpa-onnx 2.0.4 的 `OfflineRecognitionResult` 有 `ys_log_probs` 字段，但在 Wenet CTC 导出中为空；模型 ONNX 本身输出 `log_probs [N,T,5949]`。
- 新增 `app/backend/asr_confidence.py`：`kaldi-native-fbank` 按 sherpa 的 `FeatureExtractorConfig` 复算 80 维 fbank（16k、low_freq=20、high_freq=7600（=-400 等价）、dither=0、snip_edges=False、normalize_samples=True→波形×32768、povey 窗）→ `onnxruntime` CPU 跑同一个 `model.int8.onnx` 取 `log_probs` → 对 sherpa 输出的 token 序列做 **CTC Viterbi 强制对齐** → 每个 token 对齐帧上的最大后验概率。
- 输出：`asr.confidence` = 对齐 token 后验均值（0..1，四位小数）；`asr.low_conf_spans` = 连续低于阈值的 token 合并（`term` + 取最小的 `confidence`，最多 12 个），默认阈值 **0.40**，`WUTALK_ASR_LOW_CONF` 可调。空 tokens / 失败 / 超长音频（>8000 fbank 帧，约 80s）安全返回 `confidence=null / low_conf_spans=[]`，绝不影响 sherpa 转写。
- 验证：6 个样本的 greedy decode 复算与 sherpa tokens 4 个完全一致，2 个长句有边界差异（因此用强制对齐而非 argmax 对比）；合成 logits 测试验证对齐与 span 合并；真实模型测试用噪声样本（`tests/test_asr_confidence.py`，缺模型时 skip）。29 个样本 / 808 tokens 校准：后验均值 0.891，低于 0.40 约 4.6%，低于 0.60 约 11%（太激进，不采用）。
- 真实联调：`food.wav` →「阿姨今朝还有缸头炒肉伐」、`confidence=0.9317`、`low_conf_spans=[]`（模型对错字“缸头”很自信——置信度不等于正确性）；噪声样本 → `confidence=0.921`、`low_conf_spans=[{是,0.3019},{咾,0.3929},{哪,0.0557}]`，B 的 `needs_confirmation=true`、`suggested_response="请确认“是”这部分原话。"`、置信度 `low` 并跳过 LLM（`mode=rules`）。ASR 每句多一次 onnxruntime 推理（约 74–157ms CPU）用于置信度（首个请求还会初始化 ORT session）。
- 前端：`声学置信度：92%` 百分比显示；低置信 token 在转写里琥珀色高亮（若同时是词条仍可点击）；bubble 内增加「低置信片段 是 · 30% / 咾 · 39% / 哪 · 6%」提示行 +「请核对原话或向对方确认」。B 仍输出黄色待确认 alert、相关词条置信度 low、`needs_confirmation` 时禁用 TTS 合成。
- 测试：新增 `tests/test_asr_confidence.py` 5 个（4 个合成 + 1 个真实模型），全套 **25 passed**（应用 13 + live 1 + B 6 + 置信度 5）。浏览器实测截图 `docs/screenshots/app-confidence.png`，无 console error。
- 依赖：`app/backend/requirements.txt` 增加 `onnxruntime>=1.20`、`kaldi-native-fbank>=1.20`（装在 E 盘 `.venv`：onnxruntime 1.32.0 / knf 1.24.0；均无大模型下载）。

## 仍未完成 / 依赖外部资源

- LLM 增强已按上面的本地 Qwen 方式接入（`start_b.cmd`，`mode=llm`）；若换机器没有 `E:\Projects` 下的 `llama-runtime`、Qwen GGUF、`.venv-b`，请按本节准备，或按 `docs/B_PROGRESS.md` 在 `.env` 配云端 API（云端 B 未实测）。没有这些时 B 自动回退规则模式（`mode=rules`），应用仍可用。
- ASR 声学置信度 / 低置信片段已补齐（见上节）；它的局限是「后验 != 正确率」：错字仍可能高置信（`food.wav` 的“缸头” confidence 0.93 无低置信），阈值默认 0.40 可调。
- UC-06 小结 / TTS 缓存去重 / 会话搜索 / 导出 / 声学置信度 **均已补齐**。真正未做的仅剩非目标与可选打磨：对话录音的流式逐字识别、说话人分离（均为 UC 非目标）、会话重命名、批量导出全部会话、摘要结果持久化/编辑等。
- 小结由 3B 模型生成，措辞可能重复（如把「对方确认」写成重复主语）、把疑问句当确认，偶发 `todos` 为空——界面已统一标「待确认」并要求回看原文；摘要只读原始文本，不采用 LLM 释义。
- 模型、运行时与 venv 均未入 Git（`.gitignore`），新机器按上面的要点重建即可。
