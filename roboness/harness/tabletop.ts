// Tabletop robot actions (forwarded to roboness/sim/server.py) and the system prompt for each action level.

import type { Tool } from "@earendil-works/pi-ai";
import { num, obj, opt, str } from "@earendil-works/pi-schema";

/** skill: pick and place (motion is scripted). primitive: move_to and the gripper (the model plans every motion). */
export type ToolSet = "skill" | "primitive";

/** The actions offered for a tool set. The scene is not a tool: the loop gives it to the model every step. */
export function tabletopTools(set: ToolSet): Tool[] {
	if (set === "skill") {
		return [
			{
				name: "pick",
				description:
					"Pick up a block by name with a top-down grasp and lift it to a safe height. Fails if already holding a block.",
				parameters: obj({ block: str({ description: "Block name, e.g. red_block" }) }),
			},
			{
				name: "place",
				description:
					"Place the held block and release it. Give either `on` (the name of a block to stack onto) or table coordinates `x`,`y`.",
				parameters: obj({ x: opt(num()), y: opt(num()), on: opt(str({ description: "Block to stack onto" })) }),
			},
		];
	}
	return [
		{
			name: "move_to",
			description:
				"Move the gripper's grasp point to (x, y, z) in meters with the gripper pointing straight down. The arm moves along a direct path, so lift before moving sideways or it can knock blocks over.",
			parameters: obj({ x: num(), y: num(), z: num() }),
		},
		{
			name: "close_gripper",
			description: "Close the gripper. Grasps a block if the grasp point is within 3 cm of that block's center.",
			parameters: obj({}),
		},
		{ name: "open_gripper", description: "Open the gripper, releasing any held block.", parameters: obj({}) },
	];
}

/** System prompt: the frame, the objects and how to use the given tool set. */
export function tabletopPrompt(set: ToolSet): string {
	const control =
		set === "skill"
			? "Use pick and place to move blocks. To stack, place with `on` set to the lower block."
			: [
					"You control the arm with move_to, close_gripper and open_gripper.",
					"To grasp: open the gripper, move above the block at z=0.15, descend to the block's center z, close the gripper, then lift back to z=0.15.",
					"To release: move above the target at z=0.15, descend so the block's center is at its resting height (0.02 on the table, 0.02 + 0.04 per block below it when stacking), open the gripper, then lift.",
				].join("\n");
	return [
		"You are the controller of a Franka Panda robot arm on a tabletop. You act only through tools.",
		"Frame: meters, robot base at the origin, +x away from the robot, +z up, the table is z=0.",
		"Blocks are 4 cm cubes named by color (e.g. red_block). Zones are flat 10 cm squares on the table; a block is in a zone when its center is inside the square.",
		"Each step you get the task, the steps taken so far and the current scene: end-effector position, gripper state, held block, every block's center [x,y,z] and every zone's center and size.",
		control,
	].join("\n");
}
