/**
 * Robot tools for Pi: each tool forwards to the sim server (roboness/sim/server.py) over HTTP.
 *
 * Two tool sets:
 * - "primitive": get_scene, move_to, open_gripper, close_gripper (the agent plans every motion)
 * - "skill":     get_scene, pick, place (motion is scripted, the agent plans which block goes where)
 */

import type { ToolDefinition } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

export type ToolSet = "primitive" | "skill";

export class SimClient {
	readonly url: string;
	constructor(url: string) {
		this.url = url;
	}

	async post(path: string, body: unknown = {}): Promise<any> {
		const res = await fetch(`${this.url}${path}`, {
			method: "POST",
			headers: { "content-type": "application/json" },
			body: JSON.stringify(body),
		});
		const data = await res.json();
		if (!res.ok) throw new Error(data.error ?? `sim returned ${res.status}`);
		return data;
	}

	call(tool: string, args: Record<string, unknown> = {}): Promise<any> {
		return this.post("/call", { tool, args });
	}
}

function tool(
	sim: SimClient,
	name: string,
	description: string,
	parameters: ReturnType<typeof Type.Object>,
): ToolDefinition {
	return {
		name,
		label: name,
		description,
		parameters,
		executionMode: "sequential",
		async execute(_id, params) {
			let text: string;
			try {
				text = JSON.stringify(await sim.call(name, params as Record<string, unknown>));
			} catch (err) {
				text = `error: ${(err as Error).message}`;
			}
			return { content: [{ type: "text", text }], details: undefined };
		},
	};
}

export function robotTools(sim: SimClient, set: ToolSet): ToolDefinition[] {
	const scene = tool(
		sim,
		"get_scene",
		"Return the current scene: end-effector position, gripper state, held block, every block's center [x,y,z] and every zone's center and size. All values in meters.",
		Type.Object({}),
	);
	if (set === "skill") {
		return [
			scene,
			tool(
				sim,
				"pick",
				"Pick up a block by name with a top-down grasp and lift it to a safe height. Fails if already holding a block.",
				Type.Object({ block: Type.String({ description: "Block name, e.g. red_block" }) }),
			),
			tool(
				sim,
				"place",
				"Place the held block and release it. Give either `on` (the name of a block to stack onto) or table coordinates `x`,`y`.",
				Type.Object({
					x: Type.Optional(Type.Number()),
					y: Type.Optional(Type.Number()),
					on: Type.Optional(Type.String({ description: "Block to stack onto" })),
				}),
			),
		];
	}
	return [
		scene,
		tool(
			sim,
			"move_to",
			"Move the gripper's grasp point to (x, y, z) in meters with the gripper pointing straight down. The arm moves along a direct path, so lift before moving sideways or it can knock blocks over.",
			Type.Object({ x: Type.Number(), y: Type.Number(), z: Type.Number() }),
		),
		tool(
			sim,
			"close_gripper",
			"Close the gripper. Grasps a block if the grasp point is within 3 cm of that block's center.",
			Type.Object({}),
		),
		tool(sim, "open_gripper", "Open the gripper, releasing any held block.", Type.Object({})),
	];
}

export function systemPrompt(set: ToolSet): string {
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
		control,
		"Always call get_scene first, and again to verify the result before you finish.",
		"When the task is done, reply with a one-line summary and stop calling tools.",
	].join("\n");
}
