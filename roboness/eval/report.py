"""Render eval result JSONs as a markdown table: python3 roboness/eval/report.py roboness/results/*.json"""

import json
import sys
from collections import defaultdict

runs, oracle = [], None
for path in sys.argv[1:]:
	data = json.load(open(path))
	if isinstance(data, list):  # oracle_check output
		oracle = data
	else:
		runs.append(data)

cols = []  # (label, results)
for run in sorted(runs, key=lambda r: r["thinking"]):
	by_set = defaultdict(list)
	for r in run["results"]:
		by_set[r["toolset"]].append(r)
	for toolset in ("skill", "primitive"):
		if by_set[toolset]:
			cols.append((f"{toolset}, thinking {run['thinking']}", by_set[toolset]))

tasks = list(dict.fromkeys(r["task"] for _, rs in cols for r in rs))
head = ["task"] + (["oracle"] if oracle else []) + [c for c, _ in cols]
lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]


def frac(rows):
	return f"{sum(r['success'] for r in rows)}/{len(rows)}"


for t in tasks:
	row = [f"`{t}`"]
	if oracle:
		row.append(frac([{"success": o["oracle_success"]} for o in oracle if o["task"] == t]))
	row += [frac([r for r in rs if r["task"] == t]) for _, rs in cols]
	lines.append("| " + " | ".join(row) + " |")
total = ["**total**"]
if oracle:
	total.append(f"**{frac([{'success': o['oracle_success']} for o in oracle])}**")
for _, rs in cols:
	total.append(f"**{frac(rs)} ({100 * sum(r['success'] for r in rs) / len(rs):.0f}%)**")
lines.append("| " + " | ".join(total) + " |")
for label, key, fmt in (
	("mean tool calls", "toolCalls", "{:.1f}"),
	("mean seconds / episode", "seconds", "{:.0f}"),
	("mean output tokens", "outputTokens", "{:.0f}"),
):
	row = [label] + ([""] if oracle else []) + [fmt.format(sum(r[key] for r in rs) / len(rs)) for _, rs in cols]
	lines.append("| " + " | ".join(row) + " |")
stops = ["stopped by limit"] + ([""] if oracle else [])
for _, rs in cols:
	stops.append(str(sum(r["stopReason"] != "finished" for r in rs)))
lines.append("| " + " | ".join(stops) + " |")
print("\n".join(lines))
