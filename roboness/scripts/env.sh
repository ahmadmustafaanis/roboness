# Shared environment for Roboness runs on a GPU box.
# Everything heavy lives under $ROBONESS_HOME so a full root disk does not matter.
export ROBONESS_HOME="${ROBONESS_HOME:-/mnt/scratch/roboness}"
export UV_CACHE_DIR="$ROBONESS_HOME/cache/uv"
export UV_PYTHON_INSTALL_DIR="$ROBONESS_HOME/python"
export TMPDIR="$ROBONESS_HOME/tmp"
export npm_config_cache="$ROBONESS_HOME/cache/npm"
export VLLM_CACHE_ROOT="$ROBONESS_HOME/cache/vllm"
export TRITON_CACHE_DIR="$ROBONESS_HOME/cache/triton"
export TORCHINDUCTOR_CACHE_DIR="$ROBONESS_HOME/cache/inductor"
export HF_HOME="${HF_HOME:-$HOME/.cache/huggingface}"
export PATH="$ROBONESS_HOME/node/bin:$HOME/.local/bin:$PATH"
mkdir -p "$ROBONESS_HOME"/{cache,tmp,logs}
