"""Tiny JSON-over-HTTP server around one Tabletop, so the TypeScript harness can drive the sim.

POST /reset {"task", "seed"}        -> {"instruction", ...}
POST /observe                       -> the scene (what the agent sees each step)
POST /call  {"tool", "args"}        -> tool result (JSON)
POST /check                         -> {"success": bool, "scene": ...}
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

import tasks
from tabletop import Tabletop

env = Tabletop()
lock = Lock()
episode: dict = {}

TOOLS = {
	"get_scene": lambda a: env.scene(),
	"move_to": lambda a: env.move_to(float(a["x"]), float(a["y"]), float(a["z"])),
	"open_gripper": lambda a: env.open_gripper(),
	"close_gripper": lambda a: env.close_gripper(),
	"pick": lambda a: env.pick(str(a["block"])),
	"place": lambda a: env.place(float(a.get("x", 0)), float(a.get("y", 0)), on=a.get("on") or None),
}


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
		global episode
		n = int(self.headers.get("Content-Length") or 0)
		req = json.loads(self.rfile.read(n) or b"{}")
		try:
			with lock:
				if self.path == "/reset":
					episode = tasks.setup(env, req["task"], int(req["seed"]))
					return self._reply(200, episode)
				if self.path == "/observe":
					return self._reply(200, env.scene())
				if self.path == "/call":
					tool = req["tool"]
					if tool not in TOOLS:
						return self._reply(400, {"error": f"unknown tool {tool}"})
					return self._reply(200, TOOLS[tool](req.get("args") or {}))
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
