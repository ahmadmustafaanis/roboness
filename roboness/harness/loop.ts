// The Roboness agent loop: input -> reason + tool -> action -> eval the new state -> memory, until the model is done.

import {
	type Api,
	type Model,
	type Models,
	type ModelThinkingLevel,
	type ToolCall,
	validateToolCall,
} from "@earendil-works/pi-ai";
import type { Env } from "./env.ts";
import { type Keyframe, Memory } from "./memory.ts";

/** The same action with the same result this many times in a row ends the episode: the model is stuck. */
const MAX_REPEATS = 8;

export interface EpisodeSpec {
	env: Env;
	systemPrompt: string;
	instruction: string;
	/** Most actions the agent may take. */
	maxActions: number;
	timeoutMs: number;
}

/** One model reply: its reasoning, visible text and the tool calls it made. */
export interface Turn {
	thinking: string;
	text: string;
	toolCalls: Array<{ name: string; args: unknown }>;
}

export interface EpisodeRun {
	/** done: the model replied without a tool call twice in a row. stuck: it kept repeating one action. */
	stopReason: "done" | "stuck" | "action_limit" | "timeout" | "token_limit" | "error";
	error?: string;
	actions: number;
	inputTokens: number;
	outputTokens: number;
	seconds: number;
	finalText: string;
	turns: Turn[];
	keyframes: Keyframe[];
}

/** Bind a model and thinking level; the returned function runs one episode per call. */
export function createAgent(models: Models, model: Model<Api>, thinking: ModelThinkingLevel) {
	return async function runEpisode(spec: EpisodeSpec): Promise<EpisodeRun> {
		const { env } = spec;
		const memory = new Memory();
		const run: EpisodeRun = {
			stopReason: "done",
			actions: 0,
			inputTokens: 0,
			outputTokens: 0,
			seconds: 0,
			finalText: "",
			turns: [],
			keyframes: memory.keyframes,
		};
		const start = Date.now();
		const signal = AbortSignal.timeout(spec.timeoutMs);
		const finish = (stopReason: EpisodeRun["stopReason"], error?: string) => {
			run.stopReason = stopReason;
			if (error) run.error = error;
			run.seconds = (Date.now() - start) / 1000;
			return run;
		};

		// 1. Input: the task, what has happened so far, and the current state.
		let state = await env.observe();
		// The model's reply when it called no tool. It is asked once to confirm, because it may only be describing a next step.
		let closing: string | undefined;
		for (;;) {
			// 2. Reason + tool: one stateless model call; memory carries the history.
			const reply = await models.completeSimple(
				model,
				{
					systemPrompt: spec.systemPrompt,
					messages: [
						{ role: "user", content: input(spec.instruction, memory, state, closing), timestamp: Date.now() },
					],
					tools: env.tools,
				},
				{ reasoning: thinking === "off" ? undefined : thinking, signal },
			);
			run.inputTokens += reply.usage.input + reply.usage.cacheRead;
			run.outputTokens += reply.usage.output;
			const calls = reply.content.filter((c): c is ToolCall => c.type === "toolCall");
			const text = reply.content.flatMap((c) => (c.type === "text" ? [c.text] : [])).join("\n");
			run.turns.push({
				thinking: reply.content.flatMap((c) => (c.type === "thinking" ? [c.thinking] : [])).join("\n"),
				text,
				toolCalls: calls.map((c) => ({ name: c.name, args: c.arguments })),
			});
			if (reply.stopReason === "aborted") return finish("timeout");
			if (reply.stopReason === "error") return finish("error", reply.errorMessage);
			if (calls.length === 0) {
				run.finalText = text.slice(0, 500);
				if (reply.stopReason === "length") return finish("token_limit");
				if (closing !== undefined) return finish("done");
				closing = run.finalText;
				continue;
			}
			closing = undefined;

			for (const call of calls) {
				if (run.actions >= spec.maxActions) return finish("action_limit");
				// 3. Action. Arguments come from the model, so they are validated against the tool's schema first.
				let result: string;
				try {
					result = await env.act(call.name, validateToolCall(env.tools, call));
				} catch (err) {
					result = `error: ${(err as Error).message}`;
				}
				// 4. Eval: observe the new state. The next model call sees it and decides whether more is needed.
				state = await env.observe();
				// 5. Memory: keep the step as a keyframe.
				memory.add({
					step: ++run.actions,
					action: `${call.name}(${JSON.stringify(call.arguments)})`,
					result,
					state,
				});
				if (memory.repeats() >= MAX_REPEATS) return finish("stuck");
			}
		}
	};
}

function input(instruction: string, memory: Memory, state: string, closing: string | undefined): string {
	const repeats = memory.repeats();
	return [
		`Task: ${instruction}`,
		`Steps so far:\n${memory.render()}`,
		`Current state:\n${state}`,
		...(repeats > 1
			? [`Your last action gave the same result ${repeats} times in a row. Do something different, or stop.`]
			: []),
		closing === undefined
			? "First check the current state against the task. If the task is already complete, call no tool and reply with a one-line summary. Otherwise call a tool for the next action."
			: `You just replied without calling a tool: "${closing}"\nIf anything is still left to do, call a tool for it now. If the task is complete, call no tool and repeat the summary.`,
	].join("\n\n");
}
