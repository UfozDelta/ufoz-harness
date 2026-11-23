# Harness user guide (plug and play)

## What it does

You describe work as a plan. The harness sends each task to an AI backend, which writes code in an
isolated git worktree. The harness then runs a real shell command for each task and marks it PASS
only on exit 0 — the model never grades its own work. You review the reports, then land the work.

Short version: **plan → run → grade → review → land.**

## 1. Install into a project

From a checkout of this repo:

```
node packages/ufoz-harness/index.js --dir <your-project> --dry-run   # preview
node packages/ufoz-harness/index.js --dir <your-project> --yes       # install
```

The installer copies the harness into `<your-project>/.harness/` plus the agent rules it needs
(`CLAUDE.md`, `AGENTS.md`, `opencode.json`, `.claude/`, `.pi/`, `.opencode/`). Existing files are
backed up to `.harness/backup/<timestamp>/`; `.gitignore` is only appended to.

It is not on npm yet. If you changed the harness, run `python packages/ufoz-harness/export_kit.py`
first; `prepack` does the same at publish time.

**Requirements:** Python 3, git, Node 18+, and pytest (for selftest). A run needs a clean git tree.

## 2. Choose a backend

```
python .harness/run_plan.py <slug> --executor <backend>[:model]
```

| Backend | What it is |
|---|---|
| `pi` | pi CLI, one warm session per plan; uses opencode-provider models |
| `opencode` | the installed opencode CLI's v2 HTTP API (`opencode serve`) |
| `opencode-agent` | same, but runs tasks through `.opencode/agent/executor.md` |
| `agy` | ACP executor; drives the agy agent over stdio |
| `claude` | `claude -p` per task |
| `agent:haiku` | default; main session spawns the `@claude-executor` subagent |

`--help` shows only these. Everything else is opt-in behind `--advanced`.

## 3. Your first run

```
python .harness/selftest.py                       # optional: smoke-check the setup
```

Option A — have a planner write the plan from a spec:

```
cp .harness/.env.example .harness/.env            # optional: pick planner/models
python .harness/run_plan.py my-task --plan SPEC.md --planner opencode:opencode/deepseek-v4.1-flash
python .harness/run_plan.py lint my-task          # validate before running
```

Option B — write `.harness/plans/my-task/plan.md` + `tasks.json` yourself (small changes).

Then run, watch, and land:

```
python .harness/run_plan.py my-task --executor opencode:opencode/deepseek-v4.1-flash
python .harness/run_plan.py status my-task        # states + first failure's tail
python .harness/run_plan.py land my-task          # merge the worktree. Your command only.
```

## 4. What happens during a run

1. A worktree `.worktrees/<slug>` is created from a clean HEAD; branch `harness/<slug>`.
2. One warm executor session handles every task. Task briefs come from `plan.md`.
3. After each task the runner runs its acceptance command itself. Exit 0 = PASS.
4. On failure: one retry with the failure output, then one repair pass. The run stops on the next failure.
5. Guards reject out-of-scope file changes, edits to `tasks.json`/`checks/`, and new lint-suppression comments.
6. Passing tasks get a report under `items/` and a commit in the worktree.
7. `land` merges the branch, copies plan records back, and removes the worktree.

`agent:haiku` is two-step: the first call prepares the worktree and prints a handoff; you spawn
`@claude-executor` there, then run the same command again to grade.

## 5. Day-to-day commands

| Command | Does |
|---|---|
| `run_plan.py lint <slug>` | validate plan and prove each check fails before work |
| `run_plan.py status <slug>` | show task states and the next command |
| `run_plan.py --only T2 <slug>` | rerun just T2 (passed tasks are skipped) |
| `run_plan.py pending` | list unlanded worktrees |
| `run_plan.py stats` | time/token totals per plan |

Old forms (`--land`, `--lint`, `--status`) still work.

## 6. Advanced surface

Add `--advanced` to unlock the full flag list and the remaining backends
(`local`, `llama`, `ollama`, `acp`):

```
python .harness/run_plan.py --advanced --help
```

Advanced flags include `--parallel N`, `--review`, `--session`, `--fresh`, `--no-worktree`,
`--no-window`, and the lock/status subcommands. See
[REFERENCE.md](REFERENCE.md#runner-flags) for the complete list.

## 7. Troubleshooting

- **"tree has uncommitted changes"** — commit or stash first; a worktree starts at HEAD.
- **"acceptance already passes on the untouched tree"** — tighten the check; it must fail before the work.
- **`check-invalid` / `lock-mismatch`** — fix the check, then `run_plan.py relock-only <slug>`.
- **`pi` returns 402/429** — account credits, not a harness bug. Use `opencode`, `agy`, or `claude`.
- **`opencode` fails with 405 on `/session`** — an old CLI; this executor needs opencode CLI 2.x.
- **`agent:haiku` says "needs the worktree"** — drop `--no-worktree` (or `HARNESS_WORKTREE=0`); that backend requires the worktree.
