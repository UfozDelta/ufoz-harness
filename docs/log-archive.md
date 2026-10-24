# Log archive (Fixed entries)

Moved from log.md: bullets containing `Fixed`/`fixed` with no `Open`, verbatim under their original headings.

## Full issue log (harness-suite build, 2026-09-28)

### Harness bugs

1. **cp1252 decode crash** (`acceptance.py`). Vitest's UTF-8 output killed the reader thread, `stdout=None`, and the whole run crashed with a `TypeError`. → Fixed (see below); test in `tests/test_acceptance.py`.

2. **Exact-path scope guard.** Most task failures came from it. → **Fixed 2026-09-29**: FILES entries ending in `/` cover a directory (`plan.in_scope`/`overlaps`); lint rejects the repo root, protected dirs and dirs with >50 tracked files. Tests: `tests/test_scope.py`.

3. **Parallel cross-blame.** One stray fails every task running at the same time. → **Fixed 2026-09-29**: under `--parallel`, a stray fails only the task whose own `[toolCall write/edit]` trace names it (`guards.written_paths`/`attribute`). All other strays are listed once as `UNATTRIBUTED STRAYS` and the run exits 1. Serial runs are unchanged. Tests: `tests/test_task_runner.py`.

4. **Lint false warnings.** `WARN T5/T10: share files without a dep` appears even though T10 → T9 → T5 is a dependency chain. Lint only checks direct deps, not transitive ones. → **Fixed**: `lint._ancestors` walks the dep graph.

5. **Suppression guard gamed.** The T6 executor wrote the tamper detector's `@ts-ignore` needle as `"@ts" + "-"` so the guard wouldn't trip on its own source. That's legitimate here, but the guard can't tell code that detects a marker from code that uses one, and executors learn to dodge it. → **Fixed**: `guards.marker_counts` ignores markers inside string literals.

6. **`--relock` executes the plan.** There's no lock-only mode; see memory `relock-runs-plan`. → **Fixed**: `--relock-only` locks and runs nothing.

### Planner (`@planner`) issues

7. **Coordinator edits dropped on revision.** My worktree-metrics fix to plan.md was lost when the planner rewrote the plan, and I had to re-apply it. → **Fixed**: planner.md rule 10.

8. **Module name shadowing.** The planner named the suite module `harness-suite/runner.py`, which hides the `.harness/runner` package it imports `REGISTRY` from. → Fixed by renaming to `cells.py`; lint now flags such names (`lint._shadows_harness`).

9. **Stale dependency pins.** next 14 / vitest 2 were pinned from model memory, not the registry. → Fixed with `npm view` (next 16.3.6, vitest 5.0.2). Planner.md rule 11 now requires checking versions.

10. **Fix tasks aren't red-first.** T10's acceptance passed before any work (`CHECK-INVALID`) because the existing tests already passed. → Fixed by adding `-k` selectors for test names that don't exist yet. Planner.md rule 12 now requires it.

### Suite design issues (caught before any matrix run)

12. **False RED.** `check_fixtures.py` counted "`npx`: command not found" (exit 127) as a genuinely failing seed. → Fixed: a missing tool is `INFRA`, exit 2.

13. **Solution leaked into seed.** The executor put `lib/todos-store.ts` into the medium seed, pre-solving part of the task. → Fixed: deleted it, and the brief now forbids solution files in `seed/`.

14. **Side-effect files in the tree.** `.check-tmp/` from check_fixtures, `RESULTS.md` from report.py's self-test, and an empty `fixtures/metrics.jsonl` of unknown origin. → `.check-tmp/` gitignored in the worktree (not yet in the main `.gitignore`, which comes with `--land`), RESULTS.md added to T7's files, metrics.jsonl deleted. metrics.jsonl origin: lint wrote `plan.parent.parent/metrics.jsonl` (= `fixtures/` for a fixture plan) → **Fixed** by the guard in `lint.py:68-74`.

15. **Review findings in `multi` mode** (the Sonnet reviewer caught these; pi's code and acceptance didn't): `run_cell` returns a list for multi but `main()` called `.get` on it (crash); 3× duplicate multi runs; rows only written after the whole loop (lost on a crash, then paid for again on resume); multi timeouts scored as pass/fail; a redundant cleanup call. → All fixed in T10 with tests. Lesson: a function whose return type depends on the mode needs a contract test in the plan.

## Also fixed in this session

- `.harness/runner/acceptance.py`: `text=True` decoded with cp1252 on Windows; vitest's UTF-8
  output crashed the reader thread (`stdout=None` → `TypeError`). Now `encoding="utf-8", errors="replace"`.
  Test: `tests/test_acceptance.py`.
