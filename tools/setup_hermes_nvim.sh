#!/usr/bin/env bash
set -euo pipefail

CONFIG_DIR="${HOME}/.config/nvim"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --config-dir)
      [ "$#" -ge 2 ] || { echo "ERROR: --config-dir needs a value" >&2; exit 2; }
      CONFIG_DIR="$2"
      shift 2
      ;;
    *)
      echo "ERROR: unknown option: $1" >&2
      echo "usage: setup_hermes_nvim.sh [--config-dir PATH]" >&2
      exit 2
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
WORLD_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
GLUE="${WORLD_ROOT}/core-acp/clients/hermes.lua"

if ! command -v nvim >/dev/null 2>&1; then
  echo "ERROR: nvim not found in PATH; install Neovim first."
  exit 1
fi
if [ ! -f "${GLUE}" ]; then
  echo "ERROR: CORE ACP glue not found at: ${GLUE}"
  exit 1
fi

PLUGINS_DIR="${CONFIG_DIR}/lua/plugins"
if [ -d "${PLUGINS_DIR}" ]; then
  mkdir -p "${PLUGINS_DIR}"
  cat > "${PLUGINS_DIR}/worldai-core.lua" <<LUA
return {
  {
    "Ruddickmg/hermes.nvim",
    config = function()
      local glue = dofile("${GLUE}")
      glue.setup({ root = "${WORLD_ROOT}", auto_connect = true })
    end,
  },
}
LUA
  echo "Wrote ${PLUGINS_DIR}/worldai-core.lua (lazy.nvim spec)"
else
  echo "No lazy-style plugins directory at: ${PLUGINS_DIR}"
  echo
  echo "Register hermes.nvim with your plugin manager, then load the glue:"
  echo
  echo "  use \"Ruddickmg/hermes.nvim\""
  echo
  echo "  local glue = dofile(\"${GLUE}\")"
  echo "  glue.setup({ root = \"${WORLD_ROOT}\" })"
fi

echo
echo "Next steps inside Neovim:"
echo "  :CoreOpen     open the CORE chat buffer"
echo "  :CoreConnect  spawn the CORE ACP adapter"
echo "  :CorePrompt <message>"
echo
echo "Optional brain (if Ollama is running): start the adapter with"
echo "  CORE_LLM_BRAIN=1 CORE_OLLAMA_MODEL=<model> — see docs/CORE_ACP_v0.1.md"
