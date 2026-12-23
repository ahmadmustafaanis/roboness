# Roboness

An agent harness for robotics.

## The loop

[`roboness/harness/loop.ts`](roboness/harness/loop.ts) runs one episode:

1. **Input**: the task, the steps so far (from memory) and the current state.
2. **Reason + tool**: one model call. The model thinks (if thinking is on) and calls a tool, or calls none when it judges the task done.
3. **Action**: the tool call's arguments are validated against its schema, then run in the env.
4. **Eval**: the env is observed again. The next model call sees this new state and decides whether more is needed.
5. **Memory**: the step is stored as a keyframe (action, result, state after it). Memory is what carries history: each model call is stateless.

The loop stops when the model calls no tool twice in a row (after the first time it is asked to confirm), when it gets the same result from the same action 8 times in a row, or at an action cap or timeout. Success is read from env state by the benchmark, never shown to the agent.

## Tools

The tabletop env offers one of two fixed tool sets, plus `run_python`. The scene is not a tool: the loop gives it to the model every step.

| tool set | tools |
|---|---|
| `skill` | `pick(block)`, `place(x, y \| on)`, `run_python(code)` |
| `primitive` | `move_to(x, y, z)`, `open_gripper()`, `close_gripper()`, `run_python(code)` |

`run_python` runs a Python program on the robot at once. The set's tools and `get_scene()` are functions in it. Functions the program defines stay for the rest of the episode: later programs can use them, and each one is also offered as a tool of its own. So a `def` is how the model makes itself a new tool. Example, with `primitive` tools:

```python
def grasp(block):
    x, y, z = get_scene()["blocks"][block]
    open_gripper()
    move_to(x, y, 0.15)
    move_to(x, y, z)
    close_gripper()
    return move_to(x, y, 0.15)

print(grasp("red_block"))
```

The model gets back the robot actions that ran, the printed output, and the error with its line number. A function it defined is offered with its source as the description. One program, or one call of such a function, counts as one action. Turn the tool off with `--no-code`.

The code runs in the sim server ([`codetools.py`](roboness/sim/codetools.py)). It can import only `math`, and it can't use names or attributes that lead to interpreter internals, so it acts on the scene only through the robot's actions. One program may run at most 100,000 loop iterations and function calls, and 100 robot actions. This guards the benchmark against a model's mistakes and shortcuts. It is not a sandbox for hostile code.

## Demo

Qwen3-8B with thinking on, running inside the Pi harness. It stacks the red block on the blue block using only primitive tools (`move_to`, `open_gripper`, `close_gripper`, and `get_scene`, which was a tool when this was recorded). The side panel shows the model's reasoning for each turn, the tool call it made, and the result the sim returned.

![Demo: stack_two with primitive tools, model thinking in the side panel](roboness/demo/media/stack_two_primitive_thinking.gif)

[MP4 version](roboness/demo/media/stack_two_primitive_thinking.mp4). The video is a replay of a recorded run ([episode JSON](roboness/results/demo_episode_stack_two_primitive_thinking.json)). PyBullet in DIRECT mode (headless, no GUI) is deterministic, so [`make_demo.py`](roboness/demo/make_demo.py) re-runs the recorded tool calls with rendering on. It refuses to write a video if the replayed result differs from the recorded one. The reasoning text is shown as the model wrote it. The typing animation is paced for viewing, not real time; the recorded episode took 194 s.

## Layout

![Repo map: roboness/, the kept Pi packages and repo tooling, with import links](docs/repo-map.svg)

Magenta dashed lines are imports; dotted ones are the HTTP calls from the harness to the Python env servers. [`docs/repo-map.html`](docs/repo-map.html) is an interactive version (open it locally: pan, zoom, search, click a node for its imports and importers). Regenerate both with `python3 scripts/repo-map.py`.

