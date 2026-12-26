# 场景配置 + 统一澄清引擎（主动澄清 / 沟通状态机）2026-12-26

在不动模型的前提下，把现有“低置信确认”升级为“场景配置驱动的沟通不确定性管理”，并新增严格场景 **医院问诊（hospital）**。

## 1. 场景配置（ScenarioConfig）
`data/scenarios/cards.json` 每个场景新增配置字段（原 keywords/guide/examples/foods/materials 保持不变）：
- `clarification_policy`: `normal` / `strict`
- `important_entities`: 场景需要提取的实体（医院：symptom / duration / medicine_name / dosage / allergy / appointment_time）
- `critical_fields`: 关键字段
- `follow_ups`: 缺字段时的追问规则（`field` / `when_any` / `when_entities` / `require_present` / `question` / `warning` / `severity`）
- `safety_note`: 场景免责声明
- `output_templates`

新增 **hospital（医院问诊）**，`clarification_policy=strict`，`safety_note="仅供沟通辅助，不能替代医生诊断或用药建议。"`，规则：
- 提到药但没明确药名 → 追问药名/药盒照片 + 警告“目前还不能确定药物名称，建议先向对方确认，不要直接购买或服用。”；
- 药名明确但过敏史/剂量缺失 → 追问（依赖 medicine_name 存在才触发，避免一次问一堆）；
- 提到症状但持续时间缺失 → 追问持续时间。
`wu_knowledge.scene_for` 场景优先级：hospital > community_service > family > cafeteria_ordering，新增药品/症状关键词。
`wu_knowledge.entities` 新增医院规则抽取（症状列表/常见药名/剂量/过敏/持续时间/预约时间），不依赖 LLM 也能工作。
`wu_llm.Interpretation` 新增 `fields: dict`，prompt 注入场景配置，LLM 按 `important_entities` 抽取；服务端 `merge_scene_fields` 做原文依据校验并过滤“那个药/那种药”等泛称，防止把泛指当药名。

## 2. 统一澄清引擎（`app/backend/clarify.py`）
输入 ASR 低置信/纠错候选、场景配置、实体、历史、是否已确认，输出：
```json
{
  "state": "UNDERSTOOD | UNCERTAIN | AMBIGUOUS | INCOMPLETE | CONFIRMED",
  "strict": true,
  "issues": [
    {"type": "low_asr_confidence|ambiguous_term|missing_field", "term"/"field": "...", "severity": "...", "candidates": [], "question": "..."}
  ],
  "actions": [{"type": "confirm_text|choose_candidate|follow_up", ...}],
  "warnings": ["..."],
  "requires_confirmation": true,
  "safety_note": "...",
  "confirmed": false
}
```
状态优先级：`UNCERTAIN`（未解决低置信）> `AMBIGUOUS`（未自动应用的候选）> `INCOMPLETE`（场景关键字段缺失）> `CONFIRMED`（用户已确认且无问题）/ `UNDERSTOOD`。
- B `/api/understand` 的 `understanding` 增加 `clarification` 字段，`needs_confirmation` 同时考虑 `clarification.requires_confirmation`（strict 场景缺失关键信息也会置 true，注意先确认再行动）；保留原 `clarifications`/`needs_confirmation` 兼容。
- B `/api/translate` 也返回 `clarification`（不改变原 `needs_confirmation` 逻辑），app 的 `generation` 透传 `clarification`，前端在“我说普通话”结果卡里显示严格场景警告。
- 确认接口 `POST /api/turns/{id}/confirm` 现在向 B 传 `confirmed=true`；若确认/补充后无问题状态变为 `CONFIRMED`（如补充“阿司匹林”后），若仍缺字段（如仍只说“那个药”）继续保持 `INCOMPLETE` 并保留追问/警告。
- 所有医学场景提示都明确“仅供沟通辅助，不替代医生诊断/用药建议”，不生成诊断/用药建议。

