/**
 * One agent episode on Pi: a fresh in-memory session with a given system prompt and only the given tools,
 * with a tool-call cap and a wall-clock timeout. Shared by every Roboness benchmark runner.
 */

import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
	createAgentSession,
	createExtensionRuntime,
	ModelRuntime,
	type ResourceLoader,
	SessionManager,
	SettingsManager,
	type ToolDefinition,
} from "@earendil-works/pi-coding-agent";

export type ThinkingLevel = "off" | "low" | "medium" | "high";

export interface AgentRun {
	toolCalls: number;
	stopReason: "finished" | "tool_limit" | "timeout" | "error";
	error?: string;
	inputTokens: number;
	outputTokens: number;
	seconds: number;
	finalText: string;
	trace: Array<{ tool: string; args: unknown }>;
	/** Each assistant message in order: its reasoning, visible text and the tool calls it made. */
	turns: Array<{ thinking: string; text: string; toolCalls: Array<{ name: string; args: unknown }> }>;
}

export interface EpisodeSpec {
	systemPrompt: string;
	tools: ToolDefinition[];
	prompt: string;
	maxToolCalls: number;
	timeoutMs: number;
}

/** Resolve the model once; the returned function runs one episode per call. */
export async function createAgentRunner(modelsPath: string, modelRef: string, thinkingLevel: ThinkingLevel) {
	const agentDir = mkdtempSync(join(tmpdir(), "roboness-"));
	const modelRuntime = await ModelRuntime.create({ authPath: join(agentDir, "auth.json"), modelsPath });
	const [provider, modelId] = modelRef.split("/");
	const model = modelRuntime.getModel(provider, modelId);
	if (!model) throw new Error(`model ${modelRef} not found in ${modelsPath}`);

	return async function runAgent(spec: EpisodeSpec): Promise<AgentRun> {
		const { session } = await createAgentSession({
			cwd: agentDir,
			agentDir,
			model,
			thinkingLevel,
			modelRuntime,
			resourceLoader: promptOnlyLoader(spec.systemPrompt),
			noTools: "builtin",
			customTools: spec.tools,
			sessionManager: SessionManager.inMemory(agentDir),
			settingsManager: SettingsManager.inMemory({ compaction: { enabled: false }, retry: { enabled: true, maxRetries: 2 } }),
		});
		const run: AgentRun = {
			toolCalls: 0,
			stopReason: "finished",
			inputTokens: 0,
			outputTokens: 0,
			seconds: 0,
			finalText: "",
			trace: [],
			turns: [],
		};
		const start = Date.now();
		session.subscribe((event: any) => {
			if (event.type === "tool_execution_start") {
				run.toolCalls++;
				run.trace.push({ tool: event.toolName, args: event.args });
				if (run.toolCalls > spec.maxToolCalls && run.stopReason === "finished") {
					run.stopReason = "tool_limit";
					void session.abort();
				}
			} else if (event.type === "message_end" && event.message?.role === "assistant") {
				const content: any[] = event.message.content ?? [];
				run.turns.push({
					thinking: content.filter((c) => c.type === "thinking").map((c) => c.thinking).join("\n"),
					text: content.filter((c) => c.type === "text").map((c) => c.text).join("\n"),
					toolCalls: content.filter((c) => c.type === "toolCall").map((c) => ({ name: c.name, args: c.arguments })),
				});
				if (event.message.usage) {
					run.inputTokens += event.message.usage.input + (event.message.usage.cacheRead ?? 0);
					run.outputTokens += event.message.usage.output;
				}
			}
		});
		const timer = setTimeout(() => {
			if (run.stopReason === "finished") run.stopReason = "timeout";
			void session.abort();
		}, spec.timeoutMs);
		try {
			await session.prompt(spec.prompt);
		} catch (err) {
			if (run.stopReason === "finished") {
				run.stopReason = "error";
				run.error = (err as Error).message;
			}
		} finally {
			clearTimeout(timer);
			run.finalText = (session.getLastAssistantText() ?? "").slice(0, 500);
			session.dispose();
		}
		run.seconds = (Date.now() - start) / 1000;
		return run;
	};
}

/** No discovery: no extensions, skills, prompt templates or context files, just the given system prompt. */
function promptOnlyLoader(prompt: string): ResourceLoader {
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

/** Run items across workers (one per environment server), logging each result as it lands. */
export async function runPool<W, I, R>(
	workers: W[],
	items: I[],
	run: (worker: W, item: I) => Promise<R>,
	log: (result: R, done: number, total: number) => void,
): Promise<R[]> {
	const queue = [...items];
	const results: R[] = [];
	await Promise.all(
		workers.map(async (worker) => {
			for (let item = queue.shift(); item !== undefined; item = queue.shift()) {
				const r = await run(worker, item);
				results.push(r);
				log(r, results.length, items.length);
			}
		}),
	);
	return results;
}
