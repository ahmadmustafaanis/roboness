#!/usr/bin/env bash
# Start N sim servers, run the eval against the model server, stop the sims.
# Usage: SIMS=6 roboness/scripts/run_eval.sh --toolsets skill,primitive --seeds 5 --out roboness/results/x.json
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$(dirname "$0")/../.."
SIMS="${SIMS:-4}"
urls=()
pids=()
for i in $(seq 0 $((SIMS - 1))); do
	port=$((7000 + i))
	(cd roboness/sim && exec "$ROBONESS_HOME/venv-sim/bin/python" server.py --port "$port") >/dev/null 2>&1 &
	pids+=($!)
	urls+=("http://127.0.0.1:$port")
done
trap 'kill "${pids[@]}" 2>/dev/null || true' EXIT
for u in "${urls[@]}"; do
	until curl -s -o /dev/null -X POST "$u/check" 2>/dev/null; do sleep 0.5; done
done
node roboness/eval/run-eval.ts --sims "$(IFS=,; echo "${urls[*]}")" "$@"
