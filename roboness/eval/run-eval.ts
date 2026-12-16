/**
 * Roboness tabletop eval: run the agent loop on tabletop tasks in PyBullet and score success from sim state.
 *
 *   node roboness/eval/run-eval.ts --sims http://127.0.0.1:7000,http://127.0.0.1:7001 \
 *     --toolsets skill,primitive --seeds 5 --thinking off --out roboness/results/run.json
 *
 * Episodes are spread across the sim servers; the model server batches the concurrent requests.
 */

import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { parseArgs } from "node:util";
import type { ModelThinkingLevel } from "@earendil-works/pi-ai";
import { type HttpEnv, runPool } from "../harness/env.ts";
import { createAgent, type EpisodeRun } from "../harness/loop.ts";
import { loadModel } from "../harness/model.ts";
import { TabletopEnv, type ToolSet, tabletopPrompt, tabletopTools } from "../harness/tabletop.ts";

const TASKS = ["lift", "place_in_zone", "stack_two", "stack_three", "sort_by_color", "nearest_to_zone"];

const { values: opt } = parseArgs({
	options: {
		sims: { type: "string", default: "http://127.0.0.1:7000" },
		toolsets: { type: "string", default: "skill,primitive" },
		tasks: { type: "string", default: TASKS.join(",") },
		seeds: { type: "string", default: "5" },
		model: { type: "string", default: "vllm/Qwen3-8B" },
		thinking: { type: "string", default: "off" },
		"max-actions": { type: "string", default: "60" },
		"timeout-s": { type: "string", default: "600" },
		out: { type: "string", default: "roboness/results/run.json" },
	},
});

const thinking = opt.thinking as ModelThinkingLevel;
const { models, model } = loadModel(opt.model, join(dirname(new URL(import.meta.url).pathname), "models.json"));
const runEpisode = createAgent(models, model, thinking);

interface Episode {
	toolset: ToolSet;
	task: string;
	seed: number;
}

interface EpisodeResult extends Episode, EpisodeRun {
	instruction: string;
	success: boolean;
}

async function run(sim: HttpEnv, ep: Episode): Promise<EpisodeResult> {
	const tools = tabletopTools(ep.toolset);
	// The tool names tell the sim which base tools the agent's runtime tools may call.
	const reset = await sim.reset({ task: ep.task, seed: ep.seed, tools: tools.map((t) => t.name) }, tools);
	const result = await runEpisode({
		env: sim,
		systemPrompt: tabletopPrompt(ep.toolset),
		instruction: reset.instruction,
		maxActions: Number(opt["max-actions"]),
		timeoutMs: Number(opt["timeout-s"]) * 1000,
	});
	const { success } = await sim.check();
	return { ...ep, instruction: reset.instruction, success, ...result };
}

const episodes: Episode[] = [];
for (const toolset of opt.toolsets.split(",") as ToolSet[])
	for (const task of opt.tasks.split(","))
		for (let seed = 0; seed < Number(opt.seeds); seed++) episodes.push({ toolset, task, seed });

const results = await runPool(
	opt.sims.split(",").map((u) => new TabletopEnv(u)),
	episodes,
	run,
	(r, done, total) =>
		console.log(
			`[${done}/${total}] ${r.toolset.padEnd(9)} ${r.task.padEnd(16)} seed=${r.seed} ` +
				`${r.success ? "PASS" : "fail"} actions=${r.actions} ${r.stopReason} ${r.seconds.toFixed(0)}s`,
		),
);

const summary: Record<string, Record<string, { pass: number; n: number; actions: number; seconds: number }>> = {};
for (const r of results) {
	summary[r.toolset] ??= {};
	summary[r.toolset][r.task] ??= { pass: 0, n: 0, actions: 0, seconds: 0 };
	const s = summary[r.toolset][r.task];
	s.n++;
	s.pass += Number(r.success);
	s.actions += r.actions;
	s.seconds += r.seconds;
}
mkdirSync(dirname(opt.out), { recursive: true });
writeFileSync(
	opt.out,
	JSON.stringify({ model: opt.model, thinking, maxActions: Number(opt["max-actions"]), summary, results }, null, 1),
);
for (const [toolset, tasks] of Object.entries(summary)) {
	const total = Object.values(tasks).reduce((a, s) => ({ pass: a.pass + s.pass, n: a.n + s.n }), { pass: 0, n: 0 });
	console.log(`${toolset}: ${total.pass}/${total.n}`);
}
console.log(`wrote ${opt.out}`);
process.exit(0);
