# 成员 A — 语音处理模块（ASR / 文本规范化 / 规则翻译 / 沪语 TTS）

本目录下 A 负责的文件：

| 文件 | 作用 |
|---|---|
| `asr_engine.py` | SOS 引擎封装：sherpa-onnx 加载 Conformer-U2pp-Wu int8 模型；音频解码（soundfile / ffmpeg 回退）、重采样 16k 单声道、识别 |
| `asr_service.py` | FastAPI（8001）：`POST /api/asr`、`POST /api/translate`、`GET /health` |
| `tts_service.py` | FastAPI（8002）：`POST /api/tts`、`GET /api/tts/files/{name}`、`GET /health` |
| `dialect.py` | 沪语词表、语言检测（shanghainese / mandarin / code_mixed）、吴→普与普→吴**规则基线**翻译、书写变体归一化 `canonicalize()` |
| `requirements.txt` | ASR 服务依赖（Python 3.13 系统环境即可） |

## 1. 启动 ASR 服务（端口 8001）

```bash
cd WuTalk
python -m uvicorn app.backend.asr_service:app --host 0.0.0.0 --port 8001
```

模型文件：`work/model/model.int8.onnx`（133MB，未入 Git，下载方式见 `work/model/README.md`）+ `work/model/tokens.txt`。

### 接口示例

```bash
# 上传 wav（也支持 mp3/m4a/webm，走 imageio-ffmpeg 转码）
curl -X POST http://127.0.0.1:8001/api/asr -F "file=@samples/wav/21929985722_kphda_363_5900.wav"

# base64 JSON
curl -X POST http://127.0.0.1:8001/api/asr -H "Content-Type: application/json" \
  -d '{"audio_base64": "<BASE64>"}'

# 规则翻译基线
curl -X POST http://127.0.0.1:8001/api/translate -H "Content-Type: application/json" \
  -d '{"text": "侬今朝呒没去白相啊", "direction": "wu2cmn"}'
curl -X POST http://127.0.0.1:8001/api/translate -H "Content-Type: application/json" \
  -d '{"text": "阿姨，请问今天还有没有豇豆炒肉？", "direction": "cmn2wu"}'
```

返回符合 `docs/API_SCHEMA.md` 的 `asr` 块：

```json
{
  "asr": {
    "dialect_text": "侬覅讲搿种店价啥三十六块侬吃吃鱼我吃吃了侬只要讲",
    "normalized_text": "侬覅讲搿种店价啥三十六块侬吃吃鱼我吃吃了侬只要讲",
    "mandarin": "你不要讲这种店价什么三十六块你吃吃鱼我吃吃了你只要讲",
    "language": "shanghainese",
    "confidence": 0.93,
    "low_conf_spans": [],
    "duration_s": 5.9,
    "timing_ms": 159.3,
    "rtf": 0.027,
    "tokens": ["侬", "覅", "..."],
    "filename": "a.wav"
  },
  "understanding": null,
  "generation": null,
  "error": null
}
```

**已实测**：全量 4851 条 / 9.75h CER **14.17%**（论文 Conformer-U2pp-Wu 15.14%）；平均时延 110–126ms/句，RTF≈0.016，模型加载 0.61s，内存约 325MB（CPU 6 线程）。
**已知限制**：sherpa-onnx 2.0.4 的 `OfflineRecognitionResult.ys_log_probs` 在这个 int8 CTC 导出里为空。成员 C 已补 `app/backend/asr_confidence.py` 做第二遍置信度计算（`onnxruntime` 跑同一 ONNX 的 `log_probs` + `kaldi-native-fbank` 复算与 sherpa 对齐的 fbank 特征 + CTC Viterbi 强制对齐 sherpa 的 tokens）：现在 `confidence` 为 0..1 的对齐 token 后验均值，`low_conf_spans` 为连续低后验 token 合并（默认阈值 0.40，`WUTALK_ASR_LOW_CONF` 可调）；任何失败会自动退回 `confidence=null` / `low_conf_spans=[]`。`mandarin` 为规则词典基线，正式效果由成员 B 的 LLM 模块替换/增强；`confidence` 是模型后验、不等于正确率（模型可能高置信地写错字）。

## 2. 启动沪语 TTS 服务（端口 8002）