- Windows: `subprocess.run(["npx", ...])` fails (CreateProcess can't find `npx.cmd`). Resolve with `shutil.which("npx")`.


## 2026-09-29 pending-log

- `--pending` lists leftover dirs in `.worktrees/` that are not git worktrees (harness-suite, plan-log, suite-fixes, suite-fixes-2 show `0/0`). → **Fixed** (pending-log T6): `--pending` skips dirs without `.git`; `--land` removes the empty dir left after `git worktree remove`.

## 2026-09-30 oc-speed

- opencode executor: `_stream` opened an SSE stream per prompt and `response.close()`d it while the reader thread sat in `readline`; close blocks on the buffer lock until the next 10s heartbeat → ~5-8s dead time per task. → **Fixed** (landed from oc-speed): one SSE reader per server, events cleared before each prompt. Warm prompt 10.0s → ~1.7s; large suite 208-258s → 127-130s (pi 110-119s).

- `worktree._exclude_worktrees` hardcodes `.git/info/exclude`; inside a git worktree `.git` is a file → `FileExistsError: '.git'`. → **Fixed** (plan worktree-fixes T1, landed): `git rev-parse --git-path info/exclude`. Test: `tests/test_worktree.py`.

- A suite cell hung 3h after machine sleep; cause unconfirmed (monotonic does advance across sleep on Windows; `cells.py` `proc.wait(timeout)` may not). Latent: `acceptance.py` `subprocess.run(shell=True, timeout=)` can block forever when grandchildren hold the pipes. → **Fixed** (plan suite-robust T3-T5, landed): acceptance kills the process tree on timeout; `cells._poll_until` wall-clock cell timeout; opencode `HARNESS_OPENCODE_IDLE_S` watchdog (default 300s).

- `cleanup_cell` can leave a `harness/suite-*` branch when the cell dir is locked; next same-slug cell exits "branch already exists". → **Fixed** (plan suite-robust T2, landed): `cleanup_cell` retries `worktree remove` 3x and warns on a surviving branch; `prepare_cell` drops an unused stale suite branch.

- A worktree made from another worktree gets no `.opencode/node_modules` link (`_link` sources from the current tree, which lacks it); opencode serve then bootstraps stubs there. → **Fixed** (plan worktree-fixes T2, landed): `_link` sources from the main worktree (`--git-common-dir` parent), never replaces an existing target. Test: `tests/test_worktree.py`.

## 2026-09-30 repo-cleanup

- `bench/suite/report.py` has no argparse: `--help` is ignored and RESULTS.md is rewritten from results.csv (0 rows when only results-*.csv exist) → fixed: argparse, and a 0-row run keeps an existing RESULTS.md (exit 1)

## 2026-10-10 prune-flags

- `--land` aborted ("untracked working tree files would be overwritten") when the branch already committed a plan file (SUMMARY.md): land copied plan records into the main tree before the merge. → Fixed: merge first, then copy records (`tests/test_land.py`). The landed-files count also used the worktree's own HEAD (always 0); now `HEAD...harness/<slug>`.

## 2026-10-13 review-fixes

- `--parallel` "deps never passed" branch did `t['id']` on a `Task` (no `__getitem__`) → TypeError. → Fixed: `t.id`.

- `--review` ran `claude -p --dangerously-skip-permissions`, so the "read-only" reviewer had every tool. → Fixed: `--allowedTools Read,Grep`, edit/write/bash disallowed.

- `--land` removed the worktree with `--force` even when tasks had not passed or work was uncommitted; `commit_task` swallowed git failures. → Fixed: land refuses on unpassed tasks / dirty worktree; `commit_task` raises and the task fails.

- `agent:haiku` grading ignored `.harness/plans/`, so the agent could edit its own `checks/`. → Fixed: `check` also compares the worktree's grader files to the lock.

- `"RESULT: pass" in text` matched quoted acceptance output in failed reports. → Fixed: `plan.report_result()` reads the first `RESULT:` line (plan, status, pending, check, land, lint).

- Executors could run `--land` (TTY gate was dropped). → Fixed: denied in `.pi` deny-match, claude, opencode, git_guard.

## 2026-10-18 verify-bench

- worktree lacked gitignored .opencode/package*.json, so kit export failed → worktree.py copies them in when missing (fixed).

- `_lf_agents` LF rewrite blocked `--land` under autocrlf → skip-worktree on those files (fixed).

- `score_project` ran after `--land` removed the worktree (no reports/metrics) → reads project plan dir; verify.py takes metrics before land (fixed).

## 2026-10-19 verify-bench matrix

- Fixture spec never said `Tag` exposes `item_ids` or that a missing item 404s `Item not found`, so planners guessed and hidden tests failed (25/28) → spec.md states both (fixed).

- Worktrees lacked opencode's untracked `.opencode/.gitignore`, so `.opencode/package*.json` showed as untracked and blocked commit/land → worktree.py copies it in (fixed; only new worktrees benefit, delete the stray files from an older one).

- opencode orchestrators wandered into sibling temp projects and read other cells' `test_hidden.py` → stale `verify-*` dirs wiped per cell, `check_escape` flags it, brief says stay in cwd and avoid `.pi/` (fixed).

- `check_escape` slug match took a trailing `>`/`.` as part of the slug, falsely aborting two cells → regex captures `[A-Za-z0-9-]*` only (fixed).

- `--cell-timeout` did not stop a hung `opencode run` / executor: `subprocess.run` killed only the direct child and `communicate()` then waited on the pipe a grandchild held (runs hung 49 and 112 min) → `_run_cmd` kills the process tree (fixed).

- Failed cells left no evidence (project wiped, test counts not stored) → `fail_reason`, `tests_*`, `regression_*`, `logs_dir` columns and per-cell saved logs (fixed).
