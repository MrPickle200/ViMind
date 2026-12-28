#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

PYTHON_BIN="${PYTHON_BIN:-/home/daoviet/venvs/vimind/bin/python3}"
LLAMA_SERVER_BIN="${LLAMA_SERVER_BIN:-${HOME}/tools/llama.cpp/build/bin/llama-server}"
GGUF_MODEL_PATH="${GGUF_MODEL_PATH:-${HOME}/models/vimind-176m-f16.gguf}"
CHAT_TEMPLATE_FILE="${CHAT_TEMPLATE_FILE:-}"
LLAMA_HOST="${LLAMA_HOST:-127.0.0.1}"
LLAMA_PORT="${LLAMA_PORT:-8000}"
WEB_HOST="${WEB_HOST:-127.0.0.1}"
WEB_PORT="${WEB_PORT:-8080}"
MODEL_ALIAS="${VIMIND_INFERENCE_MODEL:-vimind-176m}"
CTX_SIZE="${LLAMA_CTX_SIZE:-1024}"

VIMIND_INFERENCE_API_KEY="${VIMIND_INFERENCE_API_KEY:-vimind-local-key}"
VIMIND_ADMIN_TOKEN="${VIMIND_ADMIN_TOKEN:-vimind-local-admin}"

if [[ ! -x "${LLAMA_SERVER_BIN}" ]]; then
  echo "Missing llama-server binary: ${LLAMA_SERVER_BIN}" >&2
  exit 1
fi
if [[ ! -f "${GGUF_MODEL_PATH}" ]]; then
  echo "Missing GGUF model file: ${GGUF_MODEL_PATH}" >&2
  exit 1
fi

LLAMA_ARGS=(
  -m "${GGUF_MODEL_PATH}"
  -c "${CTX_SIZE}"
  --host "${LLAMA_HOST}"
  --port "${LLAMA_PORT}"
  --alias "${MODEL_ALIAS}"
  --api-key "${VIMIND_INFERENCE_API_KEY}"
)
if [[ -n "${CHAT_TEMPLATE_FILE}" ]]; then
  LLAMA_ARGS+=(--chat-template-file "${CHAT_TEMPLATE_FILE}")
fi

LLAMA_PID=""
cleanup() {
  if [[ -n "${LLAMA_PID}" ]] && kill -0 "${LLAMA_PID}" 2>/dev/null; then
    kill "${LLAMA_PID}" 2>/dev/null || true
    wait "${LLAMA_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "Starting llama-server on http://${LLAMA_HOST}:${LLAMA_PORT} ..."
"${LLAMA_SERVER_BIN}" "${LLAMA_ARGS[@]}" &
LLAMA_PID=$!

for _ in $(seq 1 60); do
  if ! kill -0 "${LLAMA_PID}" 2>/dev/null; then
    echo "llama-server exited early." >&2
    exit 1
  fi
  if curl -sf -H "Authorization: Bearer ${VIMIND_INFERENCE_API_KEY}" "http://${LLAMA_HOST}:${LLAMA_PORT}/v1/models" >/dev/null; then
    break
  fi
  sleep 0.5
done

echo "Starting ViMind Web Chat on http://${WEB_HOST}:${WEB_PORT} (backend=llama) ..."
export HOST="${WEB_HOST}"
export PORT="${WEB_PORT}"
export VIMIND_BACKEND="llama"
export VIMIND_INFERENCE_URL="http://${LLAMA_HOST}:${LLAMA_PORT}/v1"
export VIMIND_INFERENCE_API_KEY
export VIMIND_INFERENCE_MODEL="${MODEL_ALIAS}"
export VIMIND_INFERENCE_API_TYPE="${VIMIND_INFERENCE_API_TYPE:-chat}"
export VIMIND_ALLOW_PRIVATE_INFERENCE_URL="1"
export VIMIND_ALLOW_UI_CONFIG="1"
export VIMIND_ADMIN_TOKEN

cd "${REPO_ROOT}"
exec "${PYTHON_BIN}" web/server.py
