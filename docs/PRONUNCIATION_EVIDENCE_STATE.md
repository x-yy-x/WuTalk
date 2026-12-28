# 读音检索 + 证据校验 + 会话沟通状态（2026-12-27）

针对“ASR 同音/异体字写法（孛相/白相、客乐/克勒、缸头/豇豆、母头/馒头）导致 LLM 按字面误释且自信”的问题，按“资源层 → ASR 后处理 → LLM 证据校验 → 会话状态/UI”四层改造；**不维护变体映射表、不重训模型**。

## 1. 资源层（读音 + 规范词表）
- `data/lexicon/shanghai.csv`：规范沪语词条（现 176 条，全部带 `reading` + `reading_source` + `reading_confidence`），补充 `克勒/馒头/嘎讪胡/扎台型` 等 canonical 词条与吴语读音（Verbavia 匹配 + 人工 canonical reading + 字读音推导）；不为错误写法建映射。
- 下载 Verbavia `shanghainese-word-frequency`（CC0）到 `data/lexicon/verbavia/`，复制读音数据到 `data/lexicon/wordfreq_readings.tsv`。
- `data/lexicon/char_readings.csv`：由词读音按字对齐 + 缺失字补充，现 1,762 个字级读音（1,734 字，多音字保留多读音+计数）。
- `data/lexicon/corpus_ngram.json`：由论文 4,851 条 Bench 转写统计的字/词 bigram（142,012 字、3,042 unigram、16,492 bigram），用于判断“字面组合是否合理”。

## 2. ASR 后处理：全句读音候选（`app/backend/phonetic.py` + `correction.py`）
- `phonetic_candidates(text)`：对全句做 2–4 字滑窗，与规范词条读音做音节相似度（`reading_similarity`）+ 词典/语料先验（`corpus_plausibility`）打分，返回 top-k 候选（不依赖任何变体表）。
- `correction.py` 将 phonetic 候选合并进纠错候选（规则/个人热词优先；高分自动纠正、中分作为候选进入澄清卡，低分忽略）；保留原 `asr.dialect_text` 与纠错 diff。
- 实测：`伊穿了老客乐个` → `老客乐→老克勒`（phonetic, applied），`伊穿了客乐个` → `克勒`；`阿拉去孛相` → `白相`；`缸头→豇豆`、`母头→馒头` 走同一机制；普通普通话句子不再产生高置信误纠。

## 3. LLM 证据校验（`app/backend/evidence_gate.py` + `wu_llm.py`）
- `wu_llm` 新增 `DialectTerm` 输出 schema：`dialect_terms: [{surface, canonical, meaning, reading, evidence, confidence}]`；prompt 注入“沪语读音候选/沪普词典/例句/场景配置/会话状态”，明确禁止按普通话字面硬释（如“客乐→客人高兴”），无证据/冲突必须标 low/不确定。
- `understanding.dialect_terms` 返回校验后的词义：规则词条与读音候选优先；LLM 自创、无词典/读音证据的解释标 `source=llm_guess, confidence=low`（UI 显示“推测，请确认”）。
- 冲突拦截：若有读音候选（如 客乐≈老克勒）而 LLM 给字面义，强制改用词典义并生成 `ambiguous_term` 澄清问题；`clarify.py` 支持 `extra_issues` 将其纳入状态机优先级。
- 纯普通话句子不再被近音词污染（低相似度候选不进入 prompt）；医学/数字/否定保护沿用原有校验。

## 4. 会话级沟通状态 + 严格场景门控（`session_state.py` + `db.py` + `main.py` + `clarify.py`）
- `sessions.state_json`（自动迁移）保存会话状态：`scene/scene_name/status(confirmed facts, pending 问题)/updated_at`；每次 turn/confirm 更新并随接口返回。
  - `confirmed_facts` 记录字段值、来源 `turn_id`、evidence；
  - `pending` 记录缺失字段追问（question/severity/source_turn_id/asked_turn_id）及未解决原话确认；
  - 当“我”发出追问（含追问文本）→ 自动回填 pending 的 `asked_turn_id`；后续对方回答抽到字段 → 自动从 pending 移除并加入 facts。
