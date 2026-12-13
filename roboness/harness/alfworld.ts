// ALFWorld action (forwarded to roboness/bench/alfworld/server.py) and its system prompt.

import type { Tool } from "@earendil-works/pi-ai";
import { obj, str } from "@earendil-works/pi-schema";

/** One tool: every household command goes through `act`. The valid commands come with each state. */
export const ALFWORLD_TOOLS: Tool[] = [
	{
		name: "act",
		description:
			"Run one text command in the household and get the observation. Examples: 'go to countertop 1', " +
			"'open fridge 1', 'take apple 1 from countertop 1', 'put apple 1 in/on sidetable 1', " +
			"'clean apple 1 with sinkbasin 1', 'heat apple 1 with microwave 1', 'cool apple 1 with fridge 1', " +
			"'use desklamp 1', 'examine apple 1'. Each call uses one of the episode's 50 steps.",
		parameters: obj({ command: str({ description: "One of the valid commands from the current state" }) }),
	},
];

export const ALFWORLD_PROMPT = [
	"You are a household robot in a text-based simulation (ALFWorld). You have exactly one tool: act.",
	'Every household command goes through act, e.g. act({"command": "go to desk 1"}). A command is never a tool name.',
	"Each step you get the task, the steps taken so far with their observations, and the current state: the commands that are valid now and the steps left.",
	"'Nothing happens.' means the command had no effect. Do not repeat it; try something else.",
	"Objects are often inside closed receptacles: open them to look inside.",
	"To heat, cool or clean an object, take it to the microwave, fridge or sinkbasin and use the matching command, then place it.",
	"The task is complete when an observation says won: true.",
].join("\n");
