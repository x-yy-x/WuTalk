# 读音检索 + 证据校验 + 会话沟通状态（2026-12-27）

针对“ASR 同音/异体字写法（孛相/白相、客乐/克勒、缸头/豇豆、母头/馒头）导致 LLM 按字面误释且自信”的问题，按“资源层 → ASR 后处理 → LLM 证据校验 → 会话状态/UI”四层改造；**不维护变体映射表、不重训模型**。

## 1. 资源层（读音 + 规范词表）
- `data/lexicon/shanghai.csv`：规范沪语词条（现 176 条），补充 `克勒/馒头` 等 canonical 词条与吴语读音（Verbavia 匹配 + 少量人工 canonical reading）；不为错误写法建映射。
- 下载 Verbavia `shanghainese-word-frequency`（CC0）到 `data/lexicon/verbavia/`，复制读音数据到 `data/lexicon/wordfreq_readings.tsv`。
- `data/lexicon/char_readings.csv`：由词读音按字对齐得到 1,751 个字级读音（1,723 字，多音字保留多读音+计数）。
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
- 测试：`test_phonetic.py` 9 项 + 现有全套通过（单跑 `tests/` 54 passed；与已加载 TTS/ASR 同时跑时 ASR 模型内存敏感，单独跑 confidence 用例通过）。