- 新接口 `GET /api/history/{session_id}/state`；`GET /api/history?session_id=` 的 session 附带 `communication_state`；`/api/dialogue/turn`、`/api/turns/{id}/confirm` 响应返回 `communication_state`。
- `confirm` 支持可选 `field_answers`（如 `{"medicine_name":"阿司匹林"}`）直接回填字段并更新状态。
- strict 场景门控：`generation.reference_only=true`（strict + requires_confirmation 且不是追问/提问句），前端显示“参考译文（待确认）”、禁用 TTS 并提示先确认/补充；追问句本身（如“您说的是哪种药？”）不 gate，可正常合成沪语去问对方。
- 泛称过滤：`derive_term_pairs` 不把“那个药/那种/这里…”学成个人纠错词；`medicine_name` 提取过滤“医生开个药片/白色小丸子/照片”等非药名短语。

## 5. 前端（沟通状态卡 + 证据化词义 + 门控）
- 对话页顶部常驻「本次沟通状态卡」：场景、状态徽章（进行中/待确认/可执行）、已确认事实（带轮次引用）、待确认问题列表；待确认问题可点「用这句话问对方 →」自动切到“我说普通话”并填入追问。
- 显示 `understanding.dialect_terms`（沪语词理解：`客乐 → 克勒：时髦、讲究、有派头` 等），`llm_guess/低置信` 用琥珀色标“推测，请确认”。
- `reference_only` 译文显示「参考译文（待确认）」并禁用 TTS；确认/补齐后解除。

## 6. 实测（live + DeepSeek，2026-12-27）
- `伊穿了老客乐个` → 自动纠正 `老客乐→老克勒`（phonetic_lexicon），词义卡 `老客乐→老克勒：时髦、讲究、有派头`，不出现字面误释；沟通状态正常；
- `伊穿了客乐个` → `客乐→克勒` 自动规范化 + 词义解释；`阿拉今朝夜里向去孛相好伐？` → `孛相→白相`，普通话释义「我们今天晚上去玩好吗？」；
- 普通句「今天天气很好，我们去公园散步。」→ 无误纠、无多余方言词推测；
- 医院「帮我买点那个药，老早吃过的。」→ 状态 `INCOMPLETE`、pending 药名；我发追问 → pending.asked_turn_id 关联且追问句可合成沪语；确认 `field_answers medicine_name=阿司匹林` → pending 清除、状态 `ready`、事实带 `user_confirmed`；
- 测试：`test_phonetic.py` 9 项 + 现有全套通过（当时 `tests/` 54 passed；与已加载 TTS/ASR 同时跑时 ASR 模型内存敏感，单独跑 confidence 用例通过）。


## 7. 读音覆盖审计 + 多读音匹配 + 声学 CTC 候选择优（2026-12-27 续）

### 7.1 词典读音补全与来源标记
- `shanghai.csv` 新增 `reading_source` / `reading_confidence` 两列；此前 73 条缺读音的词条全部补齐，**0 条缺失**：
  - 文化/小吃词人工核对读音：`嘎讪胡 ka sae wu`（`wuu_dict_normalized`）、`扎台型 tsaq de yin`、`坍台 thae de`、`拎勿清 lin veh tshin`、`轧闹猛 gaq nau man`、`油爆虾 yeu bo ho`、`酒酿圆子 tsieu gnian yoe tsy`、`腌笃鲜 ie toh sie`、`粢饭糕 tshy vae kau`、`亭子间 din tsy kae`、`四大金刚 sy da cin kaon`；
  - `gang豆` 作为 `variant_alias` 低置信别名（`kaon deu`）；
  - 其余 61 条由扩展后的字级读音推导（`derived_char`, medium）；
  - 已有读音中来自 Verbavia 的 99 条标记 `verbavia/high`，其余标记 `curated_legacy/medium`。
- `char_readings.csv` 保持严格三列 `char,reading,count`，新增 `迭/昼/粢/扎/型/拎/嘎/讪/爆/酿/亚` 等缺失字读音（1,751→1,762 条，1,723→1,734 字）。
- `docs/LEXICON.md` 重新生成，展示全部 176 条及读音来源/置信度。

