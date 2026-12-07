"""Tabletop tasks: seeded layouts, a natural-language instruction, a physics-based success check, and a scripted
oracle that solves the task with the skill API (used to confirm every task/seed is solvable in the sim)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable

import numpy as np

from tabletop import BLOCK, HALF, Tabletop

XR, YR = (0.38, 0.62), (-0.22, 0.22)


def _layout(rng: random.Random, blocks: list[str], zones: list[str]):
	"""Non-overlapping positions; zones need 13 cm spacing, blocks 7 cm, and blocks start outside zones."""
	placed: list[tuple[float, float, float]] = []

	def sample(min_gap: float, avoid_zones: bool):
		for _ in range(2000):
			xy = (rng.uniform(*XR), rng.uniform(*YR))
			if all(np.hypot(xy[0] - x, xy[1] - y) >= max(min_gap, g) for x, y, g in placed):
				return xy
		raise RuntimeError("layout sampling failed")

	zone_xy = {}
	for z in zones:
		xy = sample(0.13, False)
		placed.append((*xy, 0.13))
		zone_xy[z] = xy
	block_xy = {}
	for b in blocks:
		xy = sample(0.07, True)
		placed.append((*xy, 0.07))
		block_xy[b] = xy
	return block_xy, zone_xy


def _resting(env: Tabletop, name: str) -> bool:
	return env.held != name and not env.block_tilted(name)


def _on_top(env: Tabletop, top: str, bottom: str) -> bool:
	a, b = env.block_pos(top), env.block_pos(bottom)
	return bool(np.hypot(a[0] - b[0], a[1] - b[1]) < BLOCK * 0.6 and abs((a[2] - b[2]) - BLOCK) < 0.01)


def _on_table(env: Tabletop, name: str) -> bool:
	return abs(env.block_pos(name)[2] - HALF) < 0.006


@dataclass
class Task:
	name: str
	blocks: list[str]
	zones: list[str]
	instruction: Callable[[dict], str]
	check: Callable[[Tabletop, dict], bool]
	oracle: Callable[[Tabletop, dict], None]
	pick_ctx: Callable[[Tabletop, random.Random], dict] = lambda env, rng: {}


def _zone_xy(env: Tabletop, z: str):
	return env.zones[z].xy


TASKS: dict[str, Task] = {}


def task(t: Task) -> Task:
	TASKS[t.name] = t
	return t


task(
	Task(
		name="lift",
		blocks=["red_block", "blue_block", "green_block"],
		zones=[],
		instruction=lambda c: "Pick up the red block and hold it at least 10 cm above the table. Keep holding it.",
		check=lambda env, c: env.held == "red_block" and env.block_pos("red_block")[2] > 0.10,
		oracle=lambda env, c: env.pick("red_block"),
	)
)

task(
	Task(
		name="place_in_zone",
		blocks=["blue_block", "red_block", "yellow_block"],
		zones=["green_zone"],
		instruction=lambda c: "Put the blue block in the green zone and let go of it.",
		check=lambda env, c: _resting(env, "blue_block") and env.zones["green_zone"].contains(env.block_pos("blue_block")),
		oracle=lambda env, c: (env.pick("blue_block"), env.place(*_zone_xy(env, "green_zone"))),
	)
)

task(
	Task(
		name="stack_two",
		blocks=["red_block", "blue_block", "green_block"],
		zones=[],
		instruction=lambda c: "Stack the red block on top of the blue block.",
		check=lambda env, c: _resting(env, "red_block") and _on_top(env, "red_block", "blue_block"),
		oracle=lambda env, c: (env.pick("red_block"), env.place(0, 0, on="blue_block")),
	)
)


def _tower_oracle(env: Tabletop, c: dict) -> None:
	env.pick("green_block")
	env.place(0, 0, on="blue_block")
	env.pick("red_block")
	env.place(0, 0, on="green_block")


task(
	Task(
		name="stack_three",
		blocks=["red_block", "green_block", "blue_block", "yellow_block"],
		zones=[],
		instruction=lambda c: "Build a three-block tower: the blue block at the bottom, the green block on it, and the red block on top.",
		check=lambda env, c: all(_resting(env, b) for b in ("red_block", "green_block"))
		and _on_table(env, "blue_block")
		and _on_top(env, "green_block", "blue_block")
		and _on_top(env, "red_block", "green_block"),
		oracle=_tower_oracle,
	)
)


def _sort_check(env: Tabletop, c: dict) -> bool:
	return all(
		_resting(env, b) and env.zones[f"{b.split('_')[0]}_zone"].contains(env.block_pos(b))
		for b in ("red_block", "blue_block")
	) and not any(z.contains(env.block_pos("yellow_block")) for z in env.zones.values())


def _sort_oracle(env: Tabletop, c: dict) -> None:
	for b in ("red_block", "blue_block"):
		zx, zy = _zone_xy(env, f"{b.split('_')[0]}_zone")
		env.pick(b)
		env.place(zx, zy)


task(
	Task(
		name="sort_by_color",
		blocks=["red_block", "blue_block", "yellow_block"],
		zones=["red_zone", "blue_zone"],
		instruction=lambda c: "Put every block that has a matching zone color into that zone. Leave other blocks out of the zones.",
		check=_sort_check,
		oracle=_sort_oracle,
	)
)


def _nearest_ctx(env: Tabletop, rng: random.Random) -> dict:
	d = {b: float(np.hypot(*env.block_pos(b)[:2])) for b in env.blocks}
	return {"target": min(d, key=d.get)}


task(
	Task(
		name="nearest_to_zone",
		blocks=["red_block", "green_block", "blue_block", "purple_block"],
		zones=["yellow_zone"],
		instruction=lambda c: "Find the block closest to the robot's base (the origin) and put it in the yellow zone.",
		check=lambda env, c: _resting(env, c["target"]) and env.zones["yellow_zone"].contains(env.block_pos(c["target"]))
		and sum(env.zones["yellow_zone"].contains(env.block_pos(b)) for b in env.blocks) == 1,
		oracle=lambda env, c: (env.pick(c["target"]), env.place(*_zone_xy(env, "yellow_zone"))),
		pick_ctx=_nearest_ctx,
	)
)


def setup(env: Tabletop, name: str, seed: int) -> dict:
	"""Reset the env for (task, seed). Returns the context the checker needs plus the instruction."""
	t = TASKS[name]
	rng = random.Random(f"{name}:{seed}")
	block_xy, zone_xy = _layout(rng, t.blocks, t.zones)
	env.reset(block_xy, zone_xy)
	ctx = t.pick_ctx(env, rng)
	return {"task": name, "seed": seed, "ctx": ctx, "instruction": t.instruction(ctx)}


def check(env: Tabletop, episode: dict) -> bool:
	env.settle(240)
	return bool(TASKS[episode["task"]].check(env, episode["ctx"]))
