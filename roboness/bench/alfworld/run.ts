/**
 * ALFWorld (text) benchmark on the Pi harness: every game of a split, one Pi session per game, success = the
 * game's own `won` flag.
 *
 *   node roboness/bench/alfworld/run.ts --envs http://127.0.0.1:7100,... --split valid_unseen --limit 134 \
 *     --thinking off --out roboness/results/alfworld_qwen3-8b_thinking-off.json
 */

import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { parseArgs } from "node:util";
import { type AgentRun, createAgentRunner, runPool, type ThinkingLevel } from "../../harness/agent-run.ts";
import { ALFWORLD_SYSTEM_PROMPT, alfworldTools } from "../../harness/alfworld-tools.ts";
import { SimClient } from "../../harness/robot-tools.ts";

const { values: opt } = parseArgs({
	options: {
		envs: { type: "string", default: "http://127.0.0.1:7100" },
		split: { type: "string", default: "valid_unseen" },
		limit: { type: "string", default: "134" },
		model: { type: "string", default: "vllm/Qwen3-8B" },
		thinking: { type: "string", default: "off" },
		"max-tool-calls": { type: "string", default: "120" },
		"timeout-s": { type: "string", default: "900" },
		out: { type: "string", default: "roboness/results/alfworld.json" },
	},
});

const thinkingLevel = opt.thinking as ThinkingLevel;
const here = dirname(new URL(import.meta.url).pathname);
const runAgent = await createAgentRunner(join(here, "../../eval/models.json"), opt.model, thinkingLevel);

interface GameResult extends AgentRun {
	index: number;
	game: string;
	taskType: string;
	success: boolean;
	envSteps: number;
}

async function runGame(env: SimClient, index: number): Promise<GameResult> {
	const reset = await env.post("/reset", { split: opt.split, index });
	const run = await runAgent({
		systemPrompt: ALFWORLD_SYSTEM_PROMPT,
		tools: alfworldTools(env),
		prompt: reset.intro,
		maxToolCalls: Number(opt["max-tool-calls"]),
		timeoutMs: Number(opt["timeout-s"]) * 1000,
	});
	const check = await env.post("/check");
	return { index, game: reset.game, taskType: reset.task_type, success: check.success, envSteps: check.steps, ...run };
}

const indices = Array.from({ length: Number(opt.limit) }, (_, i) => i);
const results = await runPool(
	opt.envs.split(",").map((u) => new SimClient(u)),
	indices,
	runGame,
	(r, done, total) =>
		console.log(
			`[${done}/${total}] #${r.index} ${r.taskType.padEnd(30)} ${r.success ? "PASS" : "fail"} ` +
				`steps=${r.envSteps} calls=${r.toolCalls} ${r.stopReason} ${r.seconds.toFixed(0)}s`,
		),
);
results.sort((a, b) => a.index - b.index);

const byType: Record<string, { pass: number; n: number }> = {};
for (const r of results) {
	const s = (byType[r.taskType] ??= { pass: 0, n: 0 });
	s.n++;
	s.pass += Number(r.success);
}
const pass = results.filter((r) => r.success).length;
mkdirSync(dirname(opt.out), { recursive: true });
writeFileSync(
	opt.out,
	JSON.stringify(
		{ benchmark: `alfworld/${opt.split}`, model: opt.model, thinking: thinkingLevel, pass, n: results.length, byType, results },
		null,
		1,
	),
);
for (const [t, s] of Object.entries(byType)) console.log(`${t.padEnd(32)} ${s.pass}/${s.n}`);
console.log(`total ${pass}/${results.length} (${((100 * pass) / results.length).toFixed(1)}%)\nwrote ${opt.out}`);
process.exit(0);