| Path | What |
|---|---|
| [`roboness/harness/loop.ts`](roboness/harness/loop.ts) | The agent loop above |
| [`roboness/harness/memory.ts`](roboness/harness/memory.ts) | Keyframe memory and its rendering into the model input |
| [`roboness/harness/env.ts`](roboness/harness/env.ts) | `Env` interface and the HTTP client for the Python env servers |
| [`roboness/harness/model.ts`](roboness/harness/model.ts) | Model lookup: local servers from [`models.json`](roboness/eval/models.json), anything else from pi-ai's built-in providers |
| [`roboness/harness/tabletop.ts`](roboness/harness/tabletop.ts), [`alfworld.ts`](roboness/harness/alfworld.ts) | Tools and system prompts per env |
| [`roboness/sim/`](roboness/sim) | PyBullet tabletop with a Franka Panda, 4 cm colored blocks and colored target zones. Task suite, sim server, the agent's Python session ([`codetools.py`](roboness/sim/codetools.py)), oracle check |
| [`roboness/eval/run-eval.ts`](roboness/eval/run-eval.ts) | Tabletop eval runner |
| [`roboness/bench/alfworld/`](roboness/bench/alfworld) | ALFWorld (text) benchmark: game loader with the standard split filters, game server, runner |
| [`roboness/demo/make_demo.py`](roboness/demo/make_demo.py) | Renders a recorded episode as a video with the model's thinking in a side panel |
| [`roboness/scripts/`](roboness/scripts) | `setup.sh` (Node 22, vLLM, PyBullet, ALFWorld), `serve_model.sh`, `run_eval.sh`, `run_alfworld.sh` |
| [`roboness/results/`](roboness/results) | Raw results, including every episode's turns and keyframes |

## Eval: tabletop manipulation with an LLM agent

> The results below were recorded with the previous harness (a full Pi agent session per episode). A rerun on the new loop is in progress and will replace them.

This is a quick custom smoke eval of the harness. It is not a standard benchmark, so the numbers can't be compared with published work.

