# 应用层（成员 C）· WuTalk 沪语通 Web 应用

应用层把成员 A 的语音模块与成员 B 的理解/翻译模块，编排成一款可以直接使用的双向沟通助手。

```
浏览器（app/frontend/，原生 HTML/CSS/JS，无需构建）
      │ 同源 fetch（/api/*）
FastAPI 应用后端（app/backend/main.py，端口 8000）
      ├─ SQLite（app/backend/db.py）        会话 / 轮次 / 收藏 / 纠错反馈
      ├─ 编排与降级（main.py）              /api/dialogue/turn、/api/tts、/api/history …
      ├─ 演示模式（providers.py · mock）    固定 ASR 样例 + 进程内 B 规则引擎 + 预生成沪语音频
      └─ 实时模式（providers.py · live）    HTTP → ASR 8001 · TTS 8002 · 理解与翻译 8003
```

## 一键启动（演示模式，默认）

在仓库根目录双击 `start_app.cmd`，或在命令行执行：

```bat
cd /d E:\Projects\WuTalk
start_app.cmd
```

脚本会在缺少 `.venv` 时用 `py -3.13 -m venv .venv` 创建环境并安装 `app/backend/requirements-app.txt`，然后启动
<http://127.0.0.1:8000>（接口文档：<http://127.0.0.1:8000/docs>）。

**演示模式不需要任何模型文件**：

- 语音识别返回 4 条固定样例转写（录音 / 上传均可触发，按顺序循环）；
- 沪语语音播放的是 `samples/tts_demo/` 里成员 A 预生成的 4 条样例音频（按文本场景挑选），界面上会明确标注「演示模式」；
- 理解与翻译在进程内调用成员 B 的规则引擎（`app/backend/understanding_service.py`），所以词典释义、场景判断、候选词确认、普→沪表达都是真实规则结果；
- 如果仓库根目录的 `.env` 配好了 `WUTALK_LLM_BASE_URL`，B 的规则模块也会尝试调用该 LLM（与 B 的真实服务一致）。

