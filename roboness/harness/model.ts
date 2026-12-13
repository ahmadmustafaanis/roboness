// Model lookup: local OpenAI-compatible servers from models.json, everything else from pi-ai's built-in providers.

import { readFileSync } from "node:fs";
import { type Api, createModels, createProvider, type Model, type Models } from "@earendil-works/pi-ai";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import { builtinModels } from "@earendil-works/pi-ai/providers/all";

/** A local provider entry in models.json: one OpenAI-compatible server and the models it serves. */
interface LocalProvider {
	baseUrl: string;
	compat?: Model<"openai-completions">["compat"];
	models: Array<Pick<Model<"openai-completions">, "id" | "reasoning" | "contextWindow" | "maxTokens">>;
}

/**
 * Resolve "provider/model". Providers listed in models.json are local, keyless servers; any other provider is
 * one of pi-ai's built-ins (Anthropic, OpenAI, Google, ...), authenticated from its usual environment variable.
 */
export function loadModel(ref: string, modelsPath: string): { models: Models; model: Model<Api> } {
	const [providerId, modelId] = ref.split("/", 2);
	const local: Record<string, LocalProvider> = JSON.parse(readFileSync(modelsPath, "utf8")).providers;
	const entry = local[providerId];
	if (!entry) {
		const models = builtinModels();
		const model = models.getModel(providerId, modelId);
		if (!model) throw new Error(`unknown model ${ref}`);
		return { models, model };
	}
	const models = createModels();
	models.setProvider(
		createProvider({
			id: providerId,
			baseUrl: entry.baseUrl,
			// The OpenAI client requires some key; local servers ignore it.
			auth: { apiKey: { name: providerId, resolve: async () => ({ auth: { apiKey: "local" } }) } },
			models: entry.models.map((m) => ({
				...m,
				name: m.id,
				api: "openai-completions" as const,
				provider: providerId,
				baseUrl: entry.baseUrl,
				input: ["text" as const],
				cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
				compat: entry.compat,
			})),
			api: openAICompletionsApi(),
		}),
	);
	const model = models.getModel(providerId, modelId);
	if (!model) throw new Error(`model ${modelId} not listed under ${providerId} in ${modelsPath}`);
	return { models, model };
}
