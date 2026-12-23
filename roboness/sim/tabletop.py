"""PyBullet tabletop: a Franka Panda, 4 cm colored blocks and flat colored target zones.

Units are meters. The table is the z=0 plane; the robot base sits at the origin, +x points away from it.
Grasping is suction-style: closing the gripper attaches the nearest block whose center is within
GRASP_RADIUS of the grasp point (a fixed constraint), which keeps the eval about planning, not contact physics.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pybullet as p
import pybullet_data

BLOCK = 0.04  # edge length
HALF = BLOCK / 2
ZONE = 0.10  # zone edge length
GRASP_RADIUS = 0.03
SAFE_Z = 0.15
WORKSPACE = {"x": (0.30, 0.70), "y": (-0.30, 0.30), "z": (0.005, 0.40)}
DT = 1 / 240
YAW_SIGN = -1.0  # joint 7 points down, so +q7 turns the hand clockwise seen from above

COLORS = {
	"red": (0.85, 0.15, 0.15, 1),
	"green": (0.15, 0.7, 0.2, 1),
	"blue": (0.15, 0.3, 0.85, 1),
	"yellow": (0.95, 0.85, 0.1, 1),
	"purple": (0.55, 0.2, 0.7, 1),
}


@dataclass
class Zone:
	name: str
	color: str
	xy: tuple[float, float]

	def contains(self, pos) -> bool:
		return abs(pos[0] - self.xy[0]) <= ZONE / 2 and abs(pos[1] - self.xy[1]) <= ZONE / 2


class Tabletop:
	def __init__(self) -> None:
		self.cid = p.connect(p.DIRECT)
		self.blocks: dict[str, int] = {}
		self.zones: dict[str, Zone] = {}
		self.held: str | None = None
		self._grasp_cid: int | None = None
		self.steps = 0
		# Called after every physics step; the demo renderer uses it to capture frames.
		self.on_step: Callable[[int], None] | None = None

	def _step(self) -> None:
		p.stepSimulation(physicsClientId=self.cid)
		self.steps += 1
		if self.on_step is not None:
			self.on_step(self.steps)

	# ---------- scene ----------
	def reset(self, blocks: dict[str, tuple[float, float]], zones: dict[str, tuple[float, float]]) -> None:
		p.resetSimulation(physicsClientId=self.cid)
		p.setAdditionalSearchPath(pybullet_data.getDataPath(), physicsClientId=self.cid)
		p.setGravity(0, 0, -9.81, physicsClientId=self.cid)
		p.setTimeStep(DT, physicsClientId=self.cid)
		p.loadURDF("plane.urdf", physicsClientId=self.cid)
		self.robot = p.loadURDF("franka_panda/panda.urdf", useFixedBase=True, physicsClientId=self.cid)
		self.arm_joints = list(range(7))
		self.finger_joints = [9, 10]
		names = {
			p.getJointInfo(self.robot, j, physicsClientId=self.cid)[12].decode(): j
			for j in range(p.getNumJoints(self.robot, physicsClientId=self.cid))
		}
		self.ee = names.get("panda_grasptarget", 11)
		self.finger_links = [names.get("panda_leftfinger", 9), names.get("panda_rightfinger", 10)]
		home = [0.0, -0.4, 0.0, -2.4, 0.0, 2.0, 0.785]
		self.rest = home
		for j, q in zip(self.arm_joints, home):
			p.resetJointState(self.robot, j, q, physicsClientId=self.cid)
		for j in self.finger_joints:
			p.resetJointState(self.robot, j, 0.04, physicsClientId=self.cid)
		self.gripper_open = True
		self.held = None
		self._grasp_cid = None
		self.blocks = {}
		self.zones = {}
		for name, xy in zones.items():
			color = name.split("_")[0]
			vis = p.createVisualShape(
				p.GEOM_BOX, halfExtents=[ZONE / 2, ZONE / 2, 0.0005], rgbaColor=COLORS[color][:3] + (0.5,),
				physicsClientId=self.cid,
			)
			p.createMultiBody(0, -1, vis, [xy[0], xy[1], 0.0005], physicsClientId=self.cid)
			self.zones[name] = Zone(name, color, xy)
		for name, xy in blocks.items():
			color = name.split("_")[0]
			col = p.createCollisionShape(p.GEOM_BOX, halfExtents=[HALF] * 3, physicsClientId=self.cid)
			vis = p.createVisualShape(p.GEOM_BOX, halfExtents=[HALF] * 3, rgbaColor=COLORS[color], physicsClientId=self.cid)
			bid = p.createMultiBody(0.1, col, vis, [xy[0], xy[1], HALF + 0.001], physicsClientId=self.cid)
			p.changeDynamics(bid, -1, lateralFriction=0.9, physicsClientId=self.cid)
			self.blocks[name] = bid
		self._hold_arm(self.rest)
		self.settle(120)
		self.steps = 0

	def settle(self, n: int = 240) -> None:
		for _ in range(n):
			self._step()

	# ---------- state ----------
	def ee_pos(self) -> np.ndarray:
		return np.array(p.getLinkState(self.robot, self.ee, physicsClientId=self.cid)[4])

	def block_pos(self, name: str) -> np.ndarray:
		return np.array(p.getBasePositionAndOrientation(self.blocks[name], physicsClientId=self.cid)[0])

	def block_tilted(self, name: str) -> bool:
		q = p.getBasePositionAndOrientation(self.blocks[name], physicsClientId=self.cid)[1]
		rot = np.array(p.getMatrixFromQuaternion(q)).reshape(3, 3)
		return float(np.max(np.abs(rot[2, :]))) < 0.95  # no cube face points up

	def scene(self) -> dict:
		def r(v):
			return [round(float(x), 3) for x in v]

		return {
			"end_effector": r(self.ee_pos()),
			"gripper": "open" if self.gripper_open else "closed",
			"holding": self.held,
			"blocks": {n: r(self.block_pos(n)) for n in self.blocks},
			"zones": {n: {"center": r(z.xy), "size": ZONE} for n, z in self.zones.items()},
		}

	# ---------- control ----------
	def _hold_arm(self, q) -> None:
		for j, qj in zip(self.arm_joints, q):
			p.setJointMotorControl2(
				self.robot, j, p.POSITION_CONTROL, targetPosition=qj, force=240, maxVelocity=1.5, physicsClientId=self.cid
			)
		width = 0.04 if self.gripper_open else HALF + 0.001
		for j in self.finger_joints:
			p.setJointMotorControl2(self.robot, j, p.POSITION_CONTROL, targetPosition=width, force=40, physicsClientId=self.cid)

	def move_to(self, x: float, y: float, z: float, yaw: float = 0.0) -> dict:
		target = np.array(
			[
				float(np.clip(x, *WORKSPACE["x"])),
				float(np.clip(y, *WORKSPACE["y"])),
				float(np.clip(z, *WORKSPACE["z"])),
			]
		)
		clipped = bool(np.linalg.norm(target - np.array([x, y, z])) > 1e-6)
		down = p.getQuaternionFromEuler([math.pi, 0, 0])
		lower, upper = [-2.9, -1.76, -2.9, -3.07, -2.9, -0.02, -2.9], [2.9, 1.76, 2.9, -0.07, 2.9, 3.75, 2.9]
		# Solve from the rest pose every time so the yaw-0 solution does not depend on the current wrist angle.
		current = [p.getJointState(self.robot, j, physicsClientId=self.cid)[0] for j in self.arm_joints]
		for j, qj in zip(self.arm_joints, self.rest):
			p.resetJointState(self.robot, j, qj, physicsClientId=self.cid)
		q = p.calculateInverseKinematics(
			self.robot, self.ee, target, down, lowerLimits=lower, upperLimits=upper,
			jointRanges=[u - lo for u, lo in zip(upper, lower)], restPoses=self.rest,
			maxNumIterations=500, residualThreshold=1e-5, physicsClientId=self.cid,
		)[:7]
		for j, qj in zip(self.arm_joints, current):
			p.resetJointState(self.robot, j, qj, physicsClientId=self.cid)
		# With the gripper pointing down, joint 7's axis is vertical and passes through the grasp point, so the
		# wrist yaw is set on that joint directly (fingers close along world y at yaw=0).
		q = list(q)
		q[6] = float(np.clip(q[6] + YAW_SIGN * yaw, -2.9, 2.9))
		self._hold_arm(q)
		for i in range(1500):
			self._step()
			if i > 30 and i % 10 == 0:
				joint_err = max(
					abs(p.getJointState(self.robot, j, physicsClientId=self.cid)[0] - qj) for j, qj in zip(self.arm_joints, q)
				)
				if joint_err < 0.01 and np.linalg.norm(self.ee_pos() - target) < 0.004:
					break
		self.settle(30)
		err = float(np.linalg.norm(self.ee_pos() - target))
		return {"reached": err < 0.01, "error_m": round(err, 4), "clipped_to_workspace": clipped}

	def close_gripper(self) -> dict:
		self.gripper_open = False
		if self.held is None:
			ee = self.ee_pos()
			best, best_d = None, GRASP_RADIUS
			for name in self.blocks:
				d = float(np.linalg.norm(self.block_pos(name) - ee))
				if d < best_d:
					best, best_d = name, d
			if best is not None:
				self._attach(best)
		self._hold_arm([p.getJointState(self.robot, j, physicsClientId=self.cid)[0] for j in self.arm_joints])
		self.settle(60)
		return {"holding": self.held}

	def open_gripper(self) -> dict:
		self.gripper_open = True
		released = self.held
		if self._grasp_cid is not None:
			p.removeConstraint(self._grasp_cid, physicsClientId=self.cid)
			for link in self.finger_links:
				p.setCollisionFilterPair(self.robot, self.blocks[released], link, -1, 1, physicsClientId=self.cid)
		self._grasp_cid, self.held = None, None
		self._hold_arm([p.getJointState(self.robot, j, physicsClientId=self.cid)[0] for j in self.arm_joints])
		self.settle(90)
		return {"released": released}

	def _attach(self, name: str) -> None:
		bid = self.blocks[name]
		ee_state = p.getLinkState(self.robot, self.ee, physicsClientId=self.cid)
		bpos, born = p.getBasePositionAndOrientation(bid, physicsClientId=self.cid)
		inv_pos, inv_orn = p.invertTransform(ee_state[4], ee_state[5])
		rel_pos, rel_orn = p.multiplyTransforms(inv_pos, inv_orn, bpos, born)
		for link in self.finger_links:
			p.setCollisionFilterPair(self.robot, bid, link, -1, 0, physicsClientId=self.cid)
		self._grasp_cid = p.createConstraint(
			self.robot, self.ee, bid, -1, p.JOINT_FIXED, [0, 0, 0], rel_pos, [0, 0, 0], rel_orn,
			physicsClientId=self.cid,
		)
		p.changeConstraint(self._grasp_cid, maxForce=200, physicsClientId=self.cid)
		self.held = name

	# ---------- skills (built from the primitives above) ----------
	def _clear_yaw(self, x: float, y: float, exclude: set[str]) -> float:
		"""Wrist yaw that puts the hand's narrow side toward the nearest other block. The Panda hand is ~20 cm
		long along the finger axis, so descending next to a tower with the wrong yaw knocks it over."""
		others = [self.block_pos(n) for n in self.blocks if n not in exclude]
		if not others:
			return 0.0
		nearest = min(others, key=lambda b: math.hypot(b[0] - x, b[1] - y))
		theta = math.atan2(nearest[1] - y, nearest[0] - x)
		# Finger axis at yaw is (-sin, cos), perpendicular to the direction theta when yaw = theta.
		return (theta + math.pi / 2) % math.pi - math.pi / 2

	def pick(self, name: str) -> dict:
		if name not in self.blocks:
			return {"ok": False, "error": f"unknown block {name!r}"}
		if self.held is not None:
			return {"ok": False, "error": f"already holding {self.held}"}
		self.open_gripper()
		bx, by, bz = self.block_pos(name)
		yaw = self._clear_yaw(bx, by, {name})
		self.move_to(bx, by, SAFE_Z, yaw)
		self.move_to(bx, by, bz, yaw)
		self.close_gripper()
		self.move_to(bx, by, SAFE_Z, yaw)
		return {"ok": self.held == name, "holding": self.held}

	def place(self, x: float, y: float, on: str | None = None) -> dict:
		if self.held is None:
			return {"ok": False, "error": "not holding anything; pick a block first"}
		z = HALF + 0.005
		if on is not None:
			if on == self.held:
				return {"ok": False, "error": f"{on} is the block you are holding; put it on the table with x and y, or on another block"}
			if on in self.zones:
				return {"ok": False, "error": f"{on} is a zone, not a block; give its center as x and y instead of on"}
			if on not in self.blocks:
				return {"ok": False, "error": f"unknown block {on!r}"}
			x, y, top = self.block_pos(on)
			z = top + BLOCK + 0.005
		yaw = self._clear_yaw(x, y, {self.held} | ({on} if on else set()))
		self.move_to(x, y, SAFE_Z, yaw)
		self.move_to(x, y, z, yaw)
		released = self.open_gripper()["released"]
		self.move_to(x, y, SAFE_Z, yaw)
		return {"ok": True, "released": released, "block_now_at": [round(float(v), 3) for v in self.block_pos(released)]}
