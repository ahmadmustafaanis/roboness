// An environment the agent acts in, and the HTTP client for Roboness's Python env servers (sim and ALFWorld).

import type { JsonObject, Tool } from "@earendil-works/pi-ai";

/** What the loop needs from an environment: the actions it offers, its current state and a way to act. */
export interface Env {
	tools: Tool[];
	/** Current state as text, given to the model at every step. */
	observe(): Promise<string>;
	/** Run one validated action and return its result as text. Errors come back as text so the model can react. */
	act(name: string, args: JsonObject): Promise<string>;
}

/**
 * Client for an env server. Every server speaks the same protocol:
 * POST /reset (task-specific body), /observe, /call {tool, args}, /check.
 */
export class HttpEnv implements Env {
	readonly url: string;
	tools: Tool[] = [];

	constructor(url: string) {
		this.url = url;
	}

	/** Start a new episode on the server, offering the given tools to the model. */
	async reset(body: JsonObject, tools: Tool[]): Promise<any> {
		this.tools = tools;
		return this.post("/reset", body);
	}

	async observe(): Promise<string> {
		return JSON.stringify(await this.post("/observe"));
	}

	async act(name: string, args: JsonObject): Promise<string> {
		try {
			return JSON.stringify(await this.post("/call", { tool: name, args }));
		} catch (err) {
			return `error: ${(err as Error).message}`;
		}
	}

	/** The benchmark's verdict, read from env state. The agent never sees it. */
	async check(): Promise<any> {
		return this.post("/check");
	}

	protected async post(path: string, body: JsonObject = {}): Promise<any> {
		const res = await fetch(`${this.url}${path}`, {
			method: "POST",
			headers: { "content-type": "application/json" },
			body: JSON.stringify(body),
		});
		const data: any = await res.json(); // wire input from the env server
		if (!res.ok) throw new Error(data.error ?? `env returned ${res.status}`);
		return data;
	}
}

/** Run items across envs (one worker per env server), logging each result as it lands. */
export async function runPool<I, R>(
	envs: HttpEnv[],
	items: I[],
	run: (env: HttpEnv, item: I) => Promise<R>,
	log: (result: R, done: number, total: number) => void,
): Promise<R[]> {
	const queue = [...items];
	const results: R[] = [];
	await Promise.all(
		envs.map(async (env) => {
			for (let item = queue.shift(); item !== undefined; item = queue.shift()) {
				const r = await run(env, item);
				results.push(r);
				log(r, results.length, items.length);
			}
		}),
	);
	return results;
}
