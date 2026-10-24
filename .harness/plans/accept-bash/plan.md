# Plan: accept-bash
## Goal
run_acceptance runs `[bash, "-c", cmd]` on win32 when Git Bash found, else cmd.exe. Lint POSIX-prefix error only when bash not found.

## Decisions
- New `find_bash()` in `.harness/runner/acceptance.py`, returns str path or None. Only meaningful on win32; non-win32 keeps `shell=True` untouched.
- find_bash order: env `HARNESS_BASH` (if file exists) -> `%ProgramFiles%\Git\bin\bash.exe`, `%ProgramFiles%\Git\usr\bin\bash.exe`, `%ProgramFiles(x86)%\Git\...`, `%LOCALAPPDATA%\Programs\Git\bin\bash.exe` -> `shutil.which("bash")`. Reject any result under `System32` (WSL launcher). No caching (tests monkeypatch).
- run_acceptance: win32 and find_bash() -> `Popen([bash, "-c", cmd], shell=False, ...)`; else existing `shell=True`. Same env, encoding, DEVNULL stdin, timeout, `stop_process_tree` path. Do not change signature or return shape.
- lint.py: import `find_bash` from `.acceptance`; keep regex `(?:^|&&|\|\||\|)\s*(!|test\s|rm\s)` unchanged; condition becomes `sys.platform == "win32" and not find_bash()`. Message unchanged (tests match `acceptance starts with POSIX '!'`).
- Tests monkeypatch `acceptance_mod.find_bash` / `lint_mod.find_bash` and `sys.platform` via `monkeypatch.setattr(mod.sys, "platform", ...)`.
- Acceptance cmds here must run in both shells: only `python -c "..."` / `python -m pytest`, no single quotes outside double quotes.
Verified: bash on PATH is Git Bash (`which bash` -> /usr/bin/bash)
Verified: run_acceptance used only by lint.py and task_runner.py (`grep -rn run_acceptance .harness/runner`)
Unverified: Git installed at non-standard path is found only via PATH or HARNESS_BASH.
Later: reconsider cmd.exe fallback when bash found but fails to spawn.

## interfaces
- `acceptance.find_bash() -> str | None`
- `acceptance.run_acceptance(cmd, expect, timeout=300) -> (bool, str)` unchanged.

## T1 bash in acceptance
FILES: .harness/runner/acceptance.py
MUST:
- add `find_bash` per Decisions; add `import shutil`
- win32 + bash found -> argv list, no shell; else `shell=True`
- timeout still kills tree and returns `(False, "acceptance command timed out")`
- `! false && test 1 = 1` style POSIX cmd passes when bash found
TEST: python -c "import sys; sys.path.insert(0,'.harness'); from runner.acceptance import find_bash, run_acceptance; b=find_bash(); assert b is None or b.lower().endswith('bash.exe') or b.endswith('bash'); assert run_acceptance('python -c \"print(1)\"', '1')[0]"

## T2 relax lint
FILES: .harness/runner/lint.py
MUST:
- import `find_bash`; error only when win32 and `find_bash()` is falsy
- regex and message unchanged
TEST: python -c "import sys; sys.path.insert(0,'.harness'); import runner.lint as l; assert l.find_bash"

## T3 update tests
FILES: tests/test_acceptance.py, tests/test_lint.py
DEPS: T1, T2
MUST:
- test_acceptance: `test_bash_used_when_found` (win32 only, skip if find_bash() None: run `! false && echo ok` passes); `test_cmd_fallback_when_no_bash` (monkeypatch find_bash -> None, python cmd still passes); keep existing two tests
- test_lint: rename-free edit of `test_posix_negation_after_and_is_an_error_on_windows` to also monkeypatch `lint_mod.find_bash` -> None; add `test_posix_negation_allowed_when_bash_found` (find_bash -> "bash", lint returns 0)
TEST: python -m pytest tests/test_acceptance.py tests/test_lint.py -q -k "bash or posix or timeout or codepage"

## T4 log quirks
FILES: log.md
MUST:
- append under `## 2026-10-24 accept-bash`: acceptance ran in cmd.exe so POSIX `! grep`/`test`/`rm` failed (fixed: Git Bash used when found); lint POSIX error now only when bash missing (fixed); WSL `System32\bash.exe` deliberately skipped (Open: no Git Bash and WSL only -> cmd.exe)
- do not edit earlier lines
TEST: python -c "t=open('log.md',encoding='utf-8').read(); assert '## 2026-10-24 accept-bash' in t"

## T5 write summary
FILES: .harness/plans/accept-bash/SUMMARY.md
MUST: write <= 600 chars covering what was made, which files, and how it was wired; run the build if any and add a line `BUILD: pass` or `BUILD: fail <first error line>` to SUMMARY.md. The build result never fails the task.
TEST: python -c "from pathlib import Path; p=Path('.harness/plans/accept-bash/SUMMARY.md'); assert p.exists() and len(p.read_text(encoding='utf-8')) <= 600"
