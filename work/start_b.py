"""Local Windows demo. Own the model child process for the API lifetime."""
import os
from pathlib import Path
import secrets
import subprocess
import time

import httpx
import uvicorn

BASE = Path(__file__).resolve().parents[2]
SERVER = BASE / "llama-runtime" / "llama-server.exe"
MODEL = BASE / "qwen2.5-3b-instruct-q4_k_m.gguf"
URL = "http://127.0.0.1:18083"


def main():
    key = secrets.token_hex(24)
    os.environ.update(WUTALK_LLM_API_KEY=key, WUTALK_LLM_BASE_URL=URL + "/v1",
                      WUTALK_LLM_MODEL="qwen2.5-3b-instruct", WUTALK_LLM_SCHEMA="1")
    command = [str(SERVER), "-m", str(MODEL), "--host", "127.0.0.1", "--port", "18083",
               "--device", "Vulkan1", "-ngl", "99", "-c", "4096", "-np", "1",
               "--api-key", key, "--alias", "qwen2.5-3b-instruct", "--verbosity", "1"]
    print("正在启动本地 Qwen，首次加载和预热可能需要半分钟。", flush=True)
    with subprocess.Popen(command) as server:
        try:
            with httpx.Client(base_url=URL, trust_env=False, timeout=60,
                              headers={"Authorization": "Bearer " + key}) as client:
                for _ in range(60):
                    if server.poll() is not None:
                        raise RuntimeError("本地模型启动失败，请检查 18083 端口和显卡设置。")
                    try:
                        if client.get("/health").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.5)
                client.post("/v1/chat/completions", json={
                    "model": "qwen2.5-3b-instruct", "max_tokens": 4,
                    "messages": [{"role": "user", "content": "侬好"}]}).raise_for_status()
                # 4-token 的短预热不足以覆盖结构化 JSON 生成：在 RTX 4060 上首次真实
                # understand 请求实测 8.1s，超过 wu_llm 的 8s 上限而回退成规则结果。
                # 这里用 B 实际使用的 prompt/参数再预热一次，让第一句用户请求就命中 LLM。
                from app.backend.wu_llm import messages
                warm = messages(
                    "今朝天气老好。", [], "general", [], "understand", None,
                    {"intent": "陈述", "mandarin": "今天天气很好。", "reply": "好的，我知道了。"},
                )
                client.post("/v1/chat/completions", json={
                    "model": "qwen2.5-3b-instruct", "messages": warm, "temperature": 0,
                    "max_tokens": 384, "response_format": {"type": "json_object"}}).raise_for_status()
                print("本地 Qwen 已预热（结构化 JSON）。", flush=True)
            print("B 模块接口文档 http://127.0.0.1:8003/docs  按 Ctrl+C 退出。", flush=True)
            uvicorn.run("app.backend.understanding_service:app", host="127.0.0.1", port=8003)
        finally:
            server.terminate()


if __name__ == "__main__":
    main()
