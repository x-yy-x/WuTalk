# 模型文件说明

本目录只提交了 `tokens.txt`（模型字符表，5949 tokens，包含方言字）。

推理所需的 `model.int8.onnx`（133MB）未纳入 Git，请按以下方式下载：

```bash
# 方式一：HuggingFace mirror
curl -L "https://hf-mirror.com/csukuangfj2/sherpa-onnx-wenetspeech-wu-u2pp-conformer-ctc-zh-int8-2026-02-03/resolve/main/model.int8.onnx" -o model.int8.onnx

# 方式二：ModelScope
# 搜索 ASLP-lab/WenetSpeech-Wu-Bench 或 csukuangfj 对应模型仓库
```

模型来源：`csukuangfj2/sherpa-onnx-wenetspeech-wu-u2pp-conformer-ctc-zh-int8-2026-02-03`
（由 ASLP-lab 的 Conformer-U2pp-Wu 转换得到的 int8 ONNX CTC 模型）。

官方原始权重（约 525MB，需 WeNet 框架推理）：
`ASLP-lab/WenetSpeech-Wu-Speech-Understanding` → `u2++/u2++.pt`、`u2++/dict/lang_char.txt`、`u2++/train.yaml`。

> `tokens.txt` 与官方 `u2++/dict/lang_char.txt` 内容一致，可直接互用。
