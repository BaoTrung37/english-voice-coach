#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"
FRONTEND_DIR="$SCRIPT_DIR/frontend"
DEFAULT_LLM_MODEL="qwen2.5:14b"

echo "==> Checking Homebrew dependencies..."
if ! command -v brew >/dev/null 2>&1; then
  echo "Error: Homebrew is required. Install from https://brew.sh and re-run setup.sh."
  exit 1
fi

for pkg in python@3.12 ffmpeg ollama; do
  if ! brew list --formula "$pkg" >/dev/null 2>&1; then
    echo "==> Installing $pkg via Homebrew..."
    brew install "$pkg"
  else
    echo "    $pkg is already installed."
  fi
done

PYTHON_BIN=""
if command -v python3.12 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3.12)"
elif [ -x "$(brew --prefix python@3.12)/bin/python3.12" ]; then
  PYTHON_BIN="$(brew --prefix python@3.12)/bin/python3.12"
else
  echo "Error: python3.12 executable not found after installation."
  exit 1
fi

echo "==> Creating Python 3.12 virtualenv at $BACKEND_DIR/.venv..."
if [ ! -d "$BACKEND_DIR/.venv" ]; then
  "$PYTHON_BIN" -m venv "$BACKEND_DIR/.venv"
fi

echo "==> Installing Python backend dependencies..."
if command -v uv >/dev/null 2>&1; then
  uv pip install --python "$BACKEND_DIR/.venv/bin/python" -r "$BACKEND_DIR/requirements.txt"
else
  if ! "$BACKEND_DIR/.venv/bin/python" -m pip --version >/dev/null 2>&1; then
    "$BACKEND_DIR/.venv/bin/python" -m ensurepip --upgrade
  fi
  "$BACKEND_DIR/.venv/bin/python" -m pip install --upgrade pip
  "$BACKEND_DIR/.venv/bin/pip" install -r "$BACKEND_DIR/requirements.txt"
fi

if [ -f "$FRONTEND_DIR/package.json" ]; then
  echo "==> Installing Frontend npm dependencies..."
  (cd "$FRONTEND_DIR" && npm install)
else
  echo "==> Skipping npm install (frontend/package.json not found yet)."
fi

echo "==> Checking Ollama service and model ($DEFAULT_LLM_MODEL)..."
if curl -sf "http://localhost:11434/api/tags" >/dev/null 2>&1; then
  if curl -sf "http://localhost:11434/api/tags" | grep -q "\"$DEFAULT_LLM_MODEL\""; then
    echo "    Model $DEFAULT_LLM_MODEL is already available in Ollama."
  else
    echo "==> Pulling $DEFAULT_LLM_MODEL via Ollama..."
    ollama pull "$DEFAULT_LLM_MODEL"
  fi
else
  echo ""
  echo "WARNING: Ollama does not appear to be running at http://localhost:11434."
  echo "Before evaluating speech, start Ollama and pull the default model:"
  echo "  ollama serve"
  echo "  ollama pull $DEFAULT_LLM_MODEL"
fi

KOKORO_DIR="$SCRIPT_DIR/data/models/kokoro"
KOKORO_MODEL="$KOKORO_DIR/kokoro-v1.0.onnx"
KOKORO_VOICES="$KOKORO_DIR/voices-v1.0.bin"
KOKORO_BASE_URL="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

echo "==> Checking Kokoro TTS model files..."
mkdir -p "$KOKORO_DIR"
if [ ! -f "$KOKORO_MODEL" ] || [ ! -f "$KOKORO_VOICES" ]; then
  echo "==> Downloading Kokoro TTS models to $KOKORO_DIR..."
  if curl -fL --retry 2 -o "$KOKORO_MODEL.tmp" "$KOKORO_BASE_URL/kokoro-v1.0.onnx" \
    && curl -fL --retry 2 -o "$KOKORO_VOICES.tmp" "$KOKORO_BASE_URL/voices-v1.0.bin"; then
    mv "$KOKORO_MODEL.tmp" "$KOKORO_MODEL"
    mv "$KOKORO_VOICES.tmp" "$KOKORO_VOICES"
    echo "    Kokoro TTS models downloaded."
  else
    rm -f "$KOKORO_MODEL.tmp" "$KOKORO_VOICES.tmp"
    echo "WARNING: Failed to download Kokoro TTS models. Shadowing text-to-speech will fall back to macOS 'say'."
  fi
else
  echo "    Kokoro TTS models already present."
fi

echo ""
echo "Setup complete! Run ./start.sh to start Voice Evaluator."
