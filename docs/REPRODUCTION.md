# WenetSpeech-Wu（ACL 2026 Findings）复现评估与实测记录

日期：2026-12-15　论文：`paper/WenetSpeech-acl.1395.pdf`（arXiv:2601.11027）

## 1. 论文做了什么
- **WenetSpeech-Wu**：约 8,000 小时、386 万条吴语语音（平均 7.45s，最长 30s），8 个吴语次方言 + 37% Unknown，11 个领域；
  多维标注：转写+置信度、吴语→普通话译文、领域/次方言、性别/年龄、情感、DNSMOS/SNR、韵律特征。
  质量分级：ASR-Mid 7388h（conf>0.6）、ASR-High 795h（conf>0.85）；AST 795h；SpkAttr 2986h；Emo 500h；
  TTS-Mid 7388h / TTS-High 1500h；Instruct-Pro 679h / Instruct-Emo 161h。
- **WenetSpeech-Wu-Bench**：ASR 9.75h/4851 条（上海话、苏州话、沪普混说，含单/多人说话）；AST 3000 条/4.4h；
  性别/年龄/情感分类；TTS 242 句/12 说话人；Instruct TTS。Bench 为严格 held-out 人工校验集。
- **模型**：Conformer-U2pp-Wu（123M，从零训练）、Whisper-Medium-Wu（769M 微调）、Step-Audio2-Wu-ASR（7B LoRA）、
  Step-Audio2-Wu-Und（统一理解）、CosyVoice2-Wu-CPT/SFT/SS、CosyVoice2-Wu-instruct。全部已开源权重。

## 2. 论文主要结果（ASR，CER% on WS-Wu-Bench ASR 9.75h，Table 4）
| 模型 | In-House Dialogue | In-House Reading | WS-Wu-Bench ASR |
|---|---|---|---|
| Paraformer | 63.13 | 66.85 | 64.92 |
| SenseVoice-small | 29.20 | 31.00 | 46.85 |
| Whisper-medium | 79.31 | 83.94 | 78.24 |
| FireRedASR-AED-L | 51.34 | 59.92 | 56.69 |
| Step-Audio2-mini | 24.27 | 24.01 | 26.72 |
| Qwen3-ASR（商用） | 23.96 | 24.13 | 29.31 |
| Tencent-Cloud-ASR（商用） | 23.25 | 25.26 | 29.48 |
| Gemini-2.5-pro（商用） | 85.50 | 84.67 | 89.99 |
| **Conformer-U2pp-Wu** | 15.20 | 12.24 | **15.14** |
| **Whisper-medium-Wu** | 14.19 | 11.09 | **14.33** |
| **Step-Audio2-Wu-ASR** | 8.68 | 7.86 | **12.85** |
| Dolphin-small | 24.78 | 27.29 | 26.93 |
| TeleASR | 29.07 | 21.18 | 30.81 |
| Step-Audio2-FT | 8.02 | 6.14 | 15.64 |
| Tele-CTC-FT | 11.90 | 7.23 | 23.85 |

理解（Table 5，Step-Audio2-Wu-Und）：ASR 13.23，AST BLEU 53.13，Gender 0.956，Age 0.729，Emotion 0.712
（Qwen3-Omni：44.27 / 33.31 / 0.977 / 0.541 / 0.667；Step-Audio2-mini：26.72 / 37.81 / 0.855 / 0.370 / 0.460）。
TTS（Table 6）：CosyVoice2-Wu-SS easy CER 5.42 / hard 15.45；instruct TTS（Table 7）Pitch 0.74、Speech Rate 0.82、PMOS 3.68。

## 3. 关键结论：论文**没有**单独报告这两项指标
- 论文/附录/GitHub README/HF 数据卡 **均未给出**“沪语专门词汇识别率”或“沪语普通话混说识别率”，
  只在整个 9.75h 混合测试集上报告总体 CER。Bench 的 `understanding/asr.parquet` 只有 `task, utt_id, audio, label` 四列，
  没有次方言/混说/说话人等标签，因此无法按官方口径拆分。
- 为回答该问题，我们用启发式词表对测试集自行分类，并用官方发布的 Conformer-U2pp-Wu（sherpa-onnx int8 CTC 导出，133MB）
  在**完整 4851 条/9.75h** 上实测：

