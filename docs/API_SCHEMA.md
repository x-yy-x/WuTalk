# 接口 Schema 与后端 API 约定（v0.1，冻结后只增不改）

技术默认：FastAPI + SQLite + 简单 Web 前端；ASR 用本地 sherpa-onnx int8 模型（CPU，常驻进程）；LLM 用 API（DeepSeek/Qwen 等）+ 本地小模型备用；TTS 用 CosyVoice2-Wu-SFT（独立进程/环境，HTTP 封装）。

## 统一数据结构

```json
{
  "request_id": "uuid",
  "input_type": "audio | text",
  "text": null,
  "audio_ref": null,
  "context": {"history": []},

  "asr": {
    "dialect_text": "今朝天气老好额",
    "normalized_text": "今天天气老好额",
    "mandarin": "今天天气很好",
    "language": "shanghainese | mandarin | code_mixed",
    "confidence": 0.92,
    "low_conf_spans": [{"term": "gang豆", "confidence": 0.55}],
    "acoustic_candidates": [
      {"from": "解山河", "to": "嘎讪胡", "start": 5, "end": 8,
       "similarity": 1.0, "acoustic_delta": -0.36, "acoustic_support": "against"}
    ],
    "timing_ms": 130
  },

  "understanding": {
    "scene": "cafeteria_ordering | community_service | family | general",
    "intent": "询问菜品 | 陈述 | 请求 | 其他",
    "entities": {"food": ["豇豆"], "materials": [], "quantity": null},
    "explanations": [
      {"term": "gang豆", "meaning": "可能指豇豆", "evidence": ["lexicon:豇豆", "scene:cafeteria"], "confidence": "medium"}
    ],
    "suggested_response": "这个菜多少钱一份？",
    "summary": null,
    "timing_ms": 1500
  },

  "generation": {
    "wu_text": "阿姨，今朝还有豇豆炒肉伐？",
    "style": "polite | casual",
    "note": "礼貌询问",
    "tts_audio_url": "/api/tts/files/xxx.wav"
  },

  "error": null
}
```

规则：

- A 产出 `asr`（+ 调 TTS 前的文本）；B 产出 `understanding` 与 `generation.wu_text`；C 负责拆分、持久化、展示与超时降级。
- 任何模块失败：对应块为 `null`，`error: {code, message}`，不阻塞其它块展示。
- 低置信度必须显式给出，不得让前端或 LLM 静默猜测；解释类输出必须带 `evidence` 和 `confidence`。
- `asr.acoustic_candidates`（可选）为 CTC 候选重打分结果，随 `POST /api/understand` 以同名可选字段传给 B；`acoustic_support="against"` 只作诊断，不否决读音/词典证据（见 `docs/PRONUNCIATION_EVIDENCE_STATE.md`）。
- 文本字段统一 UTF-8；音频统一转 16k 单声道 wav（pydub/ffmpeg）。

## REST 端点（初版）

| 方法 | 路径                                        | 请求                                            | 响应                                            | 负责                                                    |
| ---- | ------------------------------------------- | ----------------------------------------------- | ----------------------------------------------- | ------------------------------------------------------- |
| POST | `/api/asr`                                | multipart `file`（音频）或 `{audio_base64}` | `{asr: {...}}`                                | A                                                       |
| POST | `/api/translate`                          | `{text, direction: "wu2cmn"                     | "cmn2wu", style?}`                              | `{asr.mandarin}` 或 `{generation: {wu_text, note}}` |
| POST | `/api/understand`                         | `{text, context}`                             | `{understanding: {...}}`                      | B                                                       |
| POST | `/api/tts`                                | `{wu_text, style?, prompt_id?}`               | `{tts_audio_url, timing_ms}`                  | A                                                       |
| GET  | `/api/tts/files/{name}`                   | —                                              | wav 文件                                        | A/C                                                     |
| POST | `/api/dialogue/turn`                      | `{audio?/text?, speaker, context, engine?: "local"｜"bailian_ast"}` | 一次性返回 `asr + understanding + generation`；`engine=bailian_ast` 时仅对方音频走百炼 AST（`asr.source=bailian_ast`，纯直译对照：不调用本地 B/LLM，`understanding=null`，只返回转写与译文），其余走本地 ASR+LLM | C 编排                                                  |
| GET  | `/api/lexicon` / `/api/lexicon/{term}`    | `q?`, `limit?`（≤500）                        | 读音词典列表 / 单条词条                          | B/C                                                     |
| POST | `/api/lexicon`                            | `{term, meaning, reading, reading_source?, reading_confidence?, scene?, example?, confusable?}` | 新增读音词条并落盘 `shanghai.csv`，刷新 B/读音缓存 | C/B                                                     |
| PUT  | `/api/lexicon/{term}`                     | 同上（编辑时 term 不可改名）                   | 更新读音词条、刷新缓存                            | C/B                                                     |
| DELETE | `/api/lexicon/{term}`                   | —                                              | 删除读音词条、刷新缓存                            | C/B                                                     |
| POST | `/api/lexicon/reload`（B 8003）           | —                                              | `{ok, terms}`：重载词典与读音缓存                 | B                                                       |
| GET  | `/api/history?session_id=`                | —                                              | 历史轮次                                        | C                                                       |
| POST | `/api/favorites` / GET `/api/favorites` | —                                              | 收藏增删查                                      | C                                                       |
| POST | `/api/feedback`                           | `{utt_id, before, after}`                     | `{ok: true}`（记录纠错，可选回写词表）        | C/A                                                     |

## 联调约定

1. 第 1 周：C 先写 mock server（返回固定示例 JSON），A/B 用 mock 反接；schema 字段名不再改。
2. 第 2 周：A 的 `/api/asr`、B 的 `/api/understand`、A 的 `/api/tts` 分别替换 mock；C 做 `POST /api/dialogue/turn` 编排与超时降级（如 understand 超时 10s 只返回 asr）。
3. 所有模块本地 HTTP 端口：后端 8000，ASR 8001（库内调用可省），TTS 8002（独立 `app/tts_service/venv313` Python 3.13 环境，独立进程）。

## 目录建议

```
ASR/final/
  app/
    backend/ (FastAPI: main.py, asr_client.py, llm_client.py, tts_client.py, db.py, mock/)
    frontend/ (静态页面或模板)
    tts_service/ (独立环境：clone 的 CosyVoice2 推理封装)
  data/
    lexicon/ (词条 CSV/JSON)
    scenarios/ (场景卡片 JSON)
  docs/ (本文件、UC_SPEC.md、TASKS.md)
  work/ (已有数据与实验：asr.parquet、full_results.csv、model/、samples…)
```
