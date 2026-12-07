#!/usr/bin/env bash
# One-time setup: Node 22 (for the Pi harness), a vLLM venv (model server), a sim venv (PyBullet).
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$ROBONESS_HOME"

if [ ! -x node/bin/node ]; then
	ver=$(curl -fsSL https://nodejs.org/dist/index.json | python3 -c 'import json,sys; print(next(r["version"] for r in json.load(sys.stdin) if r["version"].startswith("v22.")))')
	echo "installing node $ver"
	curl -fsSL "https://nodejs.org/dist/$ver/node-$ver-linux-x64.tar.xz" | tar -xJ
	mv "node-$ver-linux-x64" node
fi
node --version

if [ ! -x venv-vllm/bin/vllm ]; then
	uv venv --python 3.12 venv-vllm
	VIRTUAL_ENV=venv-vllm uv pip install vllm
fi
venv-vllm/bin/vllm --version

if [ ! -x venv-sim/bin/python ] || ! venv-sim/bin/python -c 'import pybullet' 2>/dev/null; then
	uv venv --python 3.12 venv-sim
	VIRTUAL_ENV=venv-sim uv pip install pybullet numpy pillow imageio imageio-ffmpeg
fi
venv-sim/bin/python -c 'import pybullet, numpy; print("pybullet ok")'

# ALFWorld (text) benchmark: package and game data (~2.3 GB).
if [ ! -x venv-alf/bin/alfworld-download ]; then
	uv venv --python 3.12 venv-alf
	VIRTUAL_ENV=venv-alf uv pip install alfworld
fi
if [ ! -d alfworld-data/json_2.1.1 ]; then
	ALFWORLD_DATA="$ROBONESS_HOME/alfworld-data" venv-alf/bin/alfworld-download
fi
