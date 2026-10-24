# Plan: lint-worktree
## Goal
Lint red-first never leaves side effects in the main tree (warn if it does). A hanging acceptance times out fast with a WARN.

## Decisions
- Timeout const `RED_FIRST_TIMEOUT = 60` in `.harness/runner/lint.py`; passed as `run_acceptance(..., timeout=RED_FIRST_TIMEOUT)`. No env override, no change to `run_acceptance`.
- Timeout detect: returned output == `"acceptance command timed out"` (exact string from acceptance.py). Emit WARN `"<id>: red-first timed out after <N>s (check may hang); skipped"`. Not an ERROR, no check-invalid.
- Main-tree guard: before the red-first loop snapshot `git status --porcelain` (cwd = main, taken before `_worktree` chdir); after loop compare. If different: one WARN `red-first changed the main tree: <paths>`. Not an ERROR.
- Verified: `_worktree` (lint.py) already chdirs into a detached HEAD worktree before `run_acceptance`, added 2026-10-10 (`git log -S_worktree`), after the log.md:109 quirk (2026-09-30). Relative `python .harness/build_map.py` therefore writes the worktree's REPO_MAP.md.
- Verified: `build_map.py` default `--root .` and out `root/.harness/context/REPO_MAP.md`: cwd-relative, no main-tree path.
- Remaining leak: acceptance with absolute main path or `--root`; the snapshot guard catches it.
- Unverified: log.md:109 root cause not reproducible; likely the pre-worktree lint.
- Later: update log.md:109/161 as fixed (main session).

## interfaces
- `lint.lint(plan, tasks, passed) -> int` unchanged; `_worktree(plan)` unchanged.
- `run_acceptance(cmd, expect, timeout=300) -> (bool, str)` unchanged.

## T1 lint timeout and guard
FILES: .harness/runner/lint.py
MUST:
- add `RED_FIRST_TIMEOUT = 60`; red-first loop calls run_acceptance with it.
- timed-out output gives WARN (see Decisions), no ERROR, loop continues to next task.
- porcelain snapshot before/after the red-first block gives WARN naming changed paths; unchanged tree gives no warn.
- git failure on snapshot: treat as no snapshot, no warn.
TEST: python -c "import sys; sys.path.insert(0,'.harness'); from runner import lint; assert lint.RED_FIRST_TIMEOUT == 60"

## T2 tests
FILES: tests/test_lint_worktree.py
MUST:
- test_red_first_side_effect_stays_in_worktree: acceptance writes a file with a relative path; after lint it is absent from main cwd (use tmp git repo + monkeypatch.chdir).
- test_red_first_timeout_is_warn: monkeypatch `lint.RED_FIRST_TIMEOUT` to 1, acceptance sleeps 10s; stdout has `WARN` and `timed out`, return 0, runs in < 8s.
- test_red_first_main_tree_change_warns: acceptance writes into the absolute main path; output has `changed the main tree`.
- model tests on tests/test_lint_red_first.py helpers (make_plan style).
TEST: python -m pytest tests/test_lint_worktree.py -q -k "side_effect or timeout_is_warn or main_tree_change"

## T3 write summary
FILES: .harness/plans/lint-worktree/SUMMARY.md
MUST: write <= 600 chars covering what was made, which files, and how it was wired; run the build if any and add a line `BUILD: pass` or `BUILD: fail <first error line>` to SUMMARY.md. The build result never fails the task.
TEST: python -c "from pathlib import Path; p=Path('.harness/plans/lint-worktree/SUMMARY.md'); assert p.exists() and len(p.read_text(encoding='utf-8')) <= 600"
