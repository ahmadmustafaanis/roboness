/**
 * Roboness tabletop eval: run the Pi agent loop on tabletop tasks in PyBullet and score success from sim state.
 *
 *   node roboness/eval/run-eval.ts --sims http://127.0.0.1:7000,http://127.0.0.1:7001 \
 *     --toolsets skill,primitive --seeds 5 --thinking off --out roboness/results/run.json
 *
 * One Pi session per episode, no built-in coding tools, only the robot tools. Episodes are spread across the
 * sim servers; the model server batches the concurrent requests.
 */

import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { parseArgs } from "node:util";
import { type AgentRun, createAgentRunner, runPool, type ThinkingLevel } from "../harness/agent-run.ts";
import { robotTools, SimClient, systemPrompt, type ToolSet } from "../harness/robot-tools.ts";

const TASKS = ["lift", "place_in_zone", "stack_two", "stack_three", "sort_by_color", "nearest_to_zone"];

const { values: opt } = parseArgs({
	options: {
		sims: { type: "string", default: "http://127.0.0.1:7000" },
		toolsets: { type: "string", default: "skill,primitive" },
		tasks: { type: "string", default: TASKS.join(",") },
		seeds: { type: "string", default: "5" },
		model: { type: "string", default: "vllm/Qwen3-8B" },
		thinking: { type: "string", default: "off" },
		"max-tool-calls": { type: "string", default: "60" },
		"timeout-s": { type: "string", default: "600" },
		out: { type: "string", default: "roboness/results/run.json" },
	},
});

const thinkingLevel = opt.thinking as ThinkingLevel;
const maxToolCalls = Number(opt["max-tool-calls"]);
const runAgent = await createAgentRunner(
	join(dirname(new URL(import.meta.url).pathname), "models.json"),
	opt.model,
	thinkingLevel,
);

interface Episode {
	toolset: ToolSet;
	task: string;
	seed: number;
}

interface EpisodeResult extends Episode, AgentRun {
	instruction: string;
	success: boolean;
}

async function runEpisode(sim: SimClient, ep: Episode): Promise<EpisodeResult> {
	const reset = await sim.post("/reset", { task: ep.task, seed: ep.seed });
	const run = await runAgent({
		systemPrompt: systemPrompt(ep.toolset),
		tools: robotTools(sim, ep.toolset),
		prompt: reset.instruction,
		maxToolCalls,
		timeoutMs: Number(opt["timeout-s"]) * 1000,
	});
	const { success } = await sim.post("/check");
	return { ...ep, instruction: reset.instruction, success, ...run };
}

const episodes: Episode[] = [];
for (const toolset of opt.toolsets.split(",") as ToolSet[])
	for (const task of opt.tasks.split(","))
		for (let seed = 0; seed < Number(opt.seeds); seed++) episodes.push({ toolset, task, seed });

const results = await runPool(
	opt.sims.split(",").map((u) => new SimClient(u)),
	episodes,
	runEpisode,
	(r, done, total) =>
		console.log(
			`[${done}/${total}] ${r.toolset.padEnd(9)} ${r.task.padEnd(16)} seed=${r.seed} ` +
				`${r.success ? "PASS" : "fail"} calls=${r.toolCalls} ${r.stopReason} ${r.seconds.toFixed(0)}s`,
		),
);

const summary: Record<string, Record<string, { pass: number; n: number; calls: number; seconds: number }>> = {};
for (const r of results) {
	summary[r.toolset] ??= {};
	const s = (summary[r.toolset][r.task] ??= { pass: 0, n: 0, calls: 0, seconds: 0 });
	s.n++;
	s.pass += Number(r.success);
	s.calls += r.toolCalls;
	s.seconds += r.seconds;
}
mkdirSync(dirname(opt.out), { recursive: true });
writeFileSync(
	opt.out,
	JSON.stringify({ model: opt.model, thinking: thinkingLevel, maxToolCalls, summary, results }, null, 1),
);
for (const [toolset, tasks] of Object.entries(summary)) {
	const total = Object.values(tasks).reduce((a, s) => ({ pass: a.pass + s.pass, n: a.n + s.n }), { pass: 0, n: 0 });
	console.log(`${toolset}: ${total.pass}/${total.n}`);
}
console.log(`wrote ${opt.out}`);
process.exit(0);
