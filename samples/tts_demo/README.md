# 沪语 TTS 演示音频（成员 A）

由 CosyVoice2-Wu-SFT（zero-shot，prompt 为 Bench 官方 `tts_prompt_wav/A0002_S0003_0_G0003_G0004_33.wav`）在 RTX 4060 Laptop 8GB 上以 fp16 合成，24 kHz 单声道 wav。

| 文件 | 沪语文本 | 音频时长 | 合成耗时 |
|---|---|---|---|
| food.wav | 阿姨，今朝还有豇豆炒肉伐？ | 3.84s | 11.6s |
| daily.wav | 侬好，今朝天气老好额，阿拉出去白相一记好伐？ | 5.36s | 10.2s |
| family.wav | 阿拉屋里向养了一只小猫，伊老欢喜晒太阳个。 | 3.68s | 9.1s |
| community.wav | 侬先拿身份证过来，再去窗口登记，晓得了伐？ | 5.56s | 9.6s |

生成脚本：`app/tts_service/gen_demo.py`；服务：`app/backend/tts_service.py`（`POST /api/tts`）。
