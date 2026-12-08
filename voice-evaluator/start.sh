#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"
FRONTEND_DIR="$SCRIPT_DIR/frontend"
UVICORN_BIN="$BACKEND_DIR/.venv/bin/uvicorn"

if [ ! -x "$UVICORN_BIN" ]; then
  echo "Error: Backend virtualenv not found at $BACKEND_DIR/.venv."
  echo "Please run ./setup.sh first."
  exit 1
fi

if ! curl -sf "http://localhost:11434/api/tags" >/dev/null 2>&1; then
  echo "WARNING: Ollama is not reachable at http://localhost:11434."
  echo "         Speech transcription will work, but LLM grading requires Ollama."
  echo "         Start it with: ollama serve"
fi

BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  echo ""
  echo "==> Shutting down Voice Evaluator..."
  if [ -n "$FRONTEND_PID" ] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
  fi
  wait 2>/dev/null || true
}

trap cleanup INT TERM EXIT

echo "==> Starting FastAPI backend on http://127.0.0.1:8000..."
(
  cd "$BACKEND_DIR"
  PATH="$BACKEND_DIR/.venv/bin:$PATH" exec "$UVICORN_BIN" app.main:app --host 127.0.0.1 --port 8000
) &
BACKEND_PID=$!

echo "==> Starting Vite frontend on http://localhost:5173..."
(
  cd "$FRONTEND_DIR"
  exec npm run dev
) &
FRONTEND_PID=$!

echo "==> Voice Evaluator is running:"
echo "    Frontend: http://localhost:5173"
echo "    Backend:  http://127.0.0.1:8000"
echo "    Press Ctrl+C to stop."

wait "$BACKEND_PID" "$FRONTEND_PID"