也可以不用脚本手动启动：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.backend.main:app --host 127.0.0.1 --port 8000
```

## 界面与功能

| 功能 | 说明 |
| --- | --- |
| 双向对话 | 底部切换「🧑‍🍳 对方说沪语」/「🙋 我说普通话」。对方说沪语 → 方言转写 + 普通话释义 + 场景/意图/实体 + 方言词条 + 建议回应；我说普通话 → 沪语表达建议 + 播放/下载沪语语音。 |
| 录音 / 上传 / 文字 | 点击说话（MediaRecorder，再点一下停止并发送，最长 60 秒）；上传 wav/mp3/m4a/webm/ogg 等音频（≤20MB）；文字直接输入回车发送。输入区可切换「礼貌 / 日常」语气（对普→沪生效）。 |
| 方言词条卡 | 转写中命中的方言词带下划线，点击（或点词条 chip）弹出词条卡：释义、读音、例句、使用场景、易混淆词、置信度、依据；可收藏。 |
| 场景理解卡 | 场景徽章（食堂点餐 / 社区服务 / 家庭交流 / 日常交流）、意图、关键实体（菜品/食材/数量/价格）、词条证据、理解置信度；`needs_confirmation` 时高亮提示先确认。 |
| 声学置信度 | 转写显示 `声学置信度：92%`；低于阈值（默认 0.40）的 token 在转写中琥珀色高亮，并列出「低置信片段 是 · 30% / 咾 · 39%…」提示行，请用户核对或确认；这些 spans 原样传给 B，会触发 `needs_confirmation`（先确认原话再翻译/合成 TTS）。 |
| 建议回应 | 「用这句话回复 →」会把建议回应填进输入框并切到「我说普通话」，一键生成沪语表达。 |
| 沪语 TTS | 合成按钮在有结果后才出现；合成中显示进度，成功后自动播放并给出下载 WAV；失败时在卡片内提示并保留文字。`needs_confirmation` 为真时按钮禁用，必须先确认原话。 |
| 纠错转写 | 对方轮次可「✎ 纠正转写」：保存为反馈并回写该轮 `corrected_text`，后续上下文使用纠正后的文本（原始 `text` 保留）。 |
| 历史 | 左侧会话列表（首轮文本作标题、轮数、时间）；点击恢复整段对话（含已合成的 TTS 音频地址）；可删除会话（会同时清理上传的音频）。 |
| 对话小结（UC-06） | 侧栏「📋 对话小结」→ `POST /api/summary`：LLM（本地 Qwen）基于最近轮次整理摘要、待办、关键信息、材料清单；每条带「待确认」与轮次依据按钮，点「第 N 轮」可回到原话核对。模型失败/未配置时退化为轮次统计（`mode=rules` / `rules_fallback`）。 |
| 会话搜索 | 侧栏搜索框，按标题或任意轮次正文匹配（`GET /api/history?q=`），250ms 防抖；无结果时给出提示。 |
| 导出 | 侧栏「导出 MD / JSON」：`GET /api/history/{session_id}/export?format=md|json` 下载完整对话记录（原文、纠正、释义、场景、词条、沪语表达、TTS 地址）。 |
| 普→沪表达 | 独立工具页：普通话文本 + 礼貌/日常语气 → 沪语表达、说明、置信度、依据；可合成播放、复制。不写入会话历史。 |
| 词典 · 收藏 | 本地沪语词典 158 条，可按词/释义/例句/读音搜索；词条卡收藏/取消；收藏列表持久化在 SQLite。 |
| TTS 缓存 | 相同（语气, 文本）的沪语合成只真正调用一次 TTS；结果地址写入 SQLite `tts_cache`，跨重启复用（`/api/tts` 返回 `cached: true`）。本机 live 实测：首次 6.44s，重复请求 0.00s。 |

> 截图（1440×1000）：`docs/screenshots/app-dialog.png`、`app-word-card.png`、`app-dictionary.png`、`app-compose.png` 为演示模式；`app-live.png` 为 live 模式（真实 ASR / B / CosyVoice TTS）下的实际运行画面；`app-live-llm.png` 为接入本地 Qwen 后（结果标签「LLM 生成」）的实际画面；`app-summary.png` 为 LLM 对话小结面板；`app-confidence.png` 为声学置信度与低置信片段高亮的实际画面。

## 两种运行模式

| | `WUTALK_APP_MODE=mock`（默认） | `WUTALK_APP_MODE=live` |
| --- | --- | --- |
| ASR | 固定样例转写（循环 4 条） | `POST {WUTALK_ASR_URL}/api/asr`（multipart `file`） |
| 理解 / 翻译 | 进程内调用 B 的规则引擎，不联网 | `POST {WUTALK_UNDERSTAND_URL}/api/understand`、`/api/translate` |
| TTS | 预生成样例音频（`samples/tts_demo/*.wav`） | `POST {WUTALK_TTS_URL}/api/tts`，并经 8000 代理 `/api/tts/files/*` |
| 适用 | 无模型、无 GPU、快速演示与 UI 开发 | 已按各自 README 启动 A / B / TTS 服务之后 |

实时模式启动：`start_app.cmd live`（或设置 `WUTALK_APP_MODE=live` 后手动 uvicorn）。

### 实时模式需要先启动的三个服务

| 服务 | 端口 | 启动方式（详见各自 README） |
| --- | --- | --- |
| ASR（成员 A） | 8001 | 按 `work/model/README.md` 下载 `work/model/model.int8.onnx`（133MB，未入 Git），安装 `app/backend/requirements.txt` 后：`.venv\Scripts\python.exe -m uvicorn app.backend.asr_service:app --host 127.0.0.1 --port 8001` |
| TTS（成员 A） | 8002 | 按 `app/backend/README.md` 第 2 节准备 `app/tts_service/venv313`、CosyVoice 代码与 `pretrained_models/CosyVoice2-Wu-SFT`（约 3.8GB）后：`app/tts_service/venv313/Scripts/python.exe -m uvicorn app.backend.tts_service:app --host 127.0.0.1 --port 8002` |
| 理解与翻译（成员 B） | 8003 | 推荐用 B 的 `start_b.cmd`（本地 Qwen + llama-server，会同时起 18083 与 8003；配置见 `docs/B_PROGRESS.md`）；或 `.venv\Scripts\python.exe -m uvicorn app.backend.understanding_service:app --host 127.0.0.1 --port 8003`（未配置 `.env` 时自动走规则模式）。本机现已用 `start_b.cmd` 接入本地 Qwen，`llm_configured=true`，结果标签为「LLM 生成」。 |

- 三个服务与 8000 的地址都可以用环境变量覆盖（见下表），默认都是 `127.0.0.1`。
- 下游失败不会让整轮请求 500：能保留的块照常返回，失败块为 `null`，顶层 `error = {code, message, stage}`；校验类错误返回 4xx JSON `{error:{code,message}}`。
- 超时：ASR 30s、理解/翻译 10s（沿 B 的建议）、TTS 65s，音频大小上限 20MB。都可用环境变量调整。**连接超时单独收紧到 ≤3s**（health 探测 0.8s）：下游没启动时快速失败并在卡片内提示，不会让按钮空等整个读超时。
- 演示模式与实时模式的下游接口约定完全一致；本机（2026-12-22）已下载 ASR/TTS 模型并搭好 `venv313`，**live 全链路已实测通过**：上传 `samples/tts_demo/food.wav` → 真 ASR「阿姨今朝还有缸头炒肉伐」→ B 释义；「我说普通话」→ 真 B 翻译「请问，搿个小笼几钿一份？」→ CosyVoice 真合成 3.12s 沪语 wav（约 3.9s）。无模型环境仍可用 `mock` 走通全部页面。详见 `docs/C_PROGRESS.md` 的「真实服务联调」。

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `WUTALK_APP_MODE` | `mock` | `mock` 演示模式 / `live` 实时模式 |
| `WUTALK_DB_PATH` | `app/backend/runtime/wutalk.db` | SQLite 文件路径（已 gitignore） |
| `WUTALK_RUNTIME_DIR` | `app/backend/runtime` | 运行期目录，上传音频保存在其 `uploads/` 下 |
| `WUTALK_ASR_URL` | `http://127.0.0.1:8001` | 成员 A 的 ASR 服务 |
| `WUTALK_UNDERSTAND_URL` | `http://127.0.0.1:8003` | 成员 B 的理解与翻译服务 |
| `WUTALK_TTS_URL` | `http://127.0.0.1:8002` | 成员 A 的 TTS 服务 |
| `WUTALK_ASR_TIMEOUT` | `30` | 秒 |
| `WUTALK_B_TIMEOUT` | `10` | 秒，理解/翻译 |
| `WUTALK_TTS_TIMEOUT` | `65` | 秒 |
| `WUTALK_MAX_AUDIO_MB` | `20` | 上传/录音大小上限 |
| `WUTALK_FRONTEND_DIR` | `app/frontend` | 前端静态目录（一般不用改） |

## 应用后端接口（8000）

所有 `/api/*` 返回 JSON（UTF-8）。完整交互式文档见运行后的 `/docs`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 应用状态、当前模式、数据库状态、三个下游服务的可达性 |
| POST | `/api/dialogue/turn` | 核心编排。JSON：`{text, speaker?, session_id?, style?}`；或 multipart：`file` + `speaker`/`session_id`/`style`；也支持 JSON `audio_base64`。`speaker`：`other`=对方说沪语（默认）/ `me`=我说普通话；`style`：`polite`（默认）/`casual`。不传 `session_id` 会自动新建会话。 |
| POST | `/api/translate` | 独立翻译（不写历史）：`{text, direction?: "wu2cmn"|"cmn2wu", style?, context?.history?, low_conf_spans?}`，转发 B 的响应（含 `translation`、`generation.wu_text`、`mode`、`needs_confirmation`、`confidence`、`evidence`）。 |
| POST | `/api/tts` | `{wu_text, style?, turn_id?}` → `{tts_audio_url, timing_ms, duration_s, error, cached}`；相同 `(style, wu_text)` 命中 SQLite `tts_cache` 时不重复合成（`cached:true`）；带 `turn_id` 时把音频地址回写到该轮 `generation.tts_audio_url`。失败返回 503/504 与 `error`。 |
| GET | `/api/tts/files/{name}` | 返回 wav（live 模式代理自 8002；mock 模式为 `samples/tts_demo/` 的样例）。 |
| GET | `/api/media/{turn_id}` | 该轮上传/录制的原始音频（供「▶ 原声」播放）。 |
| GET | `/api/history` | 无参数：`{sessions:[{id,title,created_at,updated_at,turn_count,preview}], q}`；带 `?q=关键词` 时按标题或任意轮次正文过滤（`%`/`_` 按字面匹配） |
| GET | `/api/history?session_id=` | `{session, turns:[...]}`（含 asr/understanding/generation/error/corrected_text/input_audio_url） |
| GET | `/api/history/{session_id}/export?format=md\|json` | 导出会话：Markdown（默认，`text/markdown`）或 JSON（`{exported_at, session, turns}`）；响应带 `Content-Disposition: attachment` 文件名 `wutalk-{session_id}.md/.json` |
| POST | `/api/summary` | `{session_id}` → UC-06 小结：`{session_id, summary:{summary, todos, facts, materials}, mode, turns_used, timing_ms, error}`；每个条目 `{text, evidence:[turn_id], status:"待确认"}`。只把原始对话文本（最多最近 12 轮）发给 B `/api/summarize`；没有依据的条目不返回 |
| DELETE | `/api/history/{session_id}` | 删除会话及其轮次、上传音频 |
| GET | `/api/favorites` | `{favorites:[...]}` |
| POST | `/api/favorites` | `{term, meaning?, reading?, example?, scene?, confusable?, evidence?, confidence?, source_turn_id?}` → 新收藏 201，重复 term 返回已有项 200 |
| DELETE | `/api/favorites/{id}` | 取消收藏 |
| POST | `/api/feedback` | `{turn_id 或 utt_id, before, after}` → `{ok, feedback_id, turn}`；记录纠错并回写该轮 `corrected_text`（原始 `text` 保留） |
| GET | `/api/lexicon?q=&limit=` | 词典检索；无 q 时按常用度返回（默认前 50，上限 200） |
| GET | `/api/lexicon/{term}` | 单条词条 `{entry, favorited}`；找不到 404 `LEXICON_NOT_FOUND` |
| GET | `/api/scenarios` | 4 张场景卡（食堂/社区/家庭/通用）及示例 |

### `/api/dialogue/turn` 响应结构

在 `docs/API_SCHEMA.md` 的统一结构上追加了应用层需要的标识字段：

```jsonc
{
  "request_id": "…", "turn_id": "t_…", "session_id": "s_…", "seq": 1,
  "input_type": "audio | text", "speaker": "other | me",
  "text": "本轮文本（audio 时为转写结果）",
  "asr": { "dialect_text": "…", "mandarin": "…", "confidence": 0.92, "low_conf_spans": [{"term": "咾", "confidence": 0.39}], "…": "…" },
  "understanding": { "scene": "cafeteria_ordering", "intent": "询问菜品", "entities": {}, "explanations": [],
                     "suggested_response": "…", "needs_confirmation": false, "confidence": "medium", "evidence": [], "timing_ms": 1 },
  "generation": { "wu_text": "…", "style": "polite", "note": "…", "tts_audio_url": null,
                  "needs_confirmation": false, "confidence": "medium", "evidence": [], "mode": "rules" },
  "error": null,                 // 失败时 {code, message, stage}
  "mode": "rules | llm | rules_fallback",
  "created_at": "…Z", "input_audio_url": "/api/media/t_… | null"
}
```

- **对方说沪语（other）**：音频 → A `/api/asr`；把 `asr.dialect_text`、最近 4 轮历史、`asr.low_conf_spans` 传给 B `/api/understand`；把 B 返回的 `asr.mandarin` 合并进已有 `asr`，`understanding` 原样保留（含 `needs_confirmation`、`explanations` 的 evidence/confidence）。文字输入的沪语会补一个轻量 `asr` 块（`source: "text_input"`），以便统一读取普通话释义。
- **声学置信度（C 补充）**：`asr.confidence` 为 0..1 的 token 后验均值，`asr.low_conf_spans` 形如 `[{"term":"咾","confidence":0.39}]`（连续低后验 token 合并，默认阈值 0.40，`WUTALK_ASR_LOW_CONF` 可调）。由 `app/backend/asr_confidence.py` 在同一 `model.int8.onnx` 上二次计算（onnxruntime `log_probs` + kaldi-native-fbank 特征 + CTC Viterbi 强制对齐 sherpa 的 tokens）；失败/超长音频自动退回 `confidence:null` / 空列表，不影响转写。**它是模型后验，不代表正确率**：模型可能高置信地写错字（如真实样本把「豇豆」识别成「缸头」，`confidence` 0.93 且没有低置信片段）。
- **我说普通话（me）**：音频 → A `/api/asr` 得到文本；B `/api/translate`（`direction: cmn2wu, style`）→ `generation.wu_text/style/note`。TTS 不在这一请求里自动触发，而由前端在用户点「合成并播放」时调用 `/api/tts`（因为真实 TTS 需 9–12 秒）；`/api/tts` 成功后会把 `tts_audio_url` 写回该轮。
- **失败降级**：任意下游失败只把对应块置 `null` 并填 `error`，已得到的 ASR 转写仍会入库、仍可看与纠正。ASR 整体失败/空转写时不创建轮次，直接返回带 `error` 的响应（HTTP 200），前端 toast 提示。
- **待确认**：`needs_confirmation=true` 时前端显示黄色警示并禁用 TTS 合成按钮；服务端 `/api/tts` 仍可独立对任意文本合成（该标记是交互约束，不是安全边界）。
- 演示模式下，ASR 块带 `mock: true`；`/api/tts` 返回带 `mock: true` 与说明文字。`understanding` / `translate` 走 B 规则引擎时 `mode = "rules"`。

## 数据与文件

- SQLite 表：`sessions`（id/title/时间）、`turns`（seq、speaker、input_type、text、asr_json、understanding_json、generation_json、error_json、mode、audio_file、audio_mime、corrected_text、created_at）、`favorites`、`feedback`、`tts_cache`（cache_key / wu_text / style / result_json，按 `sha256(style+"\\n"+text)` 去重）。
- 默认位置：`app/backend/runtime/wutalk.db`；上传/录音文件：`app/backend/runtime/uploads/{turn_id}.{ext}`。两者均已写入 `.gitignore`。
- 会话标题取首轮文本前 24 个字符；最近 4 轮（优先 `corrected_text`）作为 B 的 `context.history`。
- 删除会话会级联删除轮次并清理上传文件；收藏与反馈表保留（`turns` 删除后 feedback 的 `turn_id` 不再有对应轮次）。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\test_app.py tests\test_app_live.py tests\test_b.py tests\test_asr_confidence.py
```

- `tests/test_app.py`（13 个）：演示模式健康检查；文字/音频对话；候选词确认；普通话→沪语 + TTS 落库；独立翻译；收藏/查词/纠错；输入校验；删除会话清理音频；live 模式下游不可用时的降级；TTS 连接超时收紧；**会话搜索（跨轮次正文 / 通配符转义）+ 导出 MD/JSON + 小结规则兜底**；**TTS 缓存去重（同文本/不同语气/跨重启）**。
- `tests/test_app_live.py`（1 个）：用本地替身 ASR/TTS 服务 + 真实的 B 规则服务，经真实 HTTP 走 live 链路（multipart 上传、`low_conf_spans` 透传与 `needs_confirmation`、B 的 `asr.mandarin` 合并、`cmn2wu` 翻译、TTS 地址重写与 wav 代理、缓存命中不重复调用 TTS、`/api/summary` 与导出）。
- `tests/test_b.py`（6 个，成员 B 原有）：确认应用层没有破坏 B 的模块。
- `tests/test_asr_confidence.py`（5 个）：合成 logits 验证 CTC Viterbi 强制对齐（含 argmax 与 sherpa tokens 不一致的情形）、低置信 span 合并与阈值、未知 token/超长音频降级；有 `work/model/model.int8.onnx` 时再跑真实模型测试（缺模型自动 skip）。合计 **25 个通过**。

## 前端实现说明

- 无框架、无构建步骤：`app/frontend/index.html` + `styles.css` + `app.js`（由 FastAPI `StaticFiles` 托管在同源 8000）。
- 数据驱动 DOM，所有动态文本都先经 `esc()` 转义再插入模板；转写里命中的词条用非重叠最长匹配包裹成 `<button class="term-link">`。
- 播放统一用一个 `Audio` 对象并跟踪 `playingKey`，合成按钮、原声按钮与撤销状态由 `updatePlayButtons()` 同步。
- 录音使用 `navigator.mediaDevices.getUserMedia` + `MediaRecorder`，需在 `localhost/127.0.0.1` 或 HTTPS 下使用；拒绝权限时提示改用上传/文字。
- 响应式：≤960px 侧边栏变为抽屉（☰ 历史），≤760px 表单与导航重排；已用 390×844 视口检查无横向溢出。

## 已知限制 / 后续

- 演示模式的 ASR 文本与 TTS 音频是固定样例，不代表当前说话/当前输入；界面上已有明确标注。真实语音效果需要 live 模式与模型文件（本机现已就绪）。
- ASR 声学置信度已补：`app/backend/asr_confidence.py` 用同一 ONNX 的 `log_probs` 做 CTC 对齐（默认阈值 0.40）。**置信度是模型后验、不等于正确率**：真实样本 `samples/tts_demo/food.wav` 把「豇豆」识别成「缸头」时 `confidence≈0.93` 且无低置信片段，B 因此未命中食堂场景——这是模型效果，不是编排问题；源文本可纠正。极少数长句边界 token 与 sherpa 的 argmax 有差异时仍用强制对齐给出该 token 的后验。
- B 的 LLM 增强已在本机通过**本地 Qwen2.5-3B-Instruct q4_k_m + llama.cpp Vulkan** 接入（B 的 `start_b.cmd`，`mode=llm`，与 TTS 同驻 8GB 显存实测 used≈4.96GB；详见 `docs/C_PROGRESS.md` 的「LLM 增强」）。换机器需准备 `E:\Projects` 下的 `llama-runtime`、Qwen GGUF、`.venv-b`，或在 `.env` 配云端 API；未配置时 B 自动回退规则模式（`mode=rules`）。
- LLM 也不是万能的：如实测中真实 ASR 把「豇豆」识别成「缸头」时，即便 `mode=llm` 仍只给出 general 场景与通用回应；低置信候选（如 `gang 豆`）按规则跳过 LLM 并走确认。
- 未做真正的流式逐字识别、说话人分离、多用户并发压测；按 UC 规格为非目标。
- 真实 TTS 有一定耗时：本机实测已加载模型后，3.1–3.8s 语音合成约 3.9–6.1s（RTF≈1.0–1.6），首次加载模型另需 10–15s；live 模式下若 8002 未启动，界面会在对应卡片提示失败并保留文字。
- 已补齐：UC-06 对话小结/待办/材料（本地 Qwen，`mode=llm`，带轮次依据与「待确认」）、TTS 缓存去重、会话搜索、导出 Markdown/JSON。
- 仍需注意：小结由 3B 模型生成，措辞可能重复或把疑问句当确认（界面已标「待确认」并要求回看原文）；`todos` 有时为空，属于模型输出波动。摘要只读原始对话文本，不采用可能被扩写的 LLM 释义。
- 其余可选扩展：会话重命名、批量导出全部会话、摘要结果持久化与编辑等。
