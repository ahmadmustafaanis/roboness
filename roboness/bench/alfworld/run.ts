/**
 * ALFWorld (text) benchmark on the Roboness loop: every game of a split, success = the game's own `won` flag.
 *
 *   node roboness/bench/alfworld/run.ts --envs http://127.0.0.1:7100,... --split valid_unseen --limit 134 \
 *     --thinking off --out roboness/results/alfworld_qwen3-8b_thinking-off.json
 */

import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { parseArgs } from "node:util";
import type { ModelThinkingLevel } from "@earendil-works/pi-ai";
import { ALFWORLD_PROMPT, ALFWORLD_TOOLS } from "../../harness/alfworld.ts";
import { HttpEnv, runPool } from "../../harness/env.ts";
import { createAgent, type EpisodeRun } from "../../harness/loop.ts";
import { loadModel } from "../../harness/model.ts";

const { values: opt } = parseArgs({
	options: {
		envs: { type: "string", default: "http://127.0.0.1:7100" },
		split: { type: "string", default: "valid_unseen" },
		limit: { type: "string", default: "134" },
		model: { type: "string", default: "vllm/Qwen3-8B" },
		thinking: { type: "string", default: "off" },
		"max-actions": { type: "string", default: "60" },
		"timeout-s": { type: "string", default: "900" },
		out: { type: "string", default: "roboness/results/alfworld.json" },
	},
});

const thinking = opt.thinking as ModelThinkingLevel;
const here = dirname(new URL(import.meta.url).pathname);
const { models, model } = loadModel(opt.model, join(here, "../../eval/models.json"));
const runEpisode = createAgent(models, model, thinking);

interface GameResult extends EpisodeRun {
	index: number;
	game: string;
	taskType: string;
	success: boolean;
	envSteps: number;
}

async function runGame(env: HttpEnv, index: number): Promise<GameResult> {
	const reset = await env.reset({ split: opt.split, index }, ALFWORLD_TOOLS);
	const result = await runEpisode({
		env,
		systemPrompt: ALFWORLD_PROMPT,
		instruction: reset.intro,
		maxActions: Number(opt["max-actions"]),
		timeoutMs: Number(opt["timeout-s"]) * 1000,
	});
	const check = await env.check();
	return {
		index,
		game: reset.game,
		taskType: reset.task_type,
		success: check.success,
		envSteps: check.steps,
		...result,
	};
}

const indices = Array.from({ length: Number(opt.limit) }, (_, i) => i);
const results = await runPool(
	opt.envs.split(",").map((u) => new HttpEnv(u)),
	indices,
	runGame,
	(r, done, total) =>
		console.log(
			`[${done}/${total}] #${r.index} ${r.taskType.padEnd(30)} ${r.success ? "PASS" : "fail"} ` +
				`steps=${r.envSteps} actions=${r.actions} ${r.stopReason} ${r.seconds.toFixed(0)}s`,
		),
);
results.sort((a, b) => a.index - b.index);

const byType: Record<string, { pass: number; n: number }> = {};
for (const r of results) {
	byType[r.taskType] ??= { pass: 0, n: 0 };
	const s = byType[r.taskType];
	s.n++;
	s.pass += Number(r.success);
}
const pass = results.filter((r) => r.success).length;
mkdirSync(dirname(opt.out), { recursive: true });
writeFileSync(
	opt.out,
	JSON.stringify(
		{ benchmark: `alfworld/${opt.split}`, model: opt.model, thinking, pass, n: results.length, byType, results },
		null,
		1,
	),
);
for (const [t, s] of Object.entries(byType)) console.log(`${t.padEnd(32)} ${s.pass}/${s.n}`);
console.log(`total ${pass}/${results.length} (${((100 * pass) / results.length).toFixed(1)}%)\nwrote ${opt.out}`);
process.exit(0);
