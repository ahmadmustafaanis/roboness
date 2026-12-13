# Development Rules

## Conversational Style

- Keep answers short and concise
- No emojis in commits, issues, PR comments, or code
- No fluff or cheerful filler text
- Technical prose only, be direct
- Use concise, clear, simple language. Define unavoidable jargon before using it.
- Explain non-trivial designs and problems as: problem, concrete example or short trace, then solution.
- When the user asks a question, answer it first before making edits or running implementation commands.
- When responding to user feedback or an analysis, explicitly say whether you agree or disagree before saying what you changed.

## Layout

- `roboness/`: the robotics harness (agent loop, envs, evals). This is where new work goes.
- `packages/ai`, `packages/schema`, `packages/telemetry`: Pi's model layer (`pi-ai`) and its two dependencies, kept from [earendil-works/pi](https://github.com/earendil-works/pi). Change them only when the harness needs it.

## Code Quality

- Read files in full before wide-ranging changes and before editing files you have not fully inspected.
- No `any` unless absolutely necessary (env server JSON replies are the exception).
- Tagged unions with a `kind` (or `type`) field for states and results; never tell union members apart with `in`.
- Validate only at trust boundaries: model output (tool arguments), env server replies, CLI input.
- Inline single-line helpers that have only one call site.
- Check node_modules for external API types; don't guess.
- No inline imports (`await import()`, `import("pkg").Type`). Top-level imports only.
- Use only erasable TypeScript syntax (Node strip-only mode): no parameter properties, `enum`, `namespace`.
- Never modify `packages/ai/src/models.generated.ts` directly; update `packages/ai/catalog/` and regenerate.
- Always ask before removing functionality or code that appears intentional.

## Commands

- After code changes: `npm run check` (full output). Fix all errors and warnings before committing.
- `npm run build` builds the kept Pi packages to `dist/`; the harness imports them from there.
- Never run `npm test` unless requested by the user.
- For ad-hoc scripts, write them to a temp file, run, remove when done.
- Never commit unless the user asks.

## Dependency and Install Security

- Treat npm dep and lockfile changes as reviewed code. Direct registry deps stay pinned to exact versions.
- Install with `npm install --ignore-scripts` / `npm ci --ignore-scripts`. Don't run lifecycle scripts unless the user asks.

## Git

- Only commit files you changed. Stage explicit paths; never `git add -A` / `git add .`.
- Never run `git reset --hard`, `git checkout .`, `git clean -fd`, `git stash`, `git commit --no-verify`. Never force push.
- Message format: `{feat,fix,docs}[(scope)]: <message>`.
- Never add Claude or AI attribution to commits or PRs: no `Co-Authored-By: Claude` trailer, no "Generated with Claude Code" line. `.claude/settings.json` turns Claude Code's attribution off.
