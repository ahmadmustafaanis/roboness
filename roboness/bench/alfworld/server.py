"""JSON-over-HTTP server around one ALFWorld (text) game at a time, for the TypeScript harness.

POST /reset {"split", "index"}  -> {"game", "task_type", "intro"}
POST /call  {"tool", "args"}    -> act: {"observation", "done", "won", ...}; list_actions: {"actions": [...]}
POST /check                     -> {"success", "steps"}
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock

import games

lock = Lock()
state: dict = {"game": None, "split": None, "files": []}


def reset(split: str, index: int) -> dict:
	if state["split"] != split:
		state["files"], state["split"] = games.collect_games(split), split
	path = state["files"][index]
	state["game"] = games.Game(path)
	return {"game": path, "task_type": games.task_type(path), "intro": state["game"].intro()}


TOOLS = {
	"act": lambda a: state["game"].act(str(a["command"])),
	# Small models tend to call a listed command as if it were a tool name; the usage line counters that.
	"list_actions": lambda a: {
		"usage": 'These are not tools. Run one with the act tool: act({"command": "<one of these>"})',
		"actions": state["game"].admissible(),
	},
}


class Handler(BaseHTTPRequestHandler):
	def log_message(self, *args):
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
					return self._reply(200, reset(req.get("split", "valid_unseen"), int(req["index"])))
				if self.path == "/call":
					if req["tool"] not in TOOLS:
						return self._reply(400, {"error": f"unknown tool {req['tool']}"})
					return self._reply(200, TOOLS[req["tool"]](req.get("args") or {}))
				if self.path == "/check":
					g = state["game"]
					return self._reply(200, {"success": bool(g and g.won), "steps": g.steps if g else 0})
			self._reply(404, {"error": "not found"})
		except (KeyError, ValueError, TypeError, IndexError) as e:
			self._reply(400, {"error": f"{type(e).__name__}: {e}"})


if __name__ == "__main__":
	ap = argparse.ArgumentParser()
	ap.add_argument("--port", type=int, default=7100)
	ThreadingHTTPServer(("127.0.0.1", ap.parse_args().port), Handler).serve_forever()
