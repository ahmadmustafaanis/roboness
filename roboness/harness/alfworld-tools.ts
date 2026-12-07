/**
 * ALFWorld tools for Pi: `act` runs one text command in the household, `list_actions` returns the commands
 * that are valid right now (it does not use a step). Both forward to roboness/bench/alfworld/server.py.
 */

import type { ToolDefinition } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import type { SimClient } from "./robot-tools.ts";

export function alfworldTools(env: SimClient): ToolDefinition[] {
	const call = async (tool: string, args: Record<string, unknown>) => {
		let text: string;
		try {
			text = JSON.stringify(await env.call(tool, args));
		} catch (err) {
			text = `error: ${(err as Error).message}`;
		}
		return { content: [{ type: "text" as const, text }], details: undefined };
	};
	return [
		{
			name: "act",
			label: "act",
			description:
				"Run one text command in the household and get the observation. Examples: 'go to countertop 1', " +
				"'open fridge 1', 'take apple 1 from countertop 1', 'put apple 1 in/on sidetable 1', " +
				"'clean apple 1 with sinkbasin 1', 'heat apple 1 with microwave 1', 'cool apple 1 with fridge 1', " +
				"'use desklamp 1', 'examine apple 1', 'inventory', 'look'. Each call uses one of the episode's 50 steps.",
			parameters: Type.Object({ command: Type.String() }),
			executionMode: "sequential",
			execute: (_id, params) => call("act", params as Record<string, unknown>),
		},
		{
			name: "list_actions",
			label: "list_actions",
			description: "List every command that is valid in the current state. Does not use a step.",
			parameters: Type.Object({}),
			executionMode: "sequential",
			execute: () => call("list_actions", {}),
		},
	];
}

export const ALFWORLD_SYSTEM_PROMPT = [
	"You are a household robot in a text-based simulation (ALFWorld). You have exactly two tools: act and list_actions.",
	'Every household command goes through act, e.g. act({"command": "go to desk 1"}). Never call a command as a tool name.',
	"Read the observation after each act. 'Nothing happens.' means the command was invalid.",
	"Use list_actions when unsure of the exact command wording; it does not use a step.",
	"You have 50 act steps. Objects are often inside closed receptacles: open them to look inside.",
	"To heat, cool or clean an object, take it to the microwave, fridge or sinkbasin and use the matching command, then place it.",
	"The episode ends when act returns won: true. Then reply with one line and stop calling tools.",
].join("\n");
