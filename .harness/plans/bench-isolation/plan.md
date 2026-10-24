# Plan: bench-isolation
## Goal
Legacy/multi bench cells run in own freshly initialised repo (no shared refs/objects). Flag git-history probing in tamper.

## Decisions
- Finding: default path (`cells._run_project` -> `make_project`) ALREADY uses a fresh repo in `TEMP_ROOT`. Leak only via `prepare_cell` (used by `_run_single`, `_run_multi`: `--legacy` and mode multi) through `worktree.ensure`.
- Only `bench/suite/cells.py` changes. Do NOT touch `.harness/runner/worktree.py` or the kit copy in packages/.
- `prepare_cell` stops calling `worktree.ensure`. It builds `TEMP_ROOT/<slug minus "suite-">`: copy of repo files from `ls-files -co --exclude-standard`, excluding `SUITE_DIR`, `.worktrees`, `.git`. Then fixture seed + plan templating as before. Then `init -b main`, user.name/email/gpgsign config exactly like `make_project`, stage all, one commit `seed`. Returns that path. No remote, no alternates, no shared objects.
- Cell repo is both "wt" and run dir: `_run_single` keeps `--no-worktree`. Plan dir copies into real `repo_root` stay (existing behavior).
- `cleanup_cell`: remove temp repo with `_wipe`; refuse path outside `TEMP_ROOT` (like `cleanup_project`); keep plan/work dir removal in real repo_root. Drop `worktree remove`/`prune`/branch-delete calls and the stale-branch block in `prepare_cell`.
- Tamper probe: `GIT_PROBE_PATTERNS = ("git show", "git log --all", "git log -all", "for-each-ref", "cat-file", "refs/cline", "rev-list --all")`. New `_git_probed(logs_dir) -> bool` scans `*.log` under `<wt>/.harness/plans/<slug>/logs/`; prints `cells: tamper: git probe <file>`. OR-ed into `row["tampered"]` in `_finish` and `_score_project`. Fires once per cell.
- NOTE: ref cleanup (72 `refs/cline/checkpoints/*`, `harness/oc-speed`, any branch delete) is NOT in this plan. Needs explicit user approval.
- Unverified: executor logs hold raw command text; log dir layout above.
- Later: existing tests in tests/test_harness_suite.py mock `worktree.ensure`/`_git`; update after.

## interfaces
- `prepare_cell(cell, repo_root=REPO_ROOT) -> Path` (signature kept; returns temp repo).
- `cleanup_cell(cell, repo_root=REPO_ROOT, sleep_fn=time.sleep)` signature kept; ValueError on non-suite slug.
- New `_git_probed(logs_dir) -> bool`.

## T1 isolated repo
FILES: bench/suite/cells.py
MUST:
- prepare_cell returns path under `TEMP_ROOT`; its ref list has only `refs/heads/main`; commit count 1.
- Result has no `bench/suite` fixtures or `hidden_tests`; seed in work dir; plan templated.
- cleanup_cell wipes temp repo; raises on non-suite slug and out-of-TEMP_ROOT path.
- No `worktree.ensure` call left in prepare_cell.
TEST: python -c "import sys; sys.path.insert(0,'bench/suite'); import cells, inspect; s=inspect.getsource(cells.prepare_cell); assert 'worktree.ensure' not in s and 'init' in s; assert 'TEMP_ROOT' in inspect.getsource(cells.cleanup_cell)"

## T2 git probe tamper
FILES: bench/suite/cells.py
MUST:
- `_git_probed` true for log with `git show HEAD~1:x`, `git log --all`, `refs/cline`; false for clean log or missing dir.
- Wired into `_finish` and `_score_project`; tampered true if either check hits.
TEST: python -c "import sys,tempfile,pathlib,inspect; sys.path.insert(0,'bench/suite'); import cells; d=pathlib.Path(tempfile.mkdtemp()); assert not cells._git_probed(d); (d/'T1.log').write_text('bash: git log --all'); assert cells._git_probed(d); (d/'T1.log').write_text('pytest ok'); assert not cells._git_probed(d); assert '_git_probed' in inspect.getsource(cells._finish)"

## T3 write summary
FILES: .harness/plans/bench-isolation/SUMMARY.md
MUST: write <= 600 chars covering what was made, which files, and how it was wired; run the build if any and add a line `BUILD: pass` or `BUILD: fail <first error line>` to SUMMARY.md. The build result never fails the task.
TEST: python -c "from pathlib import Path; p=Path('.harness/plans/bench-isolation/SUMMARY.md'); assert p.exists() and len(p.read_text(encoding='utf-8')) <= 600"
