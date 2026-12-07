"""ALFWorld (text) game loading: the standard eval split filters and a single-game TextWorld env.

Mirrors alfworld.agents.environment.alfred_tw_env.AlfredTWEnv.collect_game_files, so the
valid_unseen split yields the same 134 games used in published ALFWorld results.
"""

from __future__ import annotations

import json
import os

import textworld
from alfworld.agents.environment.alfred_tw_env import TASK_TYPES, AlfredDemangler, AlfredInfos

SPLITS = {"valid_unseen": "valid_unseen", "valid_seen": "valid_seen"}


def collect_games(split: str) -> list[str]:
	root = os.path.join(os.environ["ALFWORLD_DATA"], "json_2.1.1", SPLITS[split])
	games = []
	for dirpath, _dirs, files in sorted(os.walk(root, topdown=False)):
		if "traj_data.json" not in files or "movable" in dirpath or "Sliced" in dirpath:
			continue
		with open(os.path.join(dirpath, "traj_data.json")) as f:
			if json.load(f)["task_type"] not in TASK_TYPES.values():
				continue
		game = os.path.join(dirpath, "game.tw-pddl")
		if not os.path.exists(game):
			continue
		with open(game) as f:
			if not json.load(f).get("solvable", False):
				continue
		games.append(game)
	return sorted(games)


def task_type(game: str) -> str:
	name = os.path.basename(os.path.dirname(os.path.dirname(game)))
	return next(t for t in TASK_TYPES.values() if name.startswith(t))


class Game:
	"""One ALFWorld episode with a step budget (50 env steps, as in ReAct)."""

	def __init__(self, gamefile: str, max_steps: int = 50) -> None:
		infos = textworld.EnvInfos(won=True, admissible_commands=True, extras=["gamefile"])
		self.env = textworld.start(gamefile, request_infos=infos, wrappers=[AlfredDemangler(shuffle=False), AlfredInfos])
		self.state = self.env.reset()
		self.max_steps = max_steps
		self.steps = 0
		self.won = False

	def intro(self) -> str:
		# The first feedback holds the ALFWorld welcome banner, the room description and "Your task is to: ...".
		text = self.state["feedback"]
		return text.split("-= Welcome to TextWorld, ALFRED! =-")[-1].strip()

	def admissible(self) -> list[str]:
		return sorted(c for c in self.state["admissible_commands"] if c not in ("help",))

	def act(self, command: str) -> dict:
		if self.won or self.steps >= self.max_steps:
			return {"observation": "The episode is over.", "done": True, "won": self.won, "steps_used": self.steps}
		self.state, _score, done = self.env.step(command.strip())
		self.steps += 1
		self.won = bool(self.state["won"])
		return {
			"observation": self.state["feedback"].strip(),
			"done": bool(done) or self.won or self.steps >= self.max_steps,
			"won": self.won,
			"steps_used": self.steps,
			"steps_left": self.max_steps - self.steps,
		}
