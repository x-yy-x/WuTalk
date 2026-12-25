# 语境纠错 + 自然回复语气（2026-12-25）

针对实测问题：
1. ASR 错字（如「缸头炒肉」应为「豇豆炒肉」）不会结合食堂/对话语境纠正；
2. 低声学置信（如 `gang 豆`）原本一律走确认，不能直接转为候选词；
3. LLM 层之前遇到 `low_conf_spans` 会跳过 LLM；prompt 要求“只处理当前句”，不允许修改原句；
4. 规则模式的建议回应是模板句（“我帮您确认一下还有没有。”），生硬。

## 改动总览

### A 层：候选召回与重打分（不重训 ASR）
- 新增 `app/backend/correction.py` 与规则表 `data/lexicon/corrections.csv`。
- 输入：ASR 原文、`low_conf_spans`、最近 4 轮历史、场景、用户反馈生成的热词。
- 候选来源：
  - 别名/同音/场景纠错表（如 `缸头|缸豆|岗豆|gang豆|gang 豆 -> 豇豆`，需食堂/菜品上下文）；
  - 场景词表（`data/scenarios/cards.json` 的 foods / materials）加分；
  - 历史上下文加分（前几轮提过目标词）；
  - `low_conf_spans` 重叠加分；
  - 个人热词（从 `/api/feedback` 纠错记录提取，如把某句的局部替换记为 `from->to`）。
- 打分后：高置信候选（≥0.80，alias/hotword）**自动替换**并返回 `corrections`（含 `from/to/start/end/reason/evidence/confidence/score/applied`）；低分候选只提示不自动改。
- 替换后清理中文字符间残留空格。

### B 层：LLM 语境纠错（DeepSeek）
- `wu_llm.py`：
  - 自动读取环境变量 `DEEPSEEK_API_KEY`（未设置 `WUTALK_LLM_BASE_URL` 时自动使用 `https://api.deepseek.com` + `deepseek-chat` + `json_object` 模式）；仍兼容本地 Qwen/任意 OpenAI 兼容接口。
  - `Interpretation` 新增 `corrected_text`、`corrections`、`reply_alt`；`Translation` 新增 `corrected_text`、`corrections`。
  - Prompt 改为：可以利用历史和候选纠错消解指代/确定候选；只允许把候选中的 `from` 替换成 `to`，不得自创纠正；回复要像真人日常短句（12–28 字），避免客服模板开头，并提供一句 `reply_alt`。
- `understanding_service.py`：
  - **不再因 `doubts` 跳过 LLM**；先做规则候选纠错，再把候选交 LLM 结合语境选择，且只接受候选表内的纠正（`merge_llm_corrections` 校验），数字/价格/数量/否定发生变化时自动回退。
  - 理解/翻译/实体/词条解释都基于纠错后的 `corrected_text`；若仍有未解决的 `low_conf_spans`，保留确认流程并给出确认问句。
  - 返回的 `asr` 块增加 `corrected_text` / `corrections` / `original_text`；`understanding` 增加 `corrected_text` / `corrections` / `suggested_response_alt`。
  - `/health` 返回 `llm_configured / llm_provider / llm_model`。
- 规则模式（无 LLM）把 `intent_reply` 模板改写得更自然、更贴近用户口吻（如“今天有什么菜呀？”“这个多少钱一份呀？”）。

### App / DB / 前端
- `providers.py`：`understand` / `translate` 透传 `hotwords`，回传纠错字段。
- `main.py`：从 `db.personal_corrections()` 取用户反馈热词传入 B；把 B 的 `corrected_text` 作为本轮正式文本（原句保留在 `asr.dialect_text`），并合并 `corrections` 到 `asr`。
- `db.py`：`personal_corrections()` 用 `difflib` 从 `feedback(before, after)` 提取 2–8 字的局部替换映射（单字替换向左扩成词），写入后续请求的 `hotwords`，形成「纠正一次，下次自动」闭环。
- 前端 `app.js` / `styles.css`：
  - 对话气泡下方显示「🔧 已按语境纠错：缸头 → 豇豆（依据）」及“识别原文”，保留「纠正转写」入口；
  - 未自动应用的候选显示为可点击 chips（点击后把纠正填入纠正表单确认）；
  - 建议回应下方显示 `reply_alt`（也可以说…）。

## 启用 DeepSeek

```powershell
# 系统/当前会话已有 DEEPSEEK_API_KEY 即可，无需 .env
$env:DEEPSEEK_API_KEY = "sk-..."
python -m uvicorn app.backend.understanding_service:app --host 127.0.0.1 --port 8003
```
`GET http://127.0.0.1:8003/health` 应显示 `llm_configured: true, llm_provider: "deepseek", llm_model: "deepseek-chat"`。

## 实测（live 模式，DeepSeek）

| 输入 | 结果 |
|---|---|
| 文本「阿姨，今朝还有缸头炒肉伐？」 | 纠错 `缸头炒肉 → 豇豆炒肉`（auto，依据 `correction:豇豆炒肉`）；场景食堂、food=豇豆炒肉；释义「阿姨，今天还有豇豆炒肉吗？」；回复「阿姨，今天还有豇豆炒肉吗？」/ alt「阿姨，今天豇豆炒肉还有吗？」；~0.97s |
| 文本「请问有 gang 豆炒肉伐？」 | 纠错 `gang 豆炒肉 → 豇豆炒肉`（auto，high）；`needs_confirmation=false`；~0.88s |
| 上传合成沪语 `samples/tts_demo/food.wav` | ASR 原「阿姨今朝还有缸头炒肉伐」conf 0.9317 → 纠错「阿姨今朝还有豇豆炒肉伐」→ 食堂/菜品/自然回复；1.77s |
| 文本「办居住证要带啥材料？」 | 社区办事/咨询材料；回复「请问需要带哪些材料呀？」；1.16s |
| 低置信且无候选：「两份红烧肉」+ span「两份」 | 不自动改；`needs_confirmation=true`；回复「“两份”这个词我有点拿不准，麻烦您再确认一下好吗？」 |
| 反馈闭环：纠正「今朝有红烧入伐？」→「今朝有红烧肉伐？」后再说原句 | 下一轮自动纠错 `烧入 → 烧肉`（reason=personal_feedback），food=红烧肉 |

测试：`pytest` 应用/B/live 共 23 项通过；新增 `correction.py` 相关用例（同音纠正、个人热词、未解决低置信确认、live 透传纠错字段）。
