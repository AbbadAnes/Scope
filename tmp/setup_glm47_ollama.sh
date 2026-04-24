#!/bin/sh
set -eu

MODEL_FILE="/Users/anesabbad/Downloads/GLM-4.7-Flash-UD-IQ1_S.gguf"
MODEL_URL="https://huggingface.co/unsloth/GLM-4.7-Flash-GGUF/resolve/main/GLM-4.7-Flash-UD-IQ1_S.gguf"
MODEL_NAME="glm47flash-iq1"
MODEFILE="/Users/anesabbad/Documents/git-repos/Scope/tmp/ollama-glm47flash-iq1.Modelfile"
API_BASE="http://localhost:8000"
TEST_URL="https://old.reddit.com/r/technology/comments/1rqq93s/report_creating_a_5second_ai_video_is_like/?ref=readnext_3"

echo "[setup] ensuring ollama is running"
if ! curl -fsS http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  brew services start ollama >/dev/null 2>&1 || true
  sleep 3
fi

echo "[setup] resuming GLM download"
wget -c -O "$MODEL_FILE" "$MODEL_URL"

echo "[setup] creating ollama model $MODEL_NAME"
ollama create "$MODEL_NAME" -f "$MODEFILE"

echo "[setup] smoke test on ollama openai endpoint"
python3 - <<'PY'
import json
import urllib.request

req = urllib.request.Request(
    "http://127.0.0.1:11434/v1/chat/completions",
    data=json.dumps(
        {
            "model": "glm47flash-iq1",
            "messages": [{"role": "user", "content": "Return JSON only: {\"ok\":true}"}],
            "temperature": 0,
            "max_tokens": 20,
        }
    ).encode(),
    headers={"Content-Type": "application/json"},
)
print(urllib.request.urlopen(req, timeout=300).read().decode())
PY

echo "[setup] smoke test through app annotation endpoint"
python3 - <<'PY'
import json
import urllib.request

payload = {"url": "https://old.reddit.com/r/technology/comments/1rqq93s/report_creating_a_5second_ai_video_is_like/?ref=readnext_3"}
req = urllib.request.Request(
    "http://localhost:8000/api/annotations/suggest",
    data=json.dumps(payload).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)
print(urllib.request.urlopen(req, timeout=300).read().decode())
PY

echo "[setup] completed"
