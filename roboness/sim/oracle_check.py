"""Sanity check: run the scripted oracle on every task/seed. Every row should succeed, otherwise the task or the
sim is broken and agent scores would be meaningless."""

import argparse
import json
import sys

import tasks
from tabletop import Tabletop

ap = argparse.ArgumentParser()
ap.add_argument("--seeds", type=int, default=5)
ap.add_argument("--out")
args = ap.parse_args()

env = Tabletop()
rows = []
for name, t in tasks.TASKS.items():
	for seed in range(args.seeds):
		ep = tasks.setup(env, name, seed)
		before = tasks.check(env, ep)
		ep = tasks.setup(env, name, seed)
		t.oracle(env, ep["ctx"])
		ok = tasks.check(env, ep)
		rows.append({"task": name, "seed": seed, "oracle_success": ok, "solved_at_start": before})
		print(f"{name:16s} seed={seed} oracle={'ok' if ok else 'FAIL'} trivially_solved={before}", flush=True)
ok = sum(r["oracle_success"] for r in rows)
print(f"oracle: {ok}/{len(rows)}")
if args.out:
	json.dump(rows, open(args.out, "w"), indent=1)
sys.exit(0 if ok == len(rows) and not any(r["solved_at_start"] for r in rows) else 1)
