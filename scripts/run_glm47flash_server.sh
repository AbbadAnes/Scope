#!/bin/zsh

set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname "$0")" && pwd)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/.." && pwd)
DEFAULT_CONFIG_PATH="$SCRIPT_DIR/glm47flash.launchd.env"
if [[ ! -f "$DEFAULT_CONFIG_PATH" ]]; then
  DEFAULT_CONFIG_PATH="$REPO_ROOT/tmp/glm47flash.launchd.env"
fi
CONFIG_PATH=${GLM_CONFIG_PATH:-"$DEFAULT_CONFIG_PATH"}

if [[ -f "$CONFIG_PATH" ]]; then
  source "$CONFIG_PATH"
fi

resolve_llama_server_bin() {
  if [[ -n "${LLAMA_SERVER_BIN:-}" && -x "${LLAMA_SERVER_BIN}" ]]; then
    print -r -- "${LLAMA_SERVER_BIN}"
    return 0
  fi

  local candidate=""
  for candidate in /opt/homebrew/bin/llama-server /usr/local/bin/llama-server; do
    if [[ -x "$candidate" ]]; then
      print -r -- "$candidate"
      return 0
    fi
  done

  candidate=$(command -v llama-server 2>/dev/null || true)
  if [[ -n "$candidate" && -x "$candidate" ]]; then
    print -r -- "$candidate"
    return 0
  fi

  print -u2 -- "Could not find llama-server. Set LLAMA_SERVER_BIN in $CONFIG_PATH."
  return 1
}

LLAMA_SERVER_BIN=$(resolve_llama_server_bin)

: "${GLM_MODEL_PATH:=/Users/anesabbad/Downloads/GLM-4.7-Flash-UD-IQ1_S.gguf}"
: "${GLM_HOST:=127.0.0.1}"
: "${GLM_PORT:=11435}"
: "${GLM_ALIAS:=glm47flash-iq1}"
: "${GLM_CTX_SIZE:=2048}"
: "${GLM_PARALLEL:=1}"
: "${GLM_BATCH_SIZE:=512}"
: "${GLM_UBATCH_SIZE:=256}"
: "${GLM_GPU_LAYERS:=36}"
: "${GLM_REASONING_BUDGET:=0}"
if [[ -z "${GLM_CHAT_TEMPLATE_KWARGS:-}" ]]; then
  GLM_CHAT_TEMPLATE_KWARGS='{"enable_thinking": false}'
fi

if [[ ! -f "$GLM_MODEL_PATH" ]]; then
  print -u2 -- "Missing GLM model file: $GLM_MODEL_PATH"
  exit 1
fi

typeset -a extra_args
extra_args=()
if [[ -n "${GLM_EXTRA_ARGS:-}" ]]; then
  extra_args=(${(z)GLM_EXTRA_ARGS})
fi

print -r -- "Starting GLM local server on ${GLM_HOST}:${GLM_PORT} with model ${GLM_ALIAS}"

exec "$LLAMA_SERVER_BIN" \
  -m "$GLM_MODEL_PATH" \
  --host "$GLM_HOST" \
  --port "$GLM_PORT" \
  --alias "$GLM_ALIAS" \
  --ctx-size "$GLM_CTX_SIZE" \
  --parallel "$GLM_PARALLEL" \
  --batch-size "$GLM_BATCH_SIZE" \
  --ubatch-size "$GLM_UBATCH_SIZE" \
  --gpu-layers "$GLM_GPU_LAYERS" \
  --reasoning-budget "$GLM_REASONING_BUDGET" \
  --chat-template-kwargs "$GLM_CHAT_TEMPLATE_KWARGS" \
  --jinja \
  --no-warmup \
  "${extra_args[@]}"
