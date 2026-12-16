// Tabletop robot actions (forwarded to roboness/sim/server.py), the tools the agent writes at runtime, and the system
// prompt for each action level.

import type { JsonObject, Tool } from "@earendil-works/pi-ai";
import { map, num, obj, oneOf, opt, type Static, str } from "@earendil-works/pi-schema";
import { HttpEnv } from "./env.ts";

/** skill: pick and place (motion is scripted). primitive: move_to and the gripper (the model plans every motion). */
export type ToolSet = "skill" | "primitive";

const BASE_TOOLS: Record<ToolSet, string> = {
	skill: "pick(block) and place(x=0, y=0, on=None)",
	primitive: "move_to(x, y, z), open_gripper() and close_gripper()",
};

const defineToolParams = obj({
	name: str({ pattern: "^[a-z][a-z0-9_]{0,39}$", description: "New tool name, e.g. pick_from_above" }),
	description: str({ description: "What the tool does, shown to you with the tool from the next step on" }),
	params: map(oneOf(["number", "string"]), {
		description: 'Parameter names and types, e.g. {"block": "string", "z": "number"}. All are required.',
	}),
	code: str({ description: "Python function body; the parameters are local variables. Use return for the result." }),
});

type ToolDefinition = Static<typeof defineToolParams>;

/** The meta tool that lets the agent add a tool, written in Python, for the rest of the episode. */
function defineTool(set: ToolSet): Tool {
	return {
		name: "define_tool",
		description:
			"Write a new tool in Python when a sequence of actions repeats or needs computation. It is offered from the next step until the episode ends; defining the same name again replaces it. " +
			`The code can call ${BASE_TOOLS[set]}, get_scene() and tools you defined earlier as Python functions (each returns a dict, like the tool results you see), and use math and basic builtins. ` +
			'Read positions with get_scene(), e.g. x, y, z = get_scene()["blocks"]["red_block"]; nothing else is in scope. ' +
			"No imports, and no names starting with _. One call to the tool counts as one action. A tool that returned an error fails the same way until you define it again.",
		parameters: defineToolParams,
	};
}

/** The actions offered for a tool set. The scene is not a tool: the loop gives it to the model every step. */
export function tabletopTools(set: ToolSet): Tool[] {
	const base: Tool[] =
		set === "skill"
			? [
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
						parameters: obj({
							x: opt(num()),
							y: opt(num()),
							on: opt(str({ description: "Block to stack onto" })),
						}),
					},
				]
			: [
					{
						name: "move_to",
						description:
							"Move the gripper's grasp point to (x, y, z) in meters with the gripper pointing straight down. The arm moves along a direct path, so lift before moving sideways or it can knock blocks over.",
						parameters: obj({ x: num(), y: num(), z: num() }),
					},
					{
						name: "close_gripper",
						description:
							"Close the gripper. Grasps a block if the grasp point is within 3 cm of that block's center.",
						parameters: obj({}),
					},
					{
						name: "open_gripper",
						description: "Open the gripper, releasing any held block.",
						parameters: obj({}),
					},
				];
	return [...base, defineTool(set)];
}

/** A tabletop sim server. A successful define_tool adds the new tool to the ones offered to the model. */
export class TabletopEnv extends HttpEnv {
	async act(name: string, args: JsonObject): Promise<string> {
		if (name !== "define_tool") return super.act(name, args);
		const def = args as ToolDefinition; // validated against defineToolParams by the loop
		let reply: unknown;
		try {
			reply = await this.post("/call", { tool: name, args });
		} catch (err) {
			return `error: ${(err as Error).message}`;
		}
		const parameters = obj(
			Object.fromEntries(
				Object.entries(def.params).map(([p, type]) => [p, type === "number" ? num() : str()] as const),
			),
		);
		const tool: Tool = {
			name: def.name,
			description: `${def.description}\n\nYou wrote this tool. Its Python body:\n${def.code}`,
			parameters,
		};
		this.tools = [...this.tools.filter((t) => t.name !== def.name), tool];
		return JSON.stringify(reply);
	}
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
		"If no tool fits or you would repeat the same actions, write one with define_tool and call it in a later step.",
	].join("\n");
}
