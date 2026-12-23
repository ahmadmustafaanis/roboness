"""Repo map: a radial mind map of the repository, with import links between files and packages.

Writes docs/repo-map.svg (static, shown in the README) and refreshes the data line in docs/repo-map.html
(interactive: pan, zoom, open branches, search). Run from anywhere: python3 scripts/repo-map.py
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = [f for f in subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True).stdout.split("\n") if f]

# One line per file or folder of the harness, in the project's own words.
DESC = {
	"root": "An agent harness for robotics, built on Pi's model layer (pi-ai).",
	"roboness": "The robotics harness: agent loop, envs, benchmarks and evals. New work goes here.",
	"roboness/harness": "The agent loop and what it plugs into: memory, envs, model lookup, tools per env.",
	"roboness/harness/loop.ts": "One episode: input, reason + tool call, action, observe the new state, store a keyframe. Stops when the model confirms it is done, when it is stuck repeating one action, or at an action cap or timeout.",
	"roboness/harness/memory.ts": "Keyframe memory (action, result, state after it) and its rendering into the model input. Each model call is stateless; memory carries the history.",
	"roboness/harness/env.ts": "The Env interface (tools, observe, act) and the HTTP client for the Python env servers, plus a worker pool.",
	"roboness/harness/model.ts": "Model lookup: local OpenAI-compatible servers from models.json, anything else from pi-ai's built-in providers.",
	"roboness/harness/tabletop.ts": "Tabletop tools and system prompts. skill: pick, place. primitive: move_to, open_gripper, close_gripper. Both can add run_python.",
	"roboness/harness/alfworld.ts": "ALFWorld's one tool, act(command), and its system prompt.",
	"roboness/sim": "PyBullet tabletop with a Franka Panda, 4 cm colored blocks and colored target zones.",
	"roboness/sim/tabletop.py": "The PyBullet scene. Suction-style grasp: closing the gripper attaches a block within 3 cm, so the eval tests planning, not contact physics.",
	"roboness/sim/tasks.py": "Six seeded tasks (lift, place_in_zone, stack_two, stack_three, sort_by_color, nearest_to_zone) with a physics success check and a scripted oracle.",
	"roboness/sim/server.py": "JSON-over-HTTP server around one Tabletop: /reset, /observe, /call, /check.",
	"roboness/sim/codetools.py": "Runs the Python the agent writes: base tools as functions, definitions kept for the episode, limits on what it can reach.",
	"roboness/sim/oracle_check.py": "Runs the oracle on every task and seed. Every row must succeed, or agent scores mean nothing.",
	"roboness/bench": "Standard benchmarks run on the Roboness loop.",
	"roboness/bench/alfworld": "ALFWorld (text): household tasks, valid_unseen split of 134 games.",
	"roboness/bench/alfworld/games.py": "Game loading with ALFWorld's own split filters, so valid_unseen yields the published 134 games.",
	"roboness/bench/alfworld/server.py": "JSON-over-HTTP server around one ALFWorld game: /reset, /observe, /call, /check.",
	"roboness/bench/alfworld/run.ts": "Runs every game of a split on the loop. Success is the game's own won flag.",
	"roboness/eval": "Tabletop eval runner, model config and report.",
	"roboness/eval/run-eval.ts": "Tabletop eval: episodes spread across sim servers, success read from sim state.",
	"roboness/eval/models.json": "Local model servers: vLLM serving Qwen3-8B with Qwen's thinking format.",
	"roboness/eval/report.py": "Renders result JSONs as a markdown table.",
	"roboness/demo": "Demo video of a recorded episode.",
	"roboness/demo/make_demo.py": "Replays a recorded episode in PyBullet with rendering on and draws the model's thinking beside it. Refuses to write if the replay differs.",
	"roboness/demo/media": "The demo as GIF and MP4.",
	"roboness/scripts": "GPU-box scripts: setup, model server, eval and benchmark runners.",
	"roboness/scripts/setup.sh": "One-time setup: Node 22, vLLM, PyBullet and ALFWorld venvs.",
	"roboness/scripts/serve_model.sh": "Serves Qwen3-8B with vLLM on :8000.",
	"roboness/scripts/run_eval.sh": "Starts N sim servers, runs the tabletop eval, stops them.",
	"roboness/scripts/run_alfworld.sh": "Starts N ALFWorld servers, runs the benchmark, stops them.",
	"roboness/scripts/env.sh": "Shared environment: everything heavy lives under $ROBONESS_HOME.",
	"roboness/results": "Raw results, with every episode's turns and keyframes.",
	"packages": "Pi's model layer, kept from earendil-works/pi. Changed only when the harness needs it.",
	"tooling": "Build and check config, CI, docs and agent rules.",
	"scripts/package-files.mjs": "Cross-platform file operations for the package build scripts.",
	"scripts/repo-map.py": "Generates this map.",
	"docs/harness-research.md": "Research notes: which agent harness to build Roboness on.",
	"AGENTS.md": "Development rules for agents working in this repo.",
	".github/workflows/ci.yml": "CI: install, build and check on every push to main.",
	".claude/settings.json": "Claude Code project settings: no AI attribution in commits or PRs.",
	"tsconfig.json": "TypeScript config for the harness and the kept packages.",
	"biome.json": "Lint and format config.",
}
# The harness talks to the Python env servers over HTTP, which no import shows.
HTTP = [
	("roboness/harness/env.ts", "roboness/sim/server.py"),
	("roboness/harness/env.ts", "roboness/bench/alfworld/server.py"),
]
TOOLING = ["scripts/package-files.mjs", "scripts/repo-map.py", "docs/harness-research.md", "AGENTS.md",
	".github/workflows/ci.yml", ".claude/settings.json", "tsconfig.json", "biome.json"]
PKG_NAMES = {"@earendil-works/pi-ai": "packages/ai", "@earendil-works/pi-schema": "packages/schema",
	"@earendil-works/pi-telemetry": "packages/telemetry"}


def count_lines(path: str) -> int:
	try:
		with open(os.path.join(ROOT, path), errors="ignore") as h:
			return sum(1 for _ in h)
	except OSError:
		return 0


def build() -> dict:
	"""Nodes (a tree under root) and links (imports between nodes)."""
	nodes, ids = [], set()

	def add(id: str, label: str, parent: str | None, branch: str, **kw) -> None:
		nodes.append({"id": id, "label": label, "parent": parent, "branch": branch, "desc": DESC.get(id, ""), **kw})
		ids.add(id)

	add("root", "Roboness", None, "root")
	add("roboness", "roboness/", "root", "robo", path="roboness")
	robo = [f for f in FILES if f.startswith("roboness/") and not f.endswith(".gitignore")]
	for f in robo:
		parts = f.split("/")
		for i in range(1, len(parts) - 1):
			d = "/".join(parts[: i + 1])
			if d not in ids:
				add(d, parts[i] + "/", "/".join(parts[:i]), "robo", path=d)
		if parts[-2] in ("results", "media"):
			continue
		add(f, parts[-1], "/".join(parts[:-1]), "robo", path=f, lines=count_lines(f))
	for d in ("roboness/results", "roboness/demo/media"):
		next(n for n in nodes if n["id"] == d)["files"] = sum(1 for f in robo if f.startswith(d + "/"))

	add("packages", "packages/", "root", "pkg", path="packages")
	links = []
	for name in ("ai", "schema", "telemetry"):
		pid = f"packages/{name}"
		pkg = json.load(open(os.path.join(ROOT, pid, "package.json")))
		fs = [f for f in FILES if f.startswith(pid + "/")]
		ts = [f for f in fs if re.search(r"\.(ts|mts)$", f)]
		add(pid, name, "packages", "pkg", desc=pkg.get("description", ""), path=pid, npm=pkg["name"],
			version=pkg.get("version"), files=len(fs), ts=len(ts), tests=sum(1 for f in fs if "/test/" in f),
			loc=sum(count_lines(f) for f in ts),
			ext=[d for d in pkg.get("dependencies", {}) if d not in PKG_NAMES][:12])
		for d in pkg.get("dependencies", {}):
			if d in PKG_NAMES:
				links.append([pid, PKG_NAMES[d], "dep"])
		sub = Counter()
		for f in fs:
			rel = f[len(pid) + 1 :].split("/")
			if len(rel) > 1:
				sub[f"src/{rel[1]}" if rel[0] == "src" and len(rel) > 2 else rel[0]] += 1
		for s, n in [s for s in sub.most_common() if not s[0].startswith("THIRD_PARTY")][:8]:
			add(f"{pid}/{s}", s + "/", pid, "pkg", path=f"{pid}/{s}", files=n)

	add("tooling", "repo tooling", "root", "tool")
	for f in (f for f in TOOLING if f in FILES):
		add(f, f.split("/")[-1], "tooling", "tool", path=f, lines=count_lines(f))

	for f in robo:
		src = open(os.path.join(ROOT, f), errors="ignore").read() if f.endswith((".ts", ".py")) else ""
		if f.endswith(".ts"):
			for spec in re.findall(r'from\s+"([^"]+)"', src):
				if spec.startswith("."):
					t = os.path.normpath(os.path.join(os.path.dirname(f), spec))
				else:
					t = next((v for k, v in PKG_NAMES.items() if spec == k or spec.startswith(k + "/")), None)
				if t in ids:
					links.append([f, t, "dep"])
			if "models.json" in src and "roboness/eval/models.json" in ids and f.endswith("run-eval.ts"):
				links.append([f, "roboness/eval/models.json", "dep"])
		elif f.endswith(".py"):
			# A module resolves in the file's own folder or in a folder it puts on sys.path ("..", "sim").
			dirs = [os.path.dirname(f)] + [os.path.normpath(os.path.join(os.path.dirname(f), *p))
				for p in (re.findall(r'"([^"]+)"', a) for a in re.findall(r"sys\.path\.insert\(0, os\.path\.join\((.*)\)\)", src))]
			for mod in re.findall(r"^(?:import|from)\s+(\w+)", src, re.M):
				hits = [g for g in robo if g in (f"{d}/{mod}.py" for d in dirs) and g != f]
				if len(hits) == 1:
					links.append([f, hits[0], "dep"])
	links += [[a, b, "http"] for a, b in HTTP]
	seen, out = set(), []
	for a, b, k in links:
		if (a, b) not in seen:
			seen.add((a, b))
			out.append([a, b, k])
	return {"nodes": nodes, "links": out, "build": ["telemetry", "schema", "ai"]}


COLOR = {"root": "#13242e", "robo": "#d6127e", "pkg": "#1d6b8a", "tool": "#66757c"}


def radius(n: dict, depth: int) -> float:
	if depth == 0:
		return 16
	if n.get("loc"):
		return 6 + math.sqrt(n["loc"]) / 26
	if depth == 1:
		return 11
	return 4 + min(7, math.sqrt(n.get("files") or (n.get("lines") or 20) / 20) * 0.7)


def svg(data: dict) -> str:
	"""A radial tree, every branch open: each leaf gets an equal angle, rings grow until the tightest slot is 22px."""
	by = {n["id"]: n for n in data["nodes"]}
	kids: dict[str, list] = {n["id"]: [] for n in data["nodes"]}
	for n in data["nodes"]:
		if n["parent"]:
			kids[n["parent"]].append(n)
	depth, leaves, ang, span = {}, {}, {}, {}

	def walk(n: dict, d: int) -> int:
		depth[n["id"]] = d
		leaves[n["id"]] = sum(walk(k, d + 1) for k in kids[n["id"]]) or 1
		return leaves[n["id"]]

	total = walk(by["root"], 0)

	def place(n: dict, a0: float) -> None:
		span[n["id"]] = leaves[n["id"]] / total * 2 * math.pi
		ang[n["id"]] = a0 + span[n["id"]] / 2
		a = a0
		for k in kids[n["id"]]:
			place(k, a)
			a += span[k["id"]]

	place(by["root"], -math.pi / 2)
	maxd = max(depth.values())
	rings = [0.0]
	for d in range(1, maxd + 1):
		tight = min(span[i] for i in depth if depth[i] == d)
		rings.append(max(rings[-1] + (150 if d == 1 else 135), 22 / tight))
	pos = {i: (math.cos(ang[i]) * rings[depth[i]], math.sin(ang[i]) * rings[depth[i]]) for i in depth}
	pos["root"] = (0.0, 0.0)

	# Folders get a flat label above the dot (a radial one would lie on their own child edges); files a radial one.
	marks, box = [], [0.0, 0.0, 0.0, 0.0]

	def grow(x: float, y: float) -> None:
		box[0], box[1], box[2], box[3] = min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)

	for n in data["nodes"]:
		i, d = n["id"], depth[n["id"]]
		x, y = pos[i]
		r = radius(n, d)
		label = n["label"].replace("&", "&amp;").replace("<", "&lt;")
		if kids[i] or d == 0:
			size, weight = (26, 800) if d == 0 else (20, 800) if d == 1 else (16, 700)
			w = 0.6 * size * len(n["label"])
			grow(x - w / 2, y - r - 8 - size)
			grow(x + w / 2, y + r)
			marks.append((n, x, y, r, f'x="{{x:.1f}}" y="{{yt:.1f}}" text-anchor="middle" font-size="{size}" font-weight="{weight}"', label, y - r - 7))
		else:
			left = math.cos(ang[i]) < 0
			rot = math.degrees(ang[i]) + (180 if left else 0)
			off = -(r + 6) if left else r + 6
			ext = r + 6 + 0.58 * 15 * len(n["label"])
			grow(x + math.cos(ang[i]) * ext, y + math.sin(ang[i]) * ext)
			marks.append((n, x, y, r, f'transform="translate({{x:.1f}},{{y:.1f}}) rotate({rot:.1f})" x="{off:.1f}" y="5" '
				f'text-anchor="{"end" if left else "start"}" font-size="15"', label, 0))
	pad, top = 40, 150
	W = int(box[2] - box[0] + 2 * pad)
	H = int(box[3] - box[1] + 2 * pad + top)
	cx, cy = pad - box[0], pad + top - box[1]
	P = lambda i: (cx + pos[i][0], cy + pos[i][1])
	out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
		'font-family="-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif">',
		'<style>text{paint-order:stroke;stroke:#fbfbf2;stroke-width:5px;stroke-linejoin:round;fill:#13242e}</style>',
		f'<rect width="{W}" height="{H}" rx="18" fill="#fbfbf2"/>']
	for r in rings[1:]:
		out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="none" stroke="#e4e1d2"/>')
	for n in data["nodes"]:
		if not n["parent"]:
			continue
		p, i = n["parent"], n["id"]
		m = (rings[depth[p]] + rings[depth[i]]) / 2
		a0 = ang[p] if depth[p] else ang[i]
		x0, y0 = P(p)
		x1, y1 = P(i)
		c1 = (cx + math.cos(a0) * m, cy + math.sin(a0) * m)
		c2 = (cx + math.cos(ang[i]) * m, cy + math.sin(ang[i]) * m)
		out.append(f'<path d="M{x0:.1f},{y0:.1f}C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {x1:.1f},{y1:.1f}" '
			f'fill="none" stroke="{COLOR[n["branch"]]}" stroke-width="1.6" opacity=".5"/>')
	for a, b, k in data["links"]:
		(xa, ya), (xb, yb) = P(a), P(b)
		qx, qy = cx + ((xa + xb) / 2 - cx) * 0.35, cy + ((ya + yb) / 2 - cy) * 0.35
		dash = "1 6" if k == "http" else "6 5"
		out.append(f'<path d="M{xa:.1f},{ya:.1f}Q{qx:.1f},{qy:.1f} {xb:.1f},{yb:.1f}" fill="none" stroke="#d6127e" '
			f'stroke-width="{2.6 if k == "http" else 1.5}" stroke-linecap="round" stroke-dasharray="{dash}" opacity=".55"/>')
	for n, x, y, r, _, _, _ in marks:
		out.append(f'<circle cx="{x + cx:.1f}" cy="{y + cy:.1f}" r="{r:.1f}" fill="{COLOR[n["branch"]]}" stroke="#fbfbf2" stroke-width="2"/>')
	for n, x, y, r, attrs, label, yt in marks:
		out.append(f"<text {attrs.format(x=x + cx, y=y + cy, yt=yt + cy)}>{label}</text>")
	out.append('<text x="36" y="62" font-size="34" font-weight="800">Roboness repo map</text>')
	legend = [("#d6127e", "roboness/: the robotics harness"), ("#1d6b8a", "packages/: Pi's model layer (pi-ai)"),
		("#66757c", "repo tooling")]
	x = 36
	for c, t in legend:
		out.append(f'<circle cx="{x + 8}" cy="100" r="8" fill="{c}"/><text x="{x + 24}" y="106" font-size="17">{t}</text>')
		x += 44 + int(0.55 * 17 * len(t))
	out.append(f'<path d="M36,132 H66" stroke="#d6127e" stroke-width="1.8" stroke-dasharray="6 5"/>'
		'<text x="76" y="138" font-size="17">imports</text>'
		'<path d="M176,132 H206" stroke="#d6127e" stroke-width="2.8" stroke-linecap="round" stroke-dasharray="1 6"/>'
		'<text x="216" y="138" font-size="17">HTTP to the Python env servers</text>'
		'<text x="520" y="138" font-size="17" fill="#5a6b73">Dot size: lines of code, or file count</text>')
	out.append("</svg>")
	return "\n".join(out)


def main() -> None:
	data = build()
	with open(os.path.join(ROOT, "docs/repo-map.svg"), "w") as h:
		h.write(svg(data) + "\n")
	page = os.path.join(ROOT, "docs/repo-map.html")
	html = open(page).read()
	line = "const DATA = " + json.dumps(data, separators=(",", ":")).replace("</", "<\\/") + ";"
	html, n = re.subn(r"^const DATA = .*;$", lambda _: line, html, count=1, flags=re.M)
	assert n == 1, "docs/repo-map.html has no 'const DATA = ...;' line"
	with open(page, "w") as h:
		h.write(html)
	print(f"{len(data['nodes'])} nodes, {len(data['links'])} links")


if __name__ == "__main__":
	main()
