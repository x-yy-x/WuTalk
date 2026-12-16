# WenetSpeech-Wu-Bench ASR 典型样本（25 条）

来源：`ASLP-lab/WenetSpeech-Wu-Bench` → `understanding/asr.parquet`（官方 9.75 小时、4851 条 ASR 测试集，16 kHz 单声道 PCM WAV）。
抽取脚本：`../work/extract_samples.py`，识别脚本：`../work/make_samples.py`。

`manifest.csv` 列说明：

| 列 | 含义 |
|---|---|
| `file` | 相对本目录的 wav 路径 |
| `utt_id` | 官方测试集 utt_id |
| `category` | **本项目启发式分类**（官方测试集没有子方言/混说标签）：`wu_dominant` 以沪语方言字词为主；`code_mixed` 同时含沪语方言词和普通话词；`mandarin_only` 只有普通话词；`neutral` 未命中两套词表 |
| `duration_s` | 音频时长（秒） |
| `ref` | 官方人工校验转写（参考文本） |
| `hyp` | 本文用公开发布的 Conformer-U2pp-Wu（sherpa-onnx int8 CTC 导出，133 MB）得到的识别结果 |
| `cer` | 该条字符错误率 |
| `wu_terms` / `mandarin_terms` | 命中的启发式沪语/普通话词表项（词表见 `../work/lexicon.py`） |

说明：词表分类是近似统计，不是官方口径；官方论文/数据卡未给出"沪语专门词汇识别率"或"沪普混说识别率"的单独数字。
