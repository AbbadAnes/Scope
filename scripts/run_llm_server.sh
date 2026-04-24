#!/bin/zsh

set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname "$0")" && pwd)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/.." && pwd)

CONFIG_PATH=${1:-${LLM_CONFIG_PATH:-}}
if [[ -z "$CONFIG_PATH" ]]; then
  print -u2 -- "Missing config path. Usage: run_llm_server.sh /path/to/runtime.launchd.env"
  exit 1
fi

if [[ ! -f "$CONFIG_PATH" ]]; then
  print -u2 -- "Missing config file: $CONFIG_PATH"
  exit 1
fi

source "$CONFIG_PATH"

resolve_value() {
  local primary_name="$1"
  local legacy_name="$2"
  local default_value="$3"
  local resolved_value=""

  if [[ -n "$primary_name" ]]; then
    resolved_value="${(P)primary_name:-}"
  fi
  if [[ -z "$resolved_value" && -n "$legacy_name" ]]; then
    resolved_value="${(P)legacy_name:-}"
  fi
  if [[ -z "$resolved_value" ]]; then
    resolved_value="$default_value"
  fi

  print -r -- "$resolved_value"
}

resolve_bool() {
  local raw_value="$1"
  case "${raw_value:l}" in
    1|true|yes|on) print -r -- "true" ;;
    *) print -r -- "false" ;;
  esac
}

resolve_llama_server_bin() {
  local configured_bin=""
  configured_bin=$(resolve_value "LLAMA_SERVER_BIN" "" "")
  if [[ -n "$configured_bin" && -x "$configured_bin" ]]; then
    print -r -- "$configured_bin"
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
LLM_SERVICE_NAME=$(resolve_value "LLM_SERVICE_NAME" "" "Local LLM")
LLM_MODEL_PATH=$(resolve_value "LLM_MODEL_PATH" "GLM_MODEL_PATH" "")
LLM_HOST=$(resolve_value "LLM_HOST" "GLM_HOST" "127.0.0.1")
LLM_PORT=$(resolve_value "LLM_PORT" "GLM_PORT" "11435")
LLM_ALIAS=$(resolve_value "LLM_ALIAS" "GLM_ALIAS" "local-llm")
LLM_CTX_SIZE=$(resolve_value "LLM_CTX_SIZE" "GLM_CTX_SIZE" "4096")
LLM_PARALLEL=$(resolve_value "LLM_PARALLEL" "GLM_PARALLEL" "1")
LLM_BATCH_SIZE=$(resolve_value "LLM_BATCH_SIZE" "GLM_BATCH_SIZE" "512")
LLM_UBATCH_SIZE=$(resolve_value "LLM_UBATCH_SIZE" "GLM_UBATCH_SIZE" "256")
LLM_GPU_LAYERS=$(resolve_value "LLM_GPU_LAYERS" "GLM_GPU_LAYERS" "99")
LLM_REASONING_BUDGET=$(resolve_value "LLM_REASONING_BUDGET" "GLM_REASONING_BUDGET" "0")
LLM_CHAT_TEMPLATE_KWARGS=$(resolve_value "LLM_CHAT_TEMPLATE_KWARGS" "GLM_CHAT_TEMPLATE_KWARGS" "")
LLM_ENABLE_JINJA=$(resolve_bool "$(resolve_value "LLM_ENABLE_JINJA" "" "true")")
LLM_NO_WARMUP=$(resolve_bool "$(resolve_value "LLM_NO_WARMUP" "" "true")")
LLM_EXTRA_ARGS=$(resolve_value "LLM_EXTRA_ARGS" "GLM_EXTRA_ARGS" "")

if [[ -z "$LLM_MODEL_PATH" ]]; then
  print -u2 -- "Missing LLM model path in $CONFIG_PATH"
  exit 1
fi

if [[ ! -f "$LLM_MODEL_PATH" ]]; then
  print -u2 -- "Missing model file: $LLM_MODEL_PATH"
  exit 1
fi

typeset -a extra_args command_args
extra_args=()
command_args=()

if [[ -n "$LLM_EXTRA_ARGS" ]]; then
  extra_args=(${(z)LLM_EXTRA_ARGS})
fi

command_args=(
  "$LLAMA_SERVER_BIN"
  -m "$LLM_MODEL_PATH"
  --host "$LLM_HOST"
  --port "$LLM_PORT"
  --alias "$LLM_ALIAS"
  --ctx-size "$LLM_CTX_SIZE"
  --parallel "$LLM_PARALLEL"
  --batch-size "$LLM_BATCH_SIZE"
  --ubatch-size "$LLM_UBATCH_SIZE"
  --gpu-layers "$LLM_GPU_LAYERS"
  --reasoning-budget "$LLM_REASONING_BUDGET"
)

if [[ -n "$LLM_CHAT_TEMPLATE_KWARGS" ]]; then
  command_args+=(--chat-template-kwargs "$LLM_CHAT_TEMPLATE_KWARGS")
fi

if [[ "$LLM_ENABLE_JINJA" == "true" ]]; then
  command_args+=(--jinja)
fi

if [[ "$LLM_NO_WARMUP" == "true" ]]; then
  command_args+=(--no-warmup)
fi

if (( ${#extra_args[@]} > 0 )); then
  command_args+=("${extra_args[@]}")
fi

print -r -- "Starting ${LLM_SERVICE_NAME} on ${LLM_HOST}:${LLM_PORT} with alias ${LLM_ALIAS}"

exec "${command_args[@]}"
