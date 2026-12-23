#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_SRC="${REPO_ROOT}/antigravity_plugin/antigravity-companion-bridge"
PLUGIN_DEST_DIR="${HOME}/.gemini/config/plugins"
PLUGIN_DEST="${PLUGIN_DEST_DIR}/antigravity-companion-bridge"

chmod +x "${PLUGIN_SRC}/companion_hook.py"
mkdir -p "${PLUGIN_DEST_DIR}"

if [[ -L "${PLUGIN_DEST}" || -e "${PLUGIN_DEST}" ]]; then
  rm -rf "${PLUGIN_DEST}"
fi

ln -s "${PLUGIN_SRC}" "${PLUGIN_DEST}"
echo "Linked ${PLUGIN_DEST} -> ${PLUGIN_SRC}"

if command -v agy >/dev/null 2>&1; then
  echo "Validating plugin with agy plugin validate --strict..."
  agy plugin validate --strict "${PLUGIN_DEST}"
else
  echo "Warning: 'agy' CLI not found on PATH; skipped validation." >&2
fi