实际环境：**venv313**（Python 3.13，`--system-site-packages` 复用系统已装好的 `torch 2.11.0+cu126` / CUDA），并单独安装匹配的 `torchaudio 2.11.0+cu126` 与 CosyVoice 依赖；CosyVoice 代码固定在 upstream 仓库对应的 commit `c93d3dda...`。

模型：`ASLP-lab/WenetSpeech-Wu-Speech-Generation` 的 CosyVoice2 基座 + `CosyVoice2-Wu-SFT`（已用 `app/tts_service/download_models.py` 下载到 `app/tts_service/pretrained_models/CosyVoice2-Wu-SFT/`，约 3.8GB，`.gitignore` 排除）。

```bash
# 1) 代码（已在本机完成；重装时执行）
cd app/tts_service
git clone --depth 1 https://github.com/ASLP-lab/WenetSpeech-Wu-Repo.git upstream
cd upstream/Generation/CosyVoice
git init && git remote add origin https://github.com/FunAudioLLM/CosyVoice.git
git fetch --depth 1 origin c93d3dda01ae69fde8a4b2372f0e4260135599c3 && git checkout FETCH_HEAD
cd third_party/Matcha-TTS
git init && git remote add origin https://github.com/shivammehta25/Matcha-TTS.git
git fetch --depth 1 origin dd9105b34bf2be2230f4aa1e4769fb586a3c824e && git checkout FETCH_HEAD

# 2) 模型下载
python app/tts_service/download_models.py

# 3) venv（Python 3.13 复用系统 torch CUDA）
py -m venv --system-site-packages app/tts_service/venv313
app/tts_service/venv313/Scripts/python.exe -m pip install "torchaudio==2.11.0+cu126" --no-deps -f https://download.pytorch.org/whl/cu126/torchaudio/
app/tts_service/venv313/Scripts/python.exe -m pip install "transformers==4.51.3" "diffusers==0.29.0" "conformer==0.3.2" einops "hyperpyyaml==1.2.2" "omegaconf==2.3.0" "inflect==7.3.1" "modelscope" "librosa==0.10.2" "ruamel.yaml==0.18.6" "hydra-core==1.3.2" "lightning==2.2.4" gdown wget pyworld "rich==13.7.1" -i https://pypi.tuna.tsinghua.edu.cn/simple

# 4) 启动服务（注意要用 venv313 的 python）
app/tts_service/venv313/Scripts/python.exe -m uvicorn app.backend.tts_service:app --host 0.0.0.0 --port 8002
```

- 提示音频：`data/tts_prompt/prompt.wav`（Bench 官方 TTS prompt，16k 6.86s），对应文本 `最少辰光阿拉是做撒呃喃，有钞票就是到银行里保本保息。`
- 默认 `fp16=True`（fp32 在 8GB 显卡上加载会 OOM；fp16 峰值显存约 2.9GB）。
- 代码已 patch `torchaudio.load` 改用 soundfile（torchaudio 2.11 默认需要 torchcodec）。
- 实测：模型加载 13.2s；合成 3.8–5.6s 沪语语音耗时 9–12s（约 RTF 1.5–2.2，GPU 4060 Laptop，fp16）；生成音频用 ASR 回环可听懂（如“阿姨，今朝还有豇豆炒肉伐？”→ ASR“阿姨今朝还有缸头炒肉伐”）。
- 演示音频已生成在 `samples/tts_demo/`（4 条 + manifest.csv）。
- 若模型/环境不可用，`/api/tts` 返回 503 + `error.code = TTS_UNAVAILABLE / MODEL_MISSING`，前端降级为只显示文本。

```bash
curl -X POST http://127.0.0.1:8002/api/tts -H "Content-Type: application/json" \
  -d '{"wu_text": "阿姨，今朝还有豇豆炒肉伐？"}'
# -> {"tts_audio_url": "/api/tts/files/tts_xxxxxxxx.wav", "timing_ms": 13302.6, "duration_s": 3.84, "error": null}
```

## 3. 与成员 C 的对接

- C 的后端（8000）可以直接 HTTP 调 8001/8002，或把 `app.backend.asr_engine.ASREngine` 作为库导入（CPU 推理，需全局单例，避免每请求重复加载）。
- `/api/asr` 返回 `asr` 块，`/api/tts` 返回 `tts_audio_url`，字段名与 `docs/API_SCHEMA.md` 一致；`understanding` / `generation.wu_text` 由成员 B 填充。
- 规则翻译 `/api/translate` 只是 A 的兜底基线，B 接入 LLM 后可覆盖同一端点。
