# Which agent harness to build on

Researched 2026-12-06. Goal: find the nanoGPT (or Chromium) of agent harnesses, meaning a base worth building a new harness on.

## Two different questions

- **nanoGPT-style**: small enough to read in an afternoon, own every line, and grow it yourself.
- **Chromium-style**: a production engine that other products are built on top of, so you fork or embed it and put your own product around it.

Each question has its own clear answer.

## The answers

| Role | Pick | Why |
|---|---|---|
| nanoGPT | **mini-swe-agent** (SWE-agent team, Princeton/Stanford), Python, MIT | Core agent is about 100 lines, plus about 100 more for the env, model and run script. Bash is its only tool and it doesn't need the tool-calling API, so it works with any model. It reports over 74% on SWE-bench Verified, which shows the minimal loop is good enough. Used as a baseline in research papers. |
| Chromium | **Pi** (`pi-mono`, Mario Zechner), TypeScript, MIT | Built in layers: `pi-agent-core` is the runtime (tool calling, state), and the coding CLI sits on top of it. It has 4 tools (read, write, edit, bash) and no MCP by design. OpenClaw is built on Pi, the same way browsers are built on Chromium. Oh My Pi is a more complete fork of it. |

## Other candidates considered

- **Terminus / Terminus 2** (Terminal-Bench): its only tool is a tmux session it sends keystrokes to. It's the reference harness for Terminal-Bench, and a good choice if you'll evaluate on that benchmark. KIRA is a fork that adds native tool calls.
- **OpenCode** (MIT, provider-agnostic, very popular): a full product with TUI, desktop, IDE and SDK. Closer to Firefox than Chromium, because it's too large to start from unless you want all of it.
- **Codex CLI** (Rust, open source): good engineering, but built around OpenAI.
- **OpenHands Software Agent SDK**: an SDK plus a GUI. A good fit if you want a hosted or sandboxed SDK more than a terminal harness.
- **CoreCoder / NanoCoder** (~1k lines of Python, described as "nanoGPT for coding agents"): a community project. It claims to copy patterns from the leaked Claude Code source, so its provenance is risky. Avoid.
- **Aider**: reportedly no commits since May 2026.

## Recommendation for Roboness

1. **Learning, research, or RL training** (where you need a clean loop and trajectories): start from **mini-swe-agent**. Read it, then rewrite it as your own ~200-line core.
2. **Shipping a product harness fast**: build on **`pi-agent-core`** and write your own shell around it, the way OpenClaw did.
3. A common hybrid: write your own small core based on mini-swe-agent, and copy Pi's extension and session design once you need it.

## Sources

- https://github.com/SWE-agent/mini-swe-agent
- https://lucumr.pocoo.org/2026/1/31/pi/
- https://www.eweek.com/news/openclaw-pi-coding-agent-ai-tools-neuron/
- https://www.tbench.ai/terminus
- https://www.critique.sh/blog/open-source-coding-harness-comparison-2026
- https://www.truefoundry.com/blog/best-open-source-agent-harness
- https://github.com/he-yufeng/CoreCoder