## 3. 前端沟通卡
- 场景预设新增「医院问诊（严格确认）」。
- 理解卡片头部增加沟通状态徽章（信息明确/识别不确定/存在歧义/信息不完整/已确认）。
- 原澄清卡升级为「沟通确认卡」：按 `clarification.issues` 渲染低置信/歧义候选按钮、缺失字段追问（带「用这句话问对方 →」按钮，点击切到“我说普通话”生成沪语追问并可 TTS）、warnings 警示条、safety_note、确认/改一下按钮；strict 场景卡片使用红色警示样式。
- 实体 chips 支持 症状/药名/剂量/过敏/持续时间/预约时间 等场景字段。
- 原有低置信澄清卡（无 `clarification` 字段时）保留兼容。

## 4. 实测（live + DeepSeek）
- 「帮我买点那个药，老早吃过的。」→ 场景 hospital、状态 `INCOMPLETE`、缺失 `medicine_name`、追问“您说的是之前常吃的那种药吗？药名是什么？有药盒或照片吗？”、警告“不能确定药物名称，不要直接购买或服用”；确认改为「帮我买点阿司匹林，老早吃过的。」后 `entities.medicine_name=['阿司匹林']`、状态 `CONFIRMED`、`confirmed=true`。
- 「我夜里厢胸口闷，气透勿过来。」→ 症状 `['胸口闷','气透勿过来']`、状态 `INCOMPLETE`（缺 duration）、追问持续时间。
- 「我吃阿司匹林，一天三次，以前没过敏」+ confirmed → `medicine_name=['阿司匹林']`、`dosage=['一天三次']`、`allergy=['以前没过敏']`、状态 `CONFIRMED`。
- 我说普通话「帮我买点那个药，老早吃过的。」→ generation.clarification=INCOMPLETE + 药名警告（仍保留翻译文本供参考，前端警告）。
- 普通食堂句「今朝有生煎馒头」→ `UNDERSTOOD`，原有纠错/回复逻辑无回归。

测试：新增 `test_hospital_strict_scenario` / `test_hospital_symptom_and_confirmed_states` / `test_translate_strict_scenario_warning`（B）与 `test_hospital_scenario_clarification_and_confirm` / `test_hospital_symptom_followup_and_translation_warning`（app）；全套 **39 passed**。

## 补充（2026-12-26 第二批：其余场景迁移 + 输出模板卡）

- **配置迁移**：`cafeteria_ordering` / `community_service` / `family` 全部补齐 ScenarioConfig：
  - 食堂 normal：`important_entities=[food,materials,quantity,price]`；点餐缺菜品（“来一份”等触发词）→ 低严重度追问“您想要哪个菜呀？”（`requires_confirmation=false`，不强打断）；
  - 社区 normal：缺材料（办证/业务类触发）→ 低严重度追问“办这个需要带哪些材料呀？”；已在问材料（“要带哪些材料”）时不重复追问（`skip_if_any`）；
  - 家庭 normal：不配置追问，保持不打扰。
- **输出模板卡（`output_templates` → `understanding.output_cards`）**：
  - hospital → `medical_summary`「给医生看的信息卡（待确认）」：按 症状/持续时间/药名/剂量/过敏史/预约时间 列出，原话没有的标「待补充/缺少」，附免责声明；
  - community_service → `material_checklist`「办事材料清单（待确认）」；
  - cafeteria_ordering → `order_summary`「点餐信息（待确认）」；
  - 前端在理解卡内渲染信息卡，含「复制信息卡」按钮（可复制给医生/窗口/家人看）。
- **个人纠错词安全过滤**：`derive_term_pairs` 不再把“那个药/那种/这里…”这类泛指代词学成个人纠错词（避免在医疗等严格场景把“那个药”自动替换成某个具体药名）；已清理测试产生的 `那个药→阿司匹林`。
- 实测：`阿姨，来一份。` → `INCOMPLETE(low)` + 追问菜品 + 点餐信息卡；`办居住证` → `INCOMPLETE(low)` + 追问材料（`办居住证要带哪些材料？` 不追问）；医院缺药名 → 严格 `INCOMPLETE` + 医疗信息卡（药名待补充）。
- 测试：新增 `test_config_driven_followups_and_output_cards`；全套 **40 passed**。
