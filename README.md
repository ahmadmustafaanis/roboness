# Roboness

An agent harness for robotics.

Roboness started as a fork of [earendil-works/pi](https://github.com/earendil-works/pi) (MIT). The Pi packages (`packages/`, `apps/`) are unchanged. Pi's own docs are in [packages/coding-agent/docs](packages/coding-agent/docs). The robotics code lives in [`roboness/`](roboness).

## Layout

| Path | What |
|---|---|
| [`roboness/sim/`](roboness/sim) | PyBullet tabletop with a Franka Panda, 4 cm colored blocks and colored target zones. Includes the task suite, a JSON-over-HTTP sim server, and an oracle check |
| [`roboness/harness/robot-tools.ts`](roboness/harness/robot-tools.ts) | Robot tools for Pi (`get_scene`, `move_to`, `open_gripper`, `close_gripper`, `pick`, `place`) and the system prompt |
| [`roboness/eval/run-eval.ts`](roboness/eval/run-eval.ts) | Eval runner: one Pi session per episode, robot tools only, success read from sim state |
| [`roboness/eval/models.json`](roboness/eval/models.json) | Model config (a local vLLM server; add any Pi provider here) |
| [`roboness/scripts/`](roboness/scripts) | `setup.sh` (Node 22, vLLM, PyBullet), `serve_model.sh`, `run_eval.sh` |
| [`roboness/results/`](roboness/results) | Raw results, including a full tool-call trace for every episode |

## Eval: tabletop manipulation with an LLM agent

This is a quick custom smoke eval of the harness. It is not a standard benchmark, so the numbers can't be compared with published work.

- **Sim:** PyBullet with a Franka Panda. Motion uses inverse kinematics and joint position control. Grasping is suction-style: closing the gripper attaches a block whose center is within 3 cm of the grasp point.
- **Tasks:** 6 tasks × 5 seeds (the seed randomizes the layout). Success is read from the sim's physics state after it settles, never from what the model says.
- **Model:** Qwen3-8B (bf16), served by vLLM 0.34 on one RTX A6000.
- **Harness:** Pi's agent loop through its SDK, with Pi's coding tools turned off and only the robot tools enabled. One fresh session per episode. An episode stops at 60 tool calls or after 10 minutes.
- **Tool levels:**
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

### Reproduce

```bash
ROBONESS_HOME=/mnt/scratch/roboness roboness/scripts/setup.sh   # Node 22, vLLM, PyBullet
npm ci --ignore-scripts && npm run build                        # build the Pi packages
roboness/scripts/serve_model.sh &                               # Qwen3-8B on :8000
(cd roboness/sim && python oracle_check.py --seeds 5)           # should print oracle: 30/30
SIMS=8 roboness/scripts/run_eval.sh --toolsets skill,primitive --seeds 5 --thinking off \
  --out roboness/results/qwen3-8b_thinking-off.json
python3 roboness/eval/report.py roboness/results/*.json
```
