# 成员 B ｜ 沪语知识库与智能理解

## 在本机运行

1. 在 WuTalk 目录双击 `start_b.cmd`，等待提示服务已启动。启动脚本使用项目上一级的 `.venv-b`、`llama-runtime` 和 Qwen 模型，运行期间保留窗口。按 Ctrl+C 同时停止 API 和模型。
2. 打开 [接口页面](http://127.0.0.1:8003/docs)，展开对应 POST 接口，点击 **Try it out**，用下面的 JSON 替换请求体，点击 **Execute**。也可直接用下方的 PowerShell 示例。本机推理不需要付费密钥。
3. 检查 [服务状态](http://127.0.0.1:8003/health)。`llm_configured` 仅表示已设置地址。实际响应中的 `mode` 标明模型是否参与。

## 演示顺序

**先演示不确定的菜名。** 调用 `POST /api/understand`。

```json
{"text":"请问有 gang 豆炒肉伐？"}
```

观察 `understanding.explanations` 中的候选词、证据和低置信度。原文保留，回应会请对方确认是不是豇豆。该样例主动跳过模型。

**再追问价格。** 继续使用理解接口，传入上一轮对话。

```json
{"text":"搿个几钿？","context":{"history":[{"text":"窗口还有糖醋排骨。"}]}}
```

预期场景为食堂，意图为询问价格，菜品为糖醋排骨，价格为空。上下文只有一种菜时可补全指代，多种菜时保留歧义。

**最后生成礼貌的沪语问句。** 调用 `POST /api/translate`，将 `polite` 改成 `casual` 可对比风格。

```json
{"text":"这个小笼多少钱一份？","direction":"cmn2wu","style":"polite"}
```

本次实测为“请问，搿个小笼几钿一份？”。反向翻译可使用下面的请求。

```json
{"text":"我勿晓得伊啥辰光来。","direction":"wu2cmn"}
```

如果浏览器无法加载 Swagger 资源，可以在 Windows PowerShell 直接调用。

```powershell
$body = '{"text":"来两碗牛肉面，覅放香菜。"}'
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8003/api/understand' -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body)) | ConvertTo-Json -Depth 8
```

## 给 C 的接入说明

B 的独立服务默认地址为 `http://127.0.0.1:8003`。A 在 8001 的规则翻译接口保持原样。建议由 C 的后端发起请求，超时设为 10 秒。

| 调用 | 请求 | 返回 |
| --- | --- | --- |
| POST /api/understand | text、可选 context.history、low_conf_spans | understanding、asr.mandarin |
| POST /api/translate | text、direction、可选 style、context.history、low_conf_spans | wu2cmn 返回 asr.mandarin，cmn2wu 返回 generation.wu_text、style、note |

- 将 A 的 `asr.dialect_text` 传给 `text`，将 `asr.low_conf_spans` 原样传给同名字段。例如 `[{"term":"两份","confidence":0.4}]`。历史可用字符串列表或含 text 的对象列表，最近四轮生效。当前句不要重复放入历史。
- 把 B 返回的 `asr.mandarin` 合并到已有 ASR 对象中，保留原有录音、方言转写及置信度。词条卡从 explanations 读取 term、meaning、reading、example、scene、confusable、evidence、confidence。未知词可能没有例句和读音。
- `entities.food` 和 `materials` 是原话或明确上下文提到的菜名和材料。材料中可能包含明确要求不要放的食材，不能据此直接生成订单。价格和数量保留原始单位，未知返回 null。
- 出现 `needs_confirmation=true` 时显示确认提示，待确认后再送 TTS。词条置信度是规则等级，不能当作声学概率。摘要为选做功能，当前 summary 为 null。
- 翻译默认 wu2cmn。direction 可放在 JSON 或查询串内，查询串优先。风格可选 casual、polite。输入为空、超长或参数不合法时返回 HTTP 422 和 error。
- `llm` 表示模型返回了有效结构，数值、称呼等仍由规则校验。`rules` 表示主动保留不确定内容或没有配置模型。`rules_fallback` 表示请求超时、网络异常或模型返回格式错误，已改用词典结果。

## 技术实现与来源

1. [词典](../data/lexicon/shanghai.csv) 共 158 条。使用仓库 4,851 条 ASR 标签统计字符串出现次数，131 个词条有命中。该统计允许长短词重叠。96 条读音按相同词形从 [Verbavia 词频表](https://huggingface.co/datasets/Verbavia/shanghainese-word-frequency) 的 reading 字段补充，未匹配项留空。中文解释与例句为课程项目整理，未经过母语者逐条校订。
2. [平行例句](../data/lexicon/parallel.csv) 来自 [WenetSpeech-Wu-Bench](https://huggingface.co/datasets/ASLP-lab/WenetSpeech-Wu-Bench) 的 ASR 和 AST。删除 AST 编号最后一个分段后缀并按 ASR 编号分组，3,000 条译文对应 2,669 个编号，其中 2,385 个只对应一条译文。从中筛选 30 组短句并保留编号。没有直接采用任务书中未经说明的 2,576 对统计口径。
3. [场景卡](../data/scenarios/cards.json) 覆盖食堂、社区、家庭与通用场景。先按最长词匹配，再以当前句和最近四轮判断场景，取最多三组相关沪普例句加入提示词。修改 CSV 或 JSON 后重启加载。
4. [理解与翻译接口](../app/backend/understanding_service.py) 负责请求校验、合并模型和规则结果。[检索与规则](../app/backend/wu_knowledge.py) 提供词条、候选实体和初稿。[提示词与模型客户端](../app/backend/wu_llm.py) 使用 OpenAI 兼容接口，单次调用时限 8 秒。词条证据由程序附加。普通话释义和回复仍可能发生误译或语气偏差。

## 本机检查结果

命令在 WuTalk 根目录执行。第二行需要先启动 B 服务，输出文件名可自行指定。

```powershell
..\.venv-b\Scripts\python.exe -m pytest -q tests/test_b.py
..\.venv-b\Scripts\python.exe -m work.evaluate_b work/b_new_results.csv
```

6 个行为测试通过。[40 条自编用例](../work/b_cases.csv) 的 [HTTP 实测表](../work/b_results.csv) 包括 26 条理解、6 条沪转普、4 条日常普转沪及 4 条礼貌普转沪。39 条取得有效模型输出，1 条因“gang 豆”进入确认流程。39 条模型请求的端到端延迟中位数为 454 ms，已预热，不含语音识别和语音合成。

- 26 条场景标签均与预设相符。其中食堂 12 条、社区 5 条、家庭 5 条、通用 4 条。场景由关键词、历史和模型共同判断。
- 6 条沪转普去掉句末标点后与参考文本相同。8 条普转沪均保留所列关键表达或语气要求，未作母语者自然度打分。
- 复核后修正了第 16 条“楼道个灯”和第 23 条“晓得”的普通话表达，表中这两行已用修正后的服务重新测量。个别建议回复偏保守。样例用于开发和调试，不能据此推断真实业务准确率或论文基准表现。

## 换一台机器

安装 Python 3.10 以上版本。在仓库根目录用以下命令启动独立 API，未配置模型时仅运行词典规则。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r app/backend/requirements-b.txt
.\.venv\Scripts\python.exe -m uvicorn app.backend.understanding_service:app --host 127.0.0.1 --port 8003
```

需要接大模型时，将 [配置示例](../.env.b.example) 中的字段写入仓库根目录的 `.env`，按服务商设置 BASE_URL、MODEL、API_KEY。可选用通义千问兼容接口或 DeepSeek，普通 JSON 模式设置 `WUTALK_LLM_SCHEMA=0`。配置云服务后会将当前句、相关历史和检索片段发给该服务。密钥不要提交。云端接口本次未实测。

本机一键脚本强制走本地 Qwen。使用 [Qwen2.5-3B-Instruct-GGUF](https://modelscope.cn/models/Qwen/Qwen2.5-3B-Instruct-GGUF) 的 q4_k_m 文件和 [llama.cpp b13368 Windows Vulkan x64](https://github.com/ggml-org/llama.cpp/releases/tag/b13368)。模型与运行工具都在仓库外。本机 NVIDIA 显卡为 Vulkan1，其他机器可用 llama-server.exe --list-devices 确认后调整 [启动脚本](../work/start_b.py)。同机同时运行 A 的 TTS 和 B 的模型时需要另测显存占用。
