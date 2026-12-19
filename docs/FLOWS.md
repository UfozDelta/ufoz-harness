# Flows

Every path through the harness, in tables. `mermaid.md` has the happy path as a diagram,
`ARCHITECTURE.md` the internals. Commands run from the repo root; `run_plan.py` means
`python .harness/run_plan.py`.

## 1. The loop (who does what)

| Step | Who | Does | Output | Goes to |
|---|---|---|---|---|
| 1 Decide | you + main session | scope, assumptions, success criteria | agreement | 2 |
| 2 Plan (small) | main session | writes `plan.md` + `tasks.json` | `.harness/plans/<slug>/` | 3 |
| 2 Plan (large) | `@planner`: Claude Code subagent (sonnet), opencode subagent (`.opencode/agent/planner.md`), or pi with `.pi/planner.md` as system prompt | `build_map.py`, explores, writes plan, runs `--lint` | same + `Unverified:` list | 3 |
| 2 Plan (fallback, no in-session planner) | `run_plan.py <slug> --plan spec.md` | planner backend writes + lints the plan | same | 3 |
| 3 Approve | main session → you | `--lint`, shows summary + `Unverified:` | your go | 4 |
| 4 Execute | runner + executor | runs every task through the guards (section 4) | reports, logs, metrics, `SUMMARY.md` | 5 |
| 5 Verify | main session | reads `SUMMARY.md`, reports, `git diff` | verdict | 6 |
| 6 Decide | main session | accept, re-brief + rerun, or discard | — | 7 or 4 |
| 7 Report | main session | `Blocked on me:` / `Changed:` / `Found:` | 3 lines | you run `land <slug>`, then commit |

## 2. Commands

Subcommands are the forms used below; the old `--flag` forms (`--lint`, `--land`, ...) still work as aliases.

| Command | Runs executor? | Writes | Exit |
|---|---|---|---|
| `run_plan.py <slug>` | yes, every task not already `pass` | reports, logs, metrics, lock | 0 all pass, 1 any fail |
| `run_plan.py <slug> --only T2` | yes, T2 only | same, for T2 | same |
| `run_plan.py lint <slug>` | no | nothing | lint result |
| `run_plan.py relock-only <slug>` | no | re-records `plan.lock.json` | 0 |
| `run_plan.py <slug> --review` | yes, then a sonnet review after a fresh full pass | + `REVIEW.md` | same as a run |
| `run_plan.py <slug> --plan spec.md` | no (planner only) | plan files | 0 lint ok, 1 not |
| `run_plan.py land <slug>` | no (you run it) | applies the worktree to your tree, removes it | 0 landed, 1 conflict or run in progress |
| `python .harness/runner/watch.py <slug>` | no | nothing (follows the logs) | 0 |
| `run_plan.py stats` | no | nothing | 0 |
| `python .harness/selftest.py` | yes, probes backends (`opencode`, `agy`, `claude`, `pi`), then runs a smoke plan with the first that answers | temp copy | 0 ok |
| `python .harness/selftest.py --bench` | yes, pi and claude arms | `.harness/bench.csv` | 0 ok |
| `python .harness/build_map.py [--check]` | no | repo map | 0 fresh |

## 3. Executors (`--executor`)

| Executor | Transport | Model (default → override) | Warm session | `--parallel > 1` | Cost | Needs |
|---|---|---|---|---|---|---|
| `pi` | `pi-launcher.js -p` per task, `--session-id` | `opencode/deepseek-v4.1-flash` → `HARNESS_MODEL` / `--executor pi:<model>` | yes | allowed | cheap | pi |
| `opencode` | one `opencode serve`, HTTP+SSE | same as pi | yes | allowed | cheap | opencode on PATH |
| `opencode-agent` | `opencode serve` with `.opencode/agent/executor.md` subagent | same as pi | yes | allowed | cheap | opencode on PATH |
| `agy` (alias `acp`) | one warm `agy acp`, JSON-RPC on stdio | `gemini-3.8-flash-high` → `--executor agy:<model>` | yes | allowed | varies | agy on PATH |
| `claude` | `claude -p` per task, `--resume` | sonnet → `--executor claude:<model>` | yes | allowed | billed | claude CLI |
| `agent:haiku` | main-session `@claude-executor` subagent (call 1 prepares worktree, call 2 grades) | haiku (default) | — | — | billed | Claude Code |
| `llama` | pi with a throwaway `PI_CODING_AGENT_DIR` | the only model on the router → `HARNESS_LLAMA_MODEL` / `--executor llama:<model>` | yes | refused | free, local | running `llama-server` router |
| `ollama` | pi with a throwaway `PI_CODING_AGENT_DIR` | the only model on the server → `HARNESS_OLLAMA_MODEL` / `--executor ollama:<model>` | yes | refused | free, local | running Ollama server |

