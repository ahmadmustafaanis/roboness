/**
 * Roboness eval: run the Pi agent loop on tabletop tasks in PyBullet and score success from sim state.
 *
 *   node roboness/eval/run-eval.ts --sims http://127.0.0.1:7000,http://127.0.0.1:7001 \
 *     --toolsets skill,primitive --seeds 5 --thinking off --out roboness/results/run.json
 *
 * One Pi session per episode, no built-in coding tools, only the robot tools. Episodes are spread across the
 * sim servers; the model server batches the concurrent requests.
 */

import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { parseArgs } from "node:util";
import {
	createAgentSession,
	createExtensionRuntime,
	ModelRuntime,
	type ResourceLoader,
	SessionManager,
	SettingsManager,
} from "@earendil-works/pi-coding-agent";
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

const here = dirname(new URL(import.meta.url).pathname);
const agentDir = mkdtempSync(join(tmpdir(), "roboness-"));
const modelRuntime = await ModelRuntime.create({
	authPath: join(agentDir, "auth.json"),
	modelsPath: join(here, "models.json"),
});
const [provider, modelId] = opt.model.split("/");
const model = modelRuntime.getModel(provider, modelId);
if (!model) throw new Error(`model ${opt.model} not found in models.json`);
const thinkingLevel = opt.thinking as "off" | "low" | "medium" | "high";
const maxToolCalls = Number(opt["max-tool-calls"]);
const timeoutMs = Number(opt["timeout-s"]) * 1000;

function loaderFor(prompt: string): ResourceLoader {
	return {
		getExtensions: () => ({ extensions: [], errors: [], runtime: createExtensionRuntime() }),
		getSkills: () => ({ skills: [], diagnostics: [] }),
		getPrompts: () => ({ prompts: [], diagnostics: [] }),
		getThemes: () => ({ themes: [], diagnostics: [] }),
		getAgentsFiles: () => ({ agentsFiles: [] }),
		getSystemPrompt: () => prompt,
		getSystemPromptSource: () => undefined,
		getAppendSystemPrompt: () => [],
		getAppendSystemPromptSources: () => [],
		extendResources: () => {},
		reload: async () => {},
	};
}

interface Episode {
	toolset: ToolSet;
	task: string;
	seed: number;
}

interface EpisodeResult extends Episode {
	instruction: string;
	success: boolean;
	toolCalls: number;
	stopReason: "finished" | "tool_limit" | "timeout" | "error";
	error?: string;
	inputTokens: number;
	outputTokens: number;
	seconds: number;
	finalText: string;
	trace: Array<{ tool: string; args: unknown }>;
}

async function runEpisode(sim: SimClient, ep: Episode): Promise<EpisodeResult> {
	const reset = await sim.post("/reset", { task: ep.task, seed: ep.seed });
	const { session } = await createAgentSession({
		cwd: agentDir,
		agentDir,
		model,
		thinkingLevel,
		modelRuntime,
		resourceLoader: loaderFor(systemPrompt(ep.toolset)),
		noTools: "builtin",
		customTools: robotTools(sim, ep.toolset),
		sessionManager: SessionManager.inMemory(agentDir),
		settingsManager: SettingsManager.inMemory({ compaction: { enabled: false }, retry: { enabled: true, maxRetries: 2 } }),
	});
	const result: EpisodeResult = {
		...ep,
		instruction: reset.instruction,
		success: false,
		toolCalls: 0,
		stopReason: "finished",
		inputTokens: 0,
		outputTokens: 0,
		seconds: 0,
		finalText: "",
		trace: [],
	};
	const start = Date.now();
	session.subscribe((event: any) => {
		if (event.type === "tool_execution_start") {
			result.toolCalls++;
			result.trace.push({ tool: event.toolName, args: event.args });
			if (result.toolCalls > maxToolCalls && result.stopReason === "finished") {
				result.stopReason = "tool_limit";
				void session.abort();
			}
		} else if (event.type === "message_end" && event.message?.role === "assistant" && event.message.usage) {
			result.inputTokens += event.message.usage.input + (event.message.usage.cacheRead ?? 0);
			result.outputTokens += event.message.usage.output;
		}
	});
	const timer = setTimeout(() => {
		if (result.stopReason === "finished") result.stopReason = "timeout";
		void session.abort();
	}, timeoutMs);
	try {
		await session.prompt(reset.instruction);
	} catch (err) {
		if (result.stopReason === "finished") {
			result.stopReason = "error";
			result.error = (err as Error).message;
		}
	} finally {
		clearTimeout(timer);
		result.finalText = (session.getLastAssistantText() ?? "").slice(0, 500);
		session.dispose();
	}
	result.seconds = (Date.now() - start) / 1000;
	result.success = (await sim.post("/check")).success;
	return result;
}

const episodes: Episode[] = [];
for (const toolset of opt.toolsets.split(",") as ToolSet[])
	for (const task of opt.tasks.split(","))
		for (let seed = 0; seed < Number(opt.seeds); seed++) episodes.push({ toolset, task, seed });

const results: EpisodeResult[] = [];
const queue = [...episodes];
const sims = opt.sims.split(",").map((u) => new SimClient(u));
await Promise.all(
	sims.map(async (sim) => {
		for (let ep = queue.shift(); ep; ep = queue.shift()) {
			const r = await runEpisode(sim, ep);
			results.push(r);
			console.log(
				`[${results.length}/${episodes.length}] ${r.toolset.padEnd(9)} ${r.task.padEnd(16)} seed=${r.seed} ` +
					`${r.success ? "PASS" : "fail"} calls=${r.toolCalls} ${r.stopReason} ${r.seconds.toFixed(0)}s`,
			);
		}
	}),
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
