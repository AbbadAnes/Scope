#!/bin/zsh

set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname "$0")" && pwd)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/.." && pwd)
SOURCE_CONFIG_PATH=${GLM_CONFIG_PATH:-"$REPO_ROOT/tmp/glm47flash.launchd.env"}
SOURCE_RUNNER_PATH="$SCRIPT_DIR/run_glm47flash_server.sh"
LABEL=${GLM_LAUNCHD_LABEL:-com.scope.glm47flash}
LAUNCH_AGENTS_DIR="${HOME}/Library/LaunchAgents"
PLIST_PATH="${LAUNCH_AGENTS_DIR}/${LABEL}.plist"
APP_SUPPORT_DIR="${HOME}/Library/Application Support/Scope/glm-service"
MODELS_DIR="${HOME}/Library/Application Support/Scope/models"
INSTALLED_RUNNER_PATH="${APP_SUPPORT_DIR}/run_glm47flash_server.sh"
INSTALLED_CONFIG_PATH="${APP_SUPPORT_DIR}/glm47flash.launchd.env"
LOG_DIR="${HOME}/Library/Logs/Scope"
STDOUT_LOG="${LOG_DIR}/${LABEL}.log"
STDERR_LOG="${LOG_DIR}/${LABEL}.error.log"
GUI_DOMAIN="gui/$(id -u)"

if [[ ! -f "$SOURCE_CONFIG_PATH" ]]; then
  print -u2 -- "Missing config file: $SOURCE_CONFIG_PATH"
  exit 1
fi

if [[ ! -x "$SOURCE_RUNNER_PATH" ]]; then
  chmod +x "$SOURCE_RUNNER_PATH"
fi

source "$SOURCE_CONFIG_PATH"

: "${LLAMA_SERVER_BIN:=/opt/homebrew/bin/llama-server}"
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

mkdir -p "$LAUNCH_AGENTS_DIR" "$APP_SUPPORT_DIR" "$MODELS_DIR" "$LOG_DIR"

if [[ -n "${GLM_MODEL_PATH:-}" ]]; then
  case "$GLM_MODEL_PATH" in
    "$HOME/Documents"/*|"$HOME/Desktop"/*|"$HOME/Downloads"/*)
      relocated_model_path="${MODELS_DIR}/$(basename "$GLM_MODEL_PATH")"
      if [[ "$GLM_MODEL_PATH" != "$relocated_model_path" ]]; then
        if [[ ! -f "$relocated_model_path" ]]; then
          mv "$GLM_MODEL_PATH" "$relocated_model_path"
        fi
        GLM_MODEL_PATH="$relocated_model_path"
      fi
      ;;
  esac
fi

cp "$SOURCE_RUNNER_PATH" "$INSTALLED_RUNNER_PATH"
chmod +x "$INSTALLED_RUNNER_PATH"

cat > "$INSTALLED_CONFIG_PATH" <<EOF
LLAMA_SERVER_BIN='${LLAMA_SERVER_BIN}'
GLM_MODEL_PATH='${GLM_MODEL_PATH}'
GLM_HOST='${GLM_HOST}'
GLM_PORT='${GLM_PORT}'
GLM_ALIAS='${GLM_ALIAS}'
GLM_CTX_SIZE='${GLM_CTX_SIZE}'
GLM_PARALLEL='${GLM_PARALLEL}'
GLM_BATCH_SIZE='${GLM_BATCH_SIZE}'
GLM_UBATCH_SIZE='${GLM_UBATCH_SIZE}'
GLM_GPU_LAYERS='${GLM_GPU_LAYERS}'
GLM_REASONING_BUDGET='${GLM_REASONING_BUDGET}'
GLM_CHAT_TEMPLATE_KWARGS='${GLM_CHAT_TEMPLATE_KWARGS}'
EOF

cat > "$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/zsh</string>
    <string>${INSTALLED_RUNNER_PATH}</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${APP_SUPPORT_DIR}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ProcessType</key>
  <string>Background</string>
  <key>StandardOutPath</key>
  <string>${STDOUT_LOG}</string>
  <key>StandardErrorPath</key>
  <string>${STDERR_LOG}</string>
</dict>
</plist>
EOF

launchctl bootout "${GUI_DOMAIN}/${LABEL}" >/dev/null 2>&1 || true

existing_pids=$(lsof -tiTCP:"${GLM_PORT:-11435}" -sTCP:LISTEN 2>/dev/null || true)
if [[ -n "$existing_pids" ]]; then
  for pid in ${(f)existing_pids}; do
    command_line=$(ps -p "$pid" -o command= 2>/dev/null || true)
    if [[ "$command_line" == *"llama-server"* ]]; then
      kill "$pid" >/dev/null 2>&1 || true
    fi
  done
  sleep 1
fi

launchctl bootstrap "$GUI_DOMAIN" "$PLIST_PATH"
launchctl enable "${GUI_DOMAIN}/${LABEL}"
launchctl kickstart -k "${GUI_DOMAIN}/${LABEL}"

if [[ -x "${SCRIPT_DIR}/install_glm47flash_control_agent.sh" ]]; then
  "${SCRIPT_DIR}/install_glm47flash_control_agent.sh"
fi

print -r -- "Installed ${LABEL}"
print -r -- "Plist: ${PLIST_PATH}"
print -r -- "Runner: ${INSTALLED_RUNNER_PATH}"
print -r -- "Config: ${INSTALLED_CONFIG_PATH}"
print -r -- "Logs: ${STDOUT_LOG}"