Planner backends (`--planner`, `HARNESS_PLANNER`): `pi` (default), `opencode`, `claude`. No `llama`/`ollama` planner.

## 4. One task through the guards

| # | Step | Condition | Outcome |
|---|---|---|---|
| 1 | Lock check | `tasks.json` / `checks/*.py` hash ≠ lock | `lock-mismatch`, executor not called, plan stops |
| 2 | Red-first | `red_first` true, first attempt, acceptance already passes | `check-invalid`, executor not called, plan stops |
| 3 | Baseline | always | `RESULT: running`, file-tree snapshot, suppression counts |
| 4 | Attempt | executor runs the brief | exit code, usage, session |
| 4a | Rate limit | exit 75 | `wait_for_quota()` probes every 60 s, attempt rerun uncounted |
| 4b | Timeout | exit 124 | warm session dropped; retry starts fresh; no repair |
| 4c | Grade | acceptance ok, exit 0, no stray file, no new suppression | `pass` → next task |
| 4d | Stray / lock edit | file outside `files` touched, or lock changed | `fail` at once, no retry, no repair |
| 4e | Plain failure | acceptance failed or suppression added | `feedback.md`, retry (1 retry) |
| 5 | Repair | still a plain failure after retries | `repair<k>.md`, scope = this task + all earlier tasks' files (1 repair pass) |
| 5a | Repair ok | grade passes | `pass`, summary says `REPAIRED` |
| 5b | Repair fails | grade fails | `fail`, plan stops |
| 6 | Report | always | `items/T<n>.report.md` + metrics row |

## 5. End states and what to do

| Result | Meaning | You / main session do |
|---|---|---|
| `pass` | graded ok (maybe `REPAIRED`) | review the diff |
| `fail` | check, exit code, stray file or suppression after retries + repair | fix the brief, rerun (passed tasks skipped); second fail of the same task → stop, investigate read-only |
| `check-invalid` | check passed before any work | tighten the check, rerun with `--relock-only` (the check is hash-locked) |
| `lock-mismatch` | `tasks.json` or a check changed | your edit → run `--relock-only`; the executor's edit → discard it |
| `running` | runner crashed mid-task | rerun; counts as a failed attempt, no red-first |

## 6. Edge flows

| Situation | What happens |
|---|---|
| `--session` with `--fresh` or `--parallel > 1` | exits 1 before anything runs |
| `--parallel > 1` with `llama` or `ollama` | exits 1 before the run lock |
| Second run of the same plan while one runs | refused by `run.lock` |

| `llama`: server down | exits with the `llama-server` start command |
| `llama`: several models, none chosen | exits listing the model ids |
| `llama`: model unloaded | `POST /models/load`, waits up to 300 s |
| `ollama`: server down | exits with the `ollama serve` start command |
| `ollama`: several models, none chosen | exits listing the model ids |
| Executor claims `DONE:` but check fails | ignored; only the runner's grade counts |
| Last task | writes `SUMMARY.md` and runs the build smoke |
| Not a git repo | the run stays in place (`not a git repo: running in place`) |
| `land` while the run is still going | refused by `run.lock` |
| `land` hits a conflict | nothing changes; merge fails; the worktree and its branch stay for manual rebase or hand-merge |