### 7.2 多读音匹配（`phonetic.py`）
- `word_reading_options(term)` 返回规范读音 + 有界多音字组合（每字前 3 个读音、总组合上限 12，规范读音优先）；`word_reading(term)` 保持原单值语义兼容旧测试。
- `phonetic_candidates` 对滑窗取全部多读音组合、目标词取规范读音（或字音组合），取最大相似度；候选新增 `from_reading / to_reading / reading_source / reading_confidence`。
- 新增 `reading_metadata(term)`，`understanding_service` 的读音候选 hints 和 `evidence_gate` 的 `dialect_terms` 都带 `reading_source/reading_confidence`，LLM prompt 可见来源。
- 结果：`word_reading("嘎讪胡")==["ka","sae","wu"]`，`嘉山河/解山河/茄山河 → 嘎讪胡`、`亚索 → 爷叔` 均通过读音召回；`孛相→白相`、`客乐→克勒`、`缸头→豇豆` 回归通过。

### 7.3 可选声学 CTC 候选重打分（`asr_confidence.py` + `asr_engine.py` + `correction.py`）
- `CtcConfidenceScorer` 复用同一次 ONNX logits，对 `phonetic_candidates` 的高相似度候选（最多 3 个）做 CTC 路径 log-prob 对比：`acoustic_delta = (alt_lp - orig_lp)/帧数`，标记 `support / neutral / against`；ASR 结果新增 `acoustic_candidates`，经 app→B 的 `acoustic_candidates` 字段传入 `analyze_corrections`。
- 使用策略（经真实 TTS 回环校准）：
  - **support**（delta > 0.02）：中等置信候选（相似度 ≥ 0.85）可进入候选并加 0.06 分，够 0.80 则高置信自动应用；
  - **against**：仅作为诊断元数据保留，**不否决**读音/词典支持的高置信纠错。原因：同一 CTC 模型天然偏向自己的转写用字——实测 TTS「阿拉坐下来嘎讪胡。」被识别为「解山河」，模型对「嘎讪胡」的 CTC delta 为 -0.36（`against`），但词典读音证据仍应纠正为「嘎讪胡」。
- 实测（live + DeepSeek，2026-12-27）：TTS 合成「阿拉坐下来嘎讪胡。」→ ASR `解山河`（conf 0.8646）→ `phonetic:解山河≈嘎讪胡` 自动纠正为 `阿拉坐下来嘎讪胡`，`dialect_terms` 给出 `嘎讪胡：闲聊、聊天，读音 ka sae wu，source=phonetic`，建议回复「好呀，坐下来慢慢聊。」。

### 7.4 测试
- 新增用例见 `tests/test_phonetic.py`（读音来源/覆盖、多读音、`嘉山河/茄山河/亚索` 召回、声学提示支持/不否决）、`tests/test_asr_confidence.py`（合成 logits 验证 CTC 候选重打分）、`tests/test_b.py`（`acoustic_candidates` 接口流）。
- 全套 `py -m pytest tests -q`：**60 passed**。


## 8. 放宽 LLM 推测空间（2026-12-28）

- 新增环境变量 `WUTALK_LLM_SPECULATION_THRESHOLD`（默认 `0.30`）：将 LLM 自评置信度映射为 `high=0.85 / medium=0.60 / low=0.35`。
  - 无词典/读音证据的 `dialect_terms` 仍标记 `source=llm_guess`（前端显示“推测，请确认”），但达到阈值的推测保留 LLM 自评置信度（默认 low 也放行），不再一律强制降为 `low`；低于阈值才压回 `low` 并带 `llm:below_speculation_threshold`。
- Prompt 允许 LLM 在有依据时给推测：释义需注明“推测”、`evidence` 加 `llm:inference`、confidence 用 medium/low；若读音/词典证据与字面义冲突仍以证据为准。
- LLM 可提出候选召回之外的纠错，但只作为 **未应用的待确认候选**（`reason=llm_speculation`、`evidence` 含 `llm:inference`）进入 corrections，由前端展示“可能的纠正”并走澄清/确认，不会静默改写转写；数字/价格/数量/否定仍受保护。
- 测试：`tests/test_b.py` 新增推测阈值与推测纠错用例；全套 `py -m pytest tests -q` **63 passed**。
