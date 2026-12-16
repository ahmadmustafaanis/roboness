"""Render one eval episode as a video: the PyBullet scene on the left, the model's thinking and tool calls on the
right, in the order they happened.

The episode is replayed from its recorded tool calls. PyBullet in DIRECT mode is deterministic, so the replay
reproduces the run; the script checks that the replayed success matches the recorded one.

  python roboness/demo/make_demo.py roboness/results/demo_episode.json --mp4 out.mp4 --gif out.gif
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap

import imageio.v2 as imageio
import numpy as np
import pybullet as p
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sim"))
import server  # noqa: E402  (sim server module: env, reset, call)
import tasks  # noqa: E402

W, H = 1280, 720
SIM_W, SIM_H = 720, 540
PANEL_X = SIM_W + 20
FPS = 30
STEPS_PER_FRAME = 8  # 240 Hz physics -> 30 fps real time

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
f_title = ImageFont.truetype(BOLD, 19)
f_head = ImageFont.truetype(BOLD, 16)
f_body = ImageFont.truetype(FONT, 14)
f_mono = ImageFont.truetype(MONO, 14)
f_small = ImageFont.truetype(FONT, 13)

BG, PANEL, FG, DIM = (18, 20, 26), (30, 33, 42), (232, 234, 240), (150, 155, 170)
THINK, TOOL, OK, BAD = (170, 200, 255), (255, 200, 120), (120, 220, 140), (255, 120, 120)


def render_sim() -> Image.Image:
	view = p.computeViewMatrix(cameraEyePosition=[1.05, -0.68, 0.7], cameraTargetPosition=[0.42, 0.0, 0.12], cameraUpVector=[0, 0, 1])
	proj = p.computeProjectionMatrixFOV(fov=44, aspect=SIM_W / SIM_H, nearVal=0.05, farVal=4)
	_, _, rgba, _, _ = p.getCameraImage(SIM_W, SIM_H, view, proj, renderer=p.ER_TINY_RENDERER, shadow=1, lightDirection=[1, 1, 2])
	return Image.fromarray(np.reshape(rgba, (SIM_H, SIM_W, 4))[:, :, :3].astype(np.uint8))


def wrap(text: str, width: int) -> list[str]:
	lines = []
	for para in text.strip().split("\n"):
		lines += textwrap.wrap(para, width) or [""]
	return lines


class Composer:
	def __init__(self, episode: dict, header: str) -> None:
		self.episode = episode
		self.header = header
		self.frames: list[np.ndarray] = []
		self.sim = render_sim()
		self.turn_label = ""
		self.thinking = ""
		self.call = ""
		self.result = ""
		self.banner: tuple[str, tuple] | None = None

	def frame(self, n: int = 1) -> None:
		img = Image.new("RGB", (W, H), BG)
		d = ImageDraw.Draw(img)
		d.text((20, 16), self.header, font=f_title, fill=FG)
		d.text((20, 46), self.episode["instruction"], font=f_body, fill=DIM)
		img.paste(self.sim, (0, 80))
		d.text((20, 80 + SIM_H + 14), "Roboness · PyBullet Franka Panda · replay of a recorded run", font=f_small, fill=DIM)
		if self.banner:
			text, color = self.banner
			d.rectangle([20, 80 + SIM_H + 40, SIM_W - 20, 80 + SIM_H + 88], fill=PANEL)
			d.text((36, 80 + SIM_H + 52), text, font=f_title, fill=color)

		d.rectangle([SIM_W, 0, W, H], fill=PANEL)
		y = 16
		d.text((PANEL_X, y), self.turn_label, font=f_head, fill=FG)
		y += 30
		d.text((PANEL_X, y), "Model thinking", font=f_head, fill=THINK)
		y += 24
		think_lines = wrap(self.thinking, 62)[-22:] if self.thinking else ["(no reasoning in this turn)"]
		for line in think_lines:
			d.text((PANEL_X, y), line, font=f_body, fill=THINK if self.thinking else DIM)
			y += 18
		y = max(y + 10, 500)
		d.text((PANEL_X, y), "Tool call", font=f_head, fill=TOOL)
		y += 24
		for line in wrap(self.call, 58)[:3]:
			d.text((PANEL_X, y), line, font=f_mono, fill=TOOL)
			y += 18
		y += 8
		d.text((PANEL_X, y), "Result", font=f_head, fill=DIM)
		y += 24
		for line in wrap(self.result, 58)[: max(0, (H - 12 - y) // 18)]:
			d.text((PANEL_X, y), line, font=f_mono, fill=DIM)
			y += 18
		arr = np.asarray(img)
		self.frames += [arr] * n

	def hold(self, seconds: float) -> None:
		self.frame(max(1, int(seconds * FPS)))

	def type_thinking(self, full: str, seconds: float) -> None:
		n = max(1, int(seconds * FPS))
		for i in range(1, n + 1):
			self.thinking = full[: int(len(full) * i / n)]
			self.frame()


def build(episode: dict) -> Composer:
	env = server.env
	ep = server.reset(episode["task"], episode["seed"])
	header = f"{episode['task']} · {episode['toolset']} tools · {episode.get('model', 'Qwen3-8B')} · thinking {episode.get('thinking', '')}"
	c = Composer(episode, header)

	def on_step(step: int) -> None:
		if step % STEPS_PER_FRAME == 0:
			c.sim = render_sim()
			c.frame()

	c.turn_label = "Task given to the agent"
	c.thinking, c.call, c.result = "", "", ""
	c.hold(1.5)
	n_turns = len(episode["turns"])
	for k, turn in enumerate(episode["turns"], 1):
		c.turn_label = f"Turn {k}/{n_turns}"
		c.call, c.result = "", ""
		full = turn["thinking"].strip()
		if full:
			c.type_thinking(full, min(5.0, 1.0 + len(full) / 400))
		else:
			c.thinking = ""
		c.hold(0.6)
		for call in turn["toolCalls"]:
			c.call = f"{call['name']}({json.dumps(call['args'])})"
			c.result = "running..."
			c.frame(int(0.3 * FPS))
			env.on_step = on_step
			try:
				out = server.call(call["name"], call["args"] or {})
			except (KeyError, ValueError, TypeError) as e:
				out = {"error": f"{type(e).__name__}: {e}"}
			env.on_step = None
			c.result = json.dumps(out)
			c.sim = render_sim()
			c.hold(1.0 if call["name"] == "get_scene" else 0.6)
		if turn["text"].strip() and not turn["toolCalls"]:
			c.call, c.result = "(no tool call: final answer)", turn["text"].strip()
			c.hold(2.0)
	env.on_step = None
	success = tasks.check(env, ep)
	c.sim = render_sim()
	if success != episode["success"]:
		raise SystemExit(f"replay success {success} != recorded {episode['success']}")
	c.banner = ("SUCCESS (checked from sim state)", OK) if success else ("FAILED (checked from sim state)", BAD)
	c.hold(3.0)
	return c


def main() -> None:
	ap = argparse.ArgumentParser()
	ap.add_argument("episode", help="results JSON with one episode, or a run file plus --index")
	ap.add_argument("--index", type=int, default=0)
	ap.add_argument("--mp4")
	ap.add_argument("--gif")
	ap.add_argument("--gif-width", type=int, default=880)
	ap.add_argument("--gif-fps", type=int, default=10)
	args = ap.parse_args()
	data = json.load(open(args.episode))
	episode = data["results"][args.index] if "results" in data else data
	episode.setdefault("model", data.get("model", "vllm/Qwen3-8B").split("/")[-1])
	episode.setdefault("thinking", data.get("thinking", ""))
	c = build(episode)
	print(f"{len(c.frames)} frames, {len(c.frames) / FPS:.1f}s")
	if args.mp4:
		imageio.mimwrite(args.mp4, c.frames, fps=FPS, codec="libx264", quality=7, macro_block_size=8)
		print("wrote", args.mp4, os.path.getsize(args.mp4) // 1024, "KB")
	if args.gif:
		step = FPS // args.gif_fps
		h = int(H * args.gif_width / W)
		imgs = [Image.fromarray(f).resize((args.gif_width, h), Image.LANCZOS).quantize(colors=128, method=Image.Quantize.MEDIANCUT) for f in c.frames[::step]]
		imgs[0].save(args.gif, save_all=True, append_images=imgs[1:], duration=int(1000 / args.gif_fps), loop=0, optimize=True)
		print("wrote", args.gif, os.path.getsize(args.gif) // 1024, "KB")


if __name__ == "__main__":
	main()
