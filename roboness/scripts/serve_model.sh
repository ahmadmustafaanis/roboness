#!/usr/bin/env bash
# Serve an open-weight model with an OpenAI-compatible API for the Roboness loop (see roboness/eval/models.json).
set -euo pipefail
source "$(dirname "$0")/env.sh"
MODEL="${MODEL:-Qwen/Qwen3-8B}"
PORT="${PORT:-8000}"
exec "$ROBONESS_HOME/venv-vllm/bin/vllm" serve "$MODEL" \
	--port "$PORT" \
	--served-model-name "$(basename "$MODEL")" \
	--max-model-len 32768 \
	--gpu-memory-utilization 0.85 \
	--enable-auto-tool-choice --tool-call-parser hermes \
	--reasoning-parser qwen3