### 实测结果（int8 CTC greedy，脚本在 `work/`）
| 分组（启发式） | 条数 | 时长 | 参考字数 | CER% | 字符准确率 |
|---|---|---|---|---|---|
| 吴语为主 wu_dominant | 1552 | 2.79h | 37512 | 14.99 | 85.01% |
| **沪普混说 code_mixed** | 2647 | 6.03h | 92309 | **13.36** | **86.64%** |
| 仅普通话 mandarin_only | 343 | 0.57h | 7707 | 16.12 | 83.88% |
| 中性 neutral | 309 | 0.36h | 4484 | 20.43 | 79.57% |
| **全部** | 4851 | 9.75h | 142012 | **14.17** | 85.83% |

- 对比论文 Conformer-U2pp-Wu 的 15.14%，实测 14.17% —— 复现成功（差约 1pp，来自 int8 导出/greedy 解码/文本归一化差异）。
- **沪语专门词汇**（自定义吴语词表标注的 19701 个参考字）：字符准确率 **88.99%**（错误 2170：替换 1405、删除 765），
  略高于其他字 86.90%。高频词整词全对率：里向 99.1%、辰光 98.6%、哪能 98.4%、阿拉 97.1%、事体 97.2%、物事 96.8%、交关 96.4%；
  低：呒没 1.5%（模型总把“呒没”写成“没”，属书写变体）、啥个 66.0%、勿是 62.8%、搿个 75.3%。
- 典型“书写变体”误差：的↔个 528/336、这↔搿 450/174、这→迭 330、不↔勿 315/246、呒→删 480、末→么 250、唻→了 123、忒→太。
  等价变体归一化后 CER 从 14.17% 降到 **12.89%** —— 约 1.3pp 的误差是方言字/普通话字书写不一致造成的。
- 注意：上述分组与词表均为本项目启发式近似，**不是官方数字**；官方只给总体 CER。

## 4. 复现可行性
- **完整训练复现：不可行**。需要约 8,000h 数据（即使只算音频约 0.9TB）+ 多卡 GPU；
  123M Conformer 从零训练（warmup 25000 步）、769M Whisper 微调、7B Step-Audio2 LoRA、500M CosyVoice2 CPT 10 epochs，
  单张 RTX 4060 8GB 无法完成。
- **数据可得性（2026-12-15 实测）**：
  - `ASLP-lab/WenetSpeech-Wu`（HF 与 ModelScope）仓库里只有 README + .gitattributes，**8000h 数据并未上传**；
  - 第三方 `yuekai/WenetSpeech_Wu_1k`（233 个 parquet，106GB）需要登录授权，无法直接下；
  - **Bench 可完整下载**（`understanding/asr.parquet` 1.03GB + AST/age/gender/emotion + generating 提示音频），已下载到 `work/asr.parquet`；
  - 已公开模型：u2++ 525MB、whisper-medium 3.27GB、Step-Audio2 LoRA adapter 104MB（需 7B 基座）、CosyVoice2 系列约 2GB/个、
    sherpa-onnx int8 u2++ 133MB。
- **推理复现：可行且已完成**（上面实测）。Whisper-medium-Wu（3.27GB，磁盘剩余不足）和 Step-Audio2-Wu-ASR（需 7B 基座 >8GB 显存）
  未在本机运行；TTS 未尝试。

## 5. 文件位置
- `samples/`：25 条典型样本 wav + `manifest.csv`（类别/参考/识别/词表命中）+ `README.md`
- `work/asr.parquet`：官方 Bench ASR 测试集原始文件（1.03GB）
- `work/full_wav/`：全部 4851 条测试音频（1.1GB）
- `work/model/`：sherpa-onnx WenetSpeech-Wu u2++ int8 模型 + tokens
- `work/full_results.csv`：全量识别结果（utt_id, ref, hyp, dur）
- `work/eval_results.csv`、`work/bench_asr_categories.csv`：300 条分层抽样结果与启发式分类
- 脚本：`work/lexicon.py`（词表）、`work/score.py`（CER/词表统计）、`work/run_full2.py`（全量推理）、`work/make_samples.py`
