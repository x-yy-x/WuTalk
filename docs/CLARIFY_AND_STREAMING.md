# 低置信澄清闭环 + 准实时流式识别（2026-12-25）

## 一、低置信澄清 + 纠错闭环

### 变化
- **B 层**：`understanding.clarifications` 返回未解决的低置信项：`[{term, confidence, candidates}]`（候选来自纠错规则 target + 常见写法备选，如 两份 → 二份/两碗/2份）。
- **应用层**：
  - `POST /api/turns/{turn_id}/confirm`：按用户确认/修改后的文本重算该轮（调用 B `/api/understand`，不再携带低置信 span，返回更新后的 turn、asr、understanding、mode）；若文本有改动会写入 feedback 并自动生成个人纠错词。
  - `GET/POST/DELETE /api/personal-terms`：个人纠错词 CRUD（新表 `personal_terms`，feedback 自动派生 + 手动添加；唯一键 source_text+target_text，记录来源与命中次数）。
  - 所有 `personal_corrections()` 现在读 `personal_terms`，并作为 `hotwords` 传给 B 做自动纠错；`personal_feedback` 在安全校验中视为用户可信纠正（允许如 两份→两碗 的量词变化）。
- **前端**：
  - 低置信时显示澄清卡：`我听到的是“两份”（声学置信度 35%） [✓ 对，就这样] [改成「两碗」] [改成「二份」]`；确认/选候选后原地调用 confirm 接口重算转写、普通话释义、场景/实体/词条/建议回应；仍有 `needs_confirmation` 时 TTS 不可用，确认后解除。
  - 「纠正转写」表单提交改为调用 confirm 接口（不再只保存不重算）。
  - 词典页新增「个人纠错词」卡片：列表（来源/次数）、手动添加（from→to）、删除。

### 实测
- `两份红烧肉` → 确认改为 `两碗红烧肉` → 数量更新为 `两碗`、`needs_confirmation=false`；个人词库出现 `两份→两碗`（source=feedback）。
- 再说 `两份红烧肉` → 自动纠正为 `两碗红烧肉`（`reason=personal_feedback, applied=True`）。
- 个人词接口：手动添加 `缸头→豇豆` 成功，可删除。

## 二、准实时流式识别（边说边出字）

### 后端 ASR 服务（8001）新增 `WS /ws/asr`
- 客户端发送二进制帧：16k 单声道 int16 PCM（每 ~0.25s 一帧）；可选文本 `{"type":"ping"}`；结束时发送 `{"type":"end"}`。
- 服务端对累积音频按 `PARTIAL_INTERVAL_S`（默认 0.5s）节流做增量整段重解码（离线 CTC int8 模型 RTF≈0.016，5s 音频约 0.1s），返回：
  - `{"type":"partial","text","stable","partial","elapsed_ms","decode_ms"}`；`stable` 为跨两次解码冻结的稳定前缀，只增不减（文本后段被改口时 `partial` 回退为完整当前文本）。
  - `{"type":"final","asr":{dialect_text, confidence, low_conf_spans, timing_ms, ...},"elapsed_ms","server_ms"}`（复用完整 ASR 结果与声学置信度）。
- 最长窗口 30s（模型训练上限）；断线自动清理。

### 前端
- 录音时（仅「对方说沪语」）额外用 Web Audio API 采集 PCM：`AudioContext` → `ScriptProcessorNode` → 降采样 16k → Int16 分块经 WebSocket 发送；原有 MediaRecorder 仍保留用于最终上传 `/api/dialogue/turn`（定稿仍走原链路，流式只负责实时字幕预览，失败静默降级）。
- 对话区显示实时字幕条：`● 正在听… [稳定前缀加粗][尾部半透明] 已听 x.xs · 解码 yms`。
- 自动断句：输入区新增「停顿自动结束」勾选框（默认开启）；开始检测到说话后，静音 ≥0.8s 自动结束本段并提交（状态提示“检测到停顿，正在整理这一句…”）。

### 实测
- 用 5.9s 16k 样例按 0.5s 分块走真实 `ws://127.0.0.1:8001/ws/asr`：收到 12 条 partial（字幕逐步增长：`侬`→`侬覅讲`→…→`侬覅讲搿种店价啥三十六块侬吃吃鱼我吃吃了侬只要讲`），`stable` 单调不回退，final 返回完整转写 + `confidence≈0.93`。
- 测试：新增 `tests/test_streaming.py`；`tests/test_app.py::test_confirm_turn_and_personal_terms`；全套 **34 passed**。
