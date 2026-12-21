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

### 6. 自动化测试（`tests/test_app.py`，10 个）

覆盖：健康检查；沪语文字轮次与历史；候选词 `gang 豆` 低置信确认；multipart 音频轮次 + 原声媒体；普通话→沪语 + TTS 回写 + 历史；独立翻译；收藏/查词/纠错反馈；输入校验与路径安全；删除会话清理音频；live 模式下游不可用降级。

## 本机验证记录

- 环境：Windows，RTX 4060 Laptop 8GB；E 盘约 797GB 可用；`E:\Projects\WuTalk\.venv`（Python 3.13，应用依赖已装）。
- 测试：`.venv\Scripts\python.exe -m pytest -q tests\test_app.py tests\test_app_live.py tests\test_b.py` → **17 passed**（应用 10 + live 联调 1 + B 原有用例 6）。
- 浏览器：用无头 Edge（1440×1000 桌面、390×844 移动）实际操作界面并截图：首页 → 示例句发送 → 词条弹窗 → 收藏 → 词典检索 → 切「我说普通话」→ 生成沪语 → 合成播放（结束后按钮复位）→ 纠正转写 → 用建议回复 → 普→沪表达 → 刷新后会话/收藏/纠错仍在 → 新建会话 → 上传音频与原声播放。全程无 console error；移动端无横向溢出。
- live 链路：`tests/test_app_live.py` 通过 uvicorn 线程启动替身 ASR / 替身 TTS / 真正的 B 服务，经真实 HTTP 验证了 multipart 上传、`low_conf_spans` 透传、候选词确认、普通话→沪语、TTS 地址重写与 wav 代理；另用不可达地址验证了下游失败时的降级。

## 仍未完成 / 依赖外部资源

- **真实 ASR**：缺 `work/model/model.int8.onnx`（133MB，gitignore）。下载方式见 `work/model/README.md`；A 的 `requirements.txt` 还需装进运行环境（`.venv\Scripts\python.exe -m pip install -r app\backend\requirements.txt`）。
- **真实 TTS**：缺 `app/tts_service/pretrained_models/CosyVoice2-Wu-SFT`（约 3.8GB）、upstream CosyVoice 代码与 `venv313` 环境（均 gitignore，按 `app/backend/README.md` 第 2 节重建）。
- **LLM 增强**：仓库根目录无 `.env`，B 走规则模式（`mode=rules`）。要 LLM 参与，按 `docs/B_PROGRESS.md` 配置 `WUTALK_LLM_BASE_URL` 等（云端 B 未实测）或准备本地 Qwen + llama.cpp。
- 以上模型到位后：按 `docs/C_PROGRESS.md` 上方启动三个服务，再 `start_app.cmd live` 做一次真实音频的端到端联调；目前演示模式（mock）全流程可用。
- 可选项：UC-06 摘要/待办、TTS 缓存、会话搜索、导出。
