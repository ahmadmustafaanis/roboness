// Episode memory: one keyframe per action, holding what the agent did, what came back and the state after it.

/** One step of the episode as the agent will remember it. */
export interface Keyframe {
	step: number;
	action: string;
	result: string;
	/** State observed right after the action. Kept for replay and later use (for example camera frames). */
	state: string;
}

/** Keyframes of one episode, and their rendering into the model's input. */
export class Memory {
	readonly keyframes: Keyframe[] = [];

	add(frame: Keyframe): void {
		this.keyframes.push(frame);
	}

	/** The last `limit` steps as one line each, oldest first; the current state is given separately. */
	render(limit = 40): string {
		if (this.keyframes.length === 0) return "(no steps yet)";
		const shown = this.keyframes.slice(-limit);
		const skipped = this.keyframes.length - shown.length;
		// Actions are clipped too: a define_tool action carries the whole tool body, which the tool's description repeats.
		const lines = shown.map((k) => `${k.step}. ${clip(k.action, 300)} -> ${clip(k.result, 300)}`);
		return (skipped > 0 ? [`(${skipped} earlier steps not shown)`, ...lines] : lines).join("\n");
	}
}

function clip(text: string, max: number): string {
	return text.length <= max ? text : `${text.slice(0, max)}...`;
}