- **Sim:** PyBullet with a Franka Panda. Motion uses inverse kinematics and joint position control. Grasping is suction-style: closing the gripper attaches a block whose center is within 3 cm of the grasp point.
- **Tasks:** 6 tasks × 5 seeds (the seed randomizes the layout). Success is read from the sim's physics state after it settles, never from what the model says.
- **Model:** Qwen3-8B (bf16), served by vLLM 0.34 on one RTX A6000.
- **Harness:** Pi's agent loop through its SDK, with Pi's coding tools turned off and only the robot tools enabled. One fresh session per episode. An episode stops at 60 tool calls or after 10 minutes.
- **Tool levels** (as recorded; the current sets are under [Tools](#tools)):
  - `skill`: `get_scene`, `pick(block)`, `place(x, y | on)`. Motion is scripted; the model decides what goes where.
  - `primitive`: `get_scene`, `move_to(x, y, z)`, `open_gripper`, `close_gripper`. The model plans every motion.
- **Oracle:** a scripted policy that uses the skill API. It solves every task and seed, so every agent failure is a real failure.

| task | oracle | skill, thinking off | skill, thinking medium | primitive, thinking off | primitive, thinking medium |
|---|---|---|---|---|---|
| `lift` | 5/5 | 5/5 | 4/5 | 1/5 | 4/5 |
| `place_in_zone` | 5/5 | 5/5 | 5/5 | 0/5 | 3/5 |
| `stack_two` | 5/5 | 5/5 | 5/5 | 0/5 | 5/5 |
| `stack_three` | 5/5 | 4/5 | 4/5 | 0/5 | 0/5 |
| `sort_by_color` | 5/5 | 3/5 | 5/5 | 0/5 | 3/5 |
| `nearest_to_zone` | 5/5 | 4/5 | 4/5 | 0/5 | 3/5 |
| **total** | **30/30** | **26/30 (87%)** | **27/30 (90%)** | **1/30 (3%)** | **18/30 (60%)** |
| mean tool calls | | 4.5 | 4.5 | 8.4 | 10.7 |
| mean seconds / episode | | 4 | 99 | 8 | 256 |
| mean output tokens | | 128 | 3449 | 247 | 7641 |

What the traces show:

- **Skill tools are nearly solved, even without thinking.** The failures are reasoning mistakes:
  - picking a block that isn't the nearest one;
  - calling `place(on="red_zone")` with a zone name;
  - moving the base block of a tower when it didn't need to.
- **With primitive tools and thinking off, the model never descends to the block.** Only 3 of 30 episodes ever go below z = 0.06. The model closes the gripper at hover height and reports success anyway.
- **Thinking fixes motion planning more than task planning.** With thinking on, 27 of 30 primitive episodes descend correctly, and the primitive score goes from 1/30 to 18/30. The cost is about 30× the time and output tokens.
- **`stack_three` with primitive tools is the hardest cell (0/5).** Three episodes ran out of time while still reasoning, and two used up the 8,192-token output cap partway through their reasoning. One skill-tool `lift` episode also used up the cap before making any tool call.
- **These results come from a second run.** A first run exposed a sim bug: the hand clipped a neighboring tower because the wrist angle was fixed. The skills now turn the wrist so the hand's narrow side faces the nearest block. All results above are from the fixed sim.

Raw results, including every episode's tool-call trace, are in [`roboness/results/`](roboness/results).

## Benchmark: ALFWorld (valid_unseen)

> Recorded with the previous harness; a rerun on the new loop is in progress.

[ALFWorld](https://github.com/alfworld/alfworld) is a standard text benchmark of household tasks for an embodied agent. This run uses the `valid_unseen` split, the same 134 games that published results use. Each game gets a fresh Pi session with two tools: `act(command)` and `list_actions()`. The agent has 50 environment steps (as in ReAct), and success is the game's own `won` flag.

**Setup differences from ReAct:** this run is zero-shot, and `list_actions` lets the model see the valid commands. ReAct put 2 example episodes per task type in the prompt and gave no command list. So compare this score with other zero-shot results that also give a command list, not with ReAct's number.

| task type | Qwen3-8B, thinking off |
|---|---|
| `look_at_obj_in_light` | 9/18 |
| `pick_and_place_simple` | 1/24 |
| `pick_clean_then_place_in_recep` | 1/31 |
| `pick_heat_then_place_in_recep` | 3/23 |
| `pick_cool_then_place_in_recep` | 1/21 |
| `pick_two_obj_and_place` | 0/17 |
| **total** | **15/134 (11.2%)** |

**Most of the failures come from the tool interface, not from planning.** In 56 of the 134 games the model never took a single environment step. After seeing the command list, it called the commands themselves as tool names, for example a tool call named `go to desk 1` instead of `act({"command": "go to desk 1"})`. Pi rejects these as unknown tools.

Of the 78 games where the model did act, it solved 15 (19%). In the rest it mostly repeated an action that had no effect until it ran out of steps. For example, it called `use desklamp 1` again and again without first picking up the object.

Raw results: [`roboness/results/alfworld-valid_unseen_qwen3-8b_thinking-off.json`](roboness/results/alfworld-valid_unseen_qwen3-8b_thinking-off.json).

## Reproduce

```bash
ROBONESS_HOME=/mnt/scratch/roboness roboness/scripts/setup.sh   # Node 22, vLLM, PyBullet, ALFWorld
npm ci --ignore-scripts && npm run build                        # build pi-ai
roboness/scripts/serve_model.sh &                               # Qwen3-8B on :8000
(cd roboness/sim && python oracle_check.py --seeds 5)           # should print oracle: 30/30
SIMS=8 roboness/scripts/run_eval.sh --toolsets skill,primitive --seeds 5 --thinking off \
  --out roboness/results/qwen3-8b_thinking-off.json
python3 roboness/eval/report.py roboness/results/*.json
ENVS=8 roboness/scripts/run_alfworld.sh --split valid_unseen --thinking off \
  --out roboness/results/alfworld-valid_unseen_qwen3-8b_thinking-off.json
python roboness/demo/make_demo.py roboness/results/demo_episode_stack_two_primitive_thinking.json \
  --mp4 demo.mp4 --gif demo.gif --gif-width 720 --gif-fps 8
```

## Thanks

Thanks to [Pi](https://github.com/earendil-works/pi) for open-sourcing their harness.
