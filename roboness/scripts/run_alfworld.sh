#!/usr/bin/env bash
# Start N ALFWorld game servers, run the benchmark against the model server, stop the servers.
# Usage: ENVS=8 roboness/scripts/run_alfworld.sh --split valid_unseen --thinking off --out roboness/results/x.json
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/../.."
export ALFWORLD_DATA="${ALFWORLD_DATA:-$ROBONESS_HOME/alfworld-data}"
ENVS="${ENVS:-8}"
urls=()
pids=()
for i in $(seq 0 $((ENVS - 1))); do
	port=$((7100 + i))
	(cd roboness/bench/alfworld && exec "$ROBONESS_HOME/venv-alf/bin/python" server.py --port "$port") >/dev/null 2>&1 &
	pids+=($!)
	urls+=("http://127.0.0.1:$port")
done
trap 'kill "${pids[@]}" 2>/dev/null || true' EXIT
for u in "${urls[@]}"; do
	until curl -s -o /dev/null -X POST "$u/check" 2>/dev/null; do sleep 0.5; done
done
node roboness/bench/alfworld/run.ts --envs "$(IFS=,; echo "${urls[*]}")" "$@"
