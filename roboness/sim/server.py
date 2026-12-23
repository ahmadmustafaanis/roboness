"""Tiny JSON-over-HTTP server around one Tabletop, so the TypeScript harness can drive the sim.

POST /reset {"task", "seed", "tools"?} -> {"instruction", ...}; "tools" names the base tools the agent was given
POST /observe                         -> the scene (what the agent sees each step)
POST /call  {"tool", "args"}          -> tool result (JSON); "run_python" and functions it defined: codetools.py
POST /check                           -> {"success": bool, "scene": ...}
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

import tasks
from codetools import CodeTools
from tabletop import Tabletop

env = Tabletop()
lock = Lock()
episode: dict = {}


# The robot's actions. /call runs them by name, and the agent's Python calls them as functions, so their parameter names
# match the tool schemas in roboness/harness/tabletop.ts.
def move_to(x, y, z):
	return env.move_to(float(x), float(y), float(z))


def pick(block):
	return env.pick(str(block))


def place(x=0, y=0, on=None):
	return env.place(float(x), float(y), on=on or None)


ACTIONS = {
	"get_scene": env.scene,
	"move_to": move_to,
	"open_gripper": env.open_gripper,
	"close_gripper": env.close_gripper,
	"pick": pick,
	"place": place,
}
code_tools = CodeTools({})


def reset(task: str, seed: int, tools: list[str] | None = None) -> dict:
	"""Start an episode. The agent's Python can call get_scene and the named base tools (all of them when None)."""
	global episode, code_tools
	episode = tasks.setup(env, task, seed)
	code_tools = CodeTools({n: f for n, f in ACTIONS.items() if tools is None or n == "get_scene" or n in tools})
	return episode


def call(tool: str, args: dict):
	if tool == "run_python":
		return {**code_tools.run(str(args["code"])), "functions": code_tools.functions}
	if tool in code_tools.functions:
		return {**code_tools.call(tool, args), "functions": code_tools.functions}
	if tool in ACTIONS:
		return ACTIONS[tool](**args)
	raise ValueError(f"unknown tool {tool}")


class Handler(BaseHTTPRequestHandler):
	def log_message(self, *args):  # quiet
		pass

	def _reply(self, code: int, body) -> None:
		data = json.dumps(body).encode()
		self.send_response(code)
		self.send_header("Content-Type", "application/json")
		self.send_header("Content-Length", str(len(data)))
		self.end_headers()
		self.wfile.write(data)

	def do_POST(self):
		n = int(self.headers.get("Content-Length") or 0)
		req = json.loads(self.rfile.read(n) or b"{}")
		try:
			with lock:
				if self.path == "/reset":
					return self._reply(200, reset(req["task"], int(req["seed"]), req.get("tools")))
				if self.path == "/observe":
					return self._reply(200, env.scene())
				if self.path == "/call":
					return self._reply(200, call(req["tool"], req.get("args") or {}))
				if self.path == "/check":
					ok = tasks.check(env, episode)
					return self._reply(200, {"success": ok, "scene": env.scene(), "sim_steps": env.steps})
				if self.path == "/oracle":
					tasks.TASKS[episode["task"]].oracle(env, episode["ctx"])
					return self._reply(200, {"ok": True})
			self._reply(404, {"error": "not found"})
		except (KeyError, ValueError, TypeError) as e:
			self._reply(400, {"error": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
	ap = argparse.ArgumentParser()
	ap.add_argument("--port", type=int, default=7000)
	args = ap.parse_args()
	ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
