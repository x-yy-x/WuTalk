# 应用目录（开发中）

按 [docs/API_SCHEMA.md](../docs/API_SCHEMA.md) 约定组织：

- `backend/` — FastAPI + SQLite（成员 C）：`/api/asr`、`/api/understand`、`/api/translate`、`/api/tts`、`/api/dialogue/turn`、`/api/history`、`/api/favorites`、`/api/feedback`
- `frontend/` — Web 界面（成员 C）：录音/上传、转写与低置信高亮、词条卡、场景卡片、建议回复、TTS 播放、历史收藏
- `tts_service/` — CosyVoice2-Wu-SFT 独立推理服务（成员 A，Python 3.10 独立环境）

建议第 1 周先用 `backend/mock/` 固定 JSON 跑通全流程，再逐个替换真实模块。
