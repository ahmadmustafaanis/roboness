// Tabletop robot actions (forwarded to roboness/sim/server.py), the Python the agent writes at runtime,
// and the system prompt for each action level.

import type { JsonObject, Tool } from "@earendil-works/pi-ai";
import { num, obj, opt, str, unknown } from "@earendil-works/pi-schema";
import { HttpEnv } from "./env.ts";

/** skill: pick and place (motion is scripted). primitive: move_to and the gripper (the model plans every motion). */
export type ToolSet = "skill" | "primitive";

const SIGNATURES: Record<ToolSet, string> = {
	skill: "pick(block), place(x, y) or place(on=block)",
	primitive: "move_to(x, y, z), close_gripper(), open_gripper()",
};

const EXAMPLES: Record<ToolSet, string> = {
	skill: [
		"def put(block, zone):",
		'    x, y = get_scene()["zones"][zone]["center"]',
		"    return pick(block), place(x, y)",
		"",
		'print(put("purple_block", "purple_zone"))',
	].join("\n"),
	primitive: [
		"def above(block, z):",
		'    x, y, _ = get_scene()["blocks"][block]',
		"    return move_to(x, y, z)",
		"",
		'print(above("purple_block", 0.15))',
	].join("\n"),
};

/** Runs Python at once in the sim server. Functions it defines stay, so this is also how the agent makes new tools. */
function runPython(set: ToolSet): Tool {
	return {
		name: "run_python",
		description: [
			"Run a Python program on the robot now. Use it when the direct tools are not enough: loops, arithmetic on positions, or a routine you need more than once.",
			`Functions you can call: ${SIGNATURES[set]}, get_scene(). Each returns a dict. get_scene() returns the current state in the same form you are given it.`,
			"Functions you define stay for the rest of the episode: later programs can use them, and you can call each one directly as a tool. Only math can be imported.",
			"You get back the robot actions that ran, anything you print, and the error if it failed. Actions before an error have already happened.",
			`Example:\n${EXAMPLES[set]}`,
		].join("\n"),
		parameters: obj({ code: str({ description: "The Python program" }) }),
	};
}

/**
 * The actions offered for a tool set, plus run_python when `code` is on. The scene is not a tool: the loop gives it to
 * the model every step.
 */
export function tabletopTools(set: ToolSet, code: boolean): Tool[] {
	const base: Tool[] =
		set === "skill"
			? [
					{
						name: "pick",
						description:
							"Pick up a block by name with a top-down grasp and lift it to z=0.15. The block stays held. Fails if already holding a block.",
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
	return code ? [...base, runPython(set)] : base;
}

/** Reply of the sim server to run_python and to calls of functions defined in it. */
interface PythonReply {
	/** Every function the agent has defined so far. */
	functions: Record<string, { source: string; params: string[]; required: string[] }>;
	[field: string]: unknown;
}

/** A tabletop sim server. Functions the agent defines in run_python are offered as tools from the next step on. */
export class TabletopEnv extends HttpEnv {
	private fixed: Tool[] = [];

	async reset(body: JsonObject, tools: Tool[]): Promise<any> {
		this.fixed = tools;
		// The sim limits the agent's Python to the actions this episode offers.
		return super.reset({ ...body, tools: tools.map((t) => t.name) }, tools);
	}

	async act(name: string, args: JsonObject): Promise<string> {
		if (name !== "run_python" && this.fixed.some((t) => t.name === name)) return super.act(name, args);
		try {
			const { functions, ...result }: PythonReply = await this.post("/call", { tool: name, args });
			const written = Object.entries(functions)
				.filter(([fn]) => /^[A-Za-z0-9_]{1,64}$/.test(fn)) // what model APIs accept as a tool name
				.map(([fn, { source, params, required }]) => ({
					name: fn,
					description: `You wrote this function with run_python:\n${source}`,
					parameters: obj(
						Object.fromEntries(params.map((p) => [p, required.includes(p) ? unknown() : opt(unknown())])),
					),
				}));
			this.tools = [...this.fixed, ...written];
			return JSON.stringify(result);
		} catch (err) {
			return `error: ${(err as Error).message}`;
		}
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
	].join("\n");
}
