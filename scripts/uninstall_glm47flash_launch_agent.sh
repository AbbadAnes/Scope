#!/bin/zsh

set -euo pipefail

LABEL=${GLM_LAUNCHD_LABEL:-com.scope.glm47flash}
PLIST_PATH="${HOME}/Library/LaunchAgents/${LABEL}.plist"
APP_SUPPORT_DIR="${HOME}/Library/Application Support/Scope/glm-service"
GUI_DOMAIN="gui/$(id -u)"

launchctl bootout "${GUI_DOMAIN}/${LABEL}" >/dev/null 2>&1 || true
rm -f "$PLIST_PATH"
rm -f "${APP_SUPPORT_DIR}/run_glm47flash_server.sh" "${APP_SUPPORT_DIR}/glm47flash.launchd.env"

print -r -- "Removed ${LABEL}"
print -r -- "Deleted ${PLIST_PATH}"
