<div align="center">

<img src="docs/hero.svg" alt="ufoz-harness: Claude plans, a cheap executor (pi, opencode or Haiku) writes the code, a runner checks every task" width="100%">

![executor cost](https://img.shields.io/badge/executor-~%240.01-1f7a45)
![main session](https://img.shields.io/badge/main%20session-Claude%20%7C%20pi%20%7C%20opencode-1f6f5c)
![executors](https://img.shields.io/badge/executors-4-5d6864)
![python](https://img.shields.io/badge/python-3%20stdlib%20only-5d6864)

[Why](#why) · [Quick start](#quick-start) · [Run modes](#run-modes) · [Commands](#commands) · [Docs](#docs)

</div>

A plan/execute harness for coding agents. A smart model plans and reviews, a cheap model writes
the code, and a Python runner checks every task with a shell command. No model decides whether
work passed.

This repo is the lab where the harness is built and tested. `packages/ufoz-harness` ships it to
other projects (`npx ufoz-harness`).

## Why

- **No model grades its own work.** The runner runs each task's acceptance command and writes the
  verdict. An executor saying "done" is ignored.
- **The expensive model only thinks.** On the staged benchmark that cut the bill 2–3x.
- **Mistakes stay contained.** Each run gets its own git worktree, a task that touches a file
  outside its list fails, and no agent can commit. You land the result with one command.
- **Nothing is locked in.** Claude Code, pi or opencode can be the main session; four backends plus
  two subagent modes sit behind the same brief and the same checks.

<img src="docs/bench-cost.svg" alt="Staged shop bench: pure Sonnet $3.39 in 13.6 min, harness + opencode $1.18 in 22.1 min, harness + pi $1.47 in 26.4 min" width="100%">

The trade-off is time: a cheap model is slower than one Sonnet session.

## Quick start

```
python .harness/selftest.py             # checks the setup with one $0 smoke task
cp .harness/.env.example .harness/.env  # optional: pick planner and models
claude                                  # or pi / opencode
# describe the task, approve the plan, then:
python .harness/run_plan.py land <slug> # bring the finished run into your tree
```

The main session writes the plan, runs it after your go, and reviews the reports. You review the
diff and commit. Needs Python 3, git and Node; see [Requirements](docs/REFERENCE.md#requirements).

## How it works

<img src="docs/harness-map.svg" alt="Harness map, top to bottom: decide, plan, run in a worktree through four backends plus two subagent modes, check with guards and acceptance, then land, fix or discard" width="100%">

1. **Decide.** Agree on scope and success criteria.
2. **Plan.** Claude writes a small plan, or `@planner` writes a larger one into
   `.harness/plans/<slug>/` (`plan.md` + `tasks.json`). Each task has an acceptance command that
   exits 0 only when the task is done.
3. **Approve.** `python .harness/run_plan.py lint <slug>` must print `lint OK`. Then say go.
4. **Execute.** An executor does each task in `.worktrees/<slug>`. The runner reruns the
   acceptance command itself, rejects out-of-scope edits, and retries once.
5. **Verify and land.** Read the reports and the diff, then `run_plan.py land <slug>`.

| Result | Meaning | Next step |
|---|---|---|
| `pass` | check passed, only listed files touched | review the diff |
| `fail` | check failed, executor error, out-of-scope file, or a new lint-suppression comment | fix the brief, rerun (passed tasks are skipped) |
| `check-invalid` | the check passed before any work | tighten the check |
| `lock-mismatch` | `tasks.json` or a check changed after the first run | your edit: `relock-only`; the executor's: discard it |

## Run modes

The plan, the checks and the "nobody commits" rule are the same in both. What differs is who
types the code.

**Claude mode (default).** Stay inside Claude Code. `run_plan.py <slug>` prepares the worktree,
the main session spawns the `claude-executor` subagent (Haiku) in it, and you run the same command
again to grade the result.

```
python .harness/run_plan.py <slug>        # call 1: prepare the worktree, print the handoff
# spawn claude-executor on .worktrees/<slug>
python .harness/run_plan.py <slug>        # call 2: grade, report, commit passing tasks
python .harness/run_plan.py land <slug>   # you
```

**Runner mode.** The runner drives a cheap executor itself, with an automatic retry and repair
pass. This is the mode the benchmarks measure, and the cheapest.

```
python .harness/run_plan.py <slug> --executor pi   # or opencode, opencode-agent, agy, claude, local
python .harness/run_plan.py land <slug>
```

Executors: `pi` (a cheap OpenCode Zen model), `opencode` (a warm `opencode serve`),
`opencode-agent` (the `.opencode/agent/executor.md` subagent), `agy` (ACP), `claude`
(`claude -p`, bills you), `local` (pi against your own llama.cpp or Ollama server, free and
offline) and `agent:haiku` (the Claude mode above). Details in
[Executors](docs/REFERENCE.md#executors).

## Commands

| Command | Does |
|---|---|
| `run_plan.py <slug>` | run the plan (default executor `agent:haiku`; add `--executor pi` etc.) |
| `run_plan.py lint <slug>` | validate the plan and prove every check fails first; runs nothing else |
| `run_plan.py status <slug>` | task states, the first failure's tail and the next command |
| `run_plan.py land <slug>` | merge a finished worktree into your tree. Your command, never the agent's |
| `run_plan.py relock-only <slug>` | re-record check hashes after you edited a check |
| `run_plan.py pending` / `stats` | unlanded worktrees / cost and time totals |
| `--only T2`, `--timeout N` | common modifiers |

Backends in the short surface: `pi`, `opencode`, `opencode-agent`, `agy`, `claude`, `agent:haiku`.
`--help` shows only these; add `--advanced` for local backends, `--parallel`, `--review`,
`--session`, `--fresh` and the worktree/window/lock controls. Nothing is removed — the full
flag list is still in [Runner flags](docs/REFERENCE.md#runner-flags). The old `--land`, `--lint`,
`--status` forms still work. A run needs a clean git tree.

## Docs

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md): plug-and-play install, backends, first run, troubleshooting.
- [docs/REFERENCE.md](docs/REFERENCE.md): all flags, worktrees and `land`, configuration,
  benchmarks, guardrails, file map, per-session diagrams.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): runner internals: guard order, retry and repair,
  executor calls, metrics.
- [docs/FLOWS.md](docs/FLOWS.md) · [session-flows.html](docs/session-flows.html) ·
  [flows.html](docs/flows.html): every path through the harness (open the `.html` in a browser).
- [docs/findings.md](docs/findings.md): benchmark findings. [log.md](log.md): known quirks and Open items.
- Bench code lives in `bench/` (`lab`, `speed`, `suite`, `verify`).
