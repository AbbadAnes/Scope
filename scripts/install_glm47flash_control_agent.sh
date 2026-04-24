#!/bin/zsh

set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname "$0")" && pwd)
SOURCE_SERVICE_PATH="$SCRIPT_DIR/glm_control_service.py"
SOURCE_RUNNER_PATH="$SCRIPT_DIR/run_llm_server.sh"
LABEL=${GLM_CONTROL_LAUNCHD_LABEL:-com.scope.glm47flash-control}
LAUNCH_AGENTS_DIR="${HOME}/Library/LaunchAgents"
PLIST_PATH="${LAUNCH_AGENTS_DIR}/${LABEL}.plist"
APP_SUPPORT_DIR="${HOME}/Library/Application Support/Scope/glm-service"
INSTALLED_SERVICE_PATH="${APP_SUPPORT_DIR}/glm_control_service.py"
INSTALLED_RUNNER_PATH="${APP_SUPPORT_DIR}/run_llm_server.sh"
LOG_DIR="${HOME}/Library/Logs/Scope"
STDOUT_LOG="${LOG_DIR}/${LABEL}.log"
STDERR_LOG="${LOG_DIR}/${LABEL}.error.log"
GUI_DOMAIN="gui/$(id -u)"
PYTHON_BIN=${PYTHON_BIN:-$(command -v python3)}

if [[ ! -f "$SOURCE_SERVICE_PATH" ]]; then
  print -u2 -- "Missing control service source: $SOURCE_SERVICE_PATH"
  exit 1
fi

if [[ ! -f "$SOURCE_RUNNER_PATH" ]]; then
  print -u2 -- "Missing runtime runner source: $SOURCE_RUNNER_PATH"
  exit 1
fi

mkdir -p "$LAUNCH_AGENTS_DIR" "$APP_SUPPORT_DIR" "$LOG_DIR"
cp "$SOURCE_SERVICE_PATH" "$INSTALLED_SERVICE_PATH"
chmod +x "$INSTALLED_SERVICE_PATH"
cp "$SOURCE_RUNNER_PATH" "$INSTALLED_RUNNER_PATH"
chmod +x "$INSTALLED_RUNNER_PATH"

cat > "$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${PYTHON_BIN}</string>
    <string>${INSTALLED_SERVICE_PATH}</string>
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
launchctl bootstrap "$GUI_DOMAIN" "$PLIST_PATH"
launchctl enable "${GUI_DOMAIN}/${LABEL}"
launchctl kickstart -k "${GUI_DOMAIN}/${LABEL}"

print -r -- "Installed ${LABEL}"
print -r -- "Plist: ${PLIST_PATH}"
print -r -- "Service: ${INSTALLED_SERVICE_PATH}"
print -r -- "Runner: ${INSTALLED_RUNNER_PATH}"
print -r -- "Logs: ${STDOUT_LOG}"
