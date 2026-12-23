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

	/** How many times in a row the latest action came back with the same result. */
	repeats(): number {
		const last = this.keyframes.at(-1);
		if (last === undefined) return 0;
		const other = this.keyframes.findLastIndex((k) => !sameStep(k, last));
		return this.keyframes.length - 1 - other;
	}

	/**
	 * The last `limit` steps, oldest first; the current state is given separately. Repeats of a step share one line. The
	 * latest step is shown almost whole, because the model needs its code and error to fix a failed program.
	 */
	render(limit = 40): string {
		if (this.keyframes.length === 0) return "(no steps yet)";
		const shown = this.keyframes.slice(-limit);
		const skipped = this.keyframes.length - shown.length;
		const lines = skipped > 0 ? [`(${skipped} earlier steps not shown)`] : [];
		for (let i = 0; i < shown.length; ) {
			let end = i;
			while (end + 1 < shown.length && sameStep(shown[i], shown[end + 1])) end++;
			const max = end === shown.length - 1 ? 2000 : 300;
			const k = shown[i];
			const line = `${clip(k.action, max)} -> ${clip(k.result, max)}`;
			lines.push(
				end === i
					? `${k.step}. ${line}`
					: `${k.step}-${shown[end].step}. ${line} (${end - i + 1} times, same result each time)`,
			);
			i = end + 1;
		}
		return lines.join("\n");
	}
}

function sameStep(a: Keyframe, b: Keyframe): boolean {
	return a.action === b.action && a.result === b.result;
}

function clip(text: string, max: number): string {
	return text.length <= max ? text : `${text.slice(0, max)}...`;
}
