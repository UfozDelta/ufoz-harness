# Plan: cli-subcommands
## Goal
Add subcommand forms `land|status|lint|relock-only <slug>`, `pending`, `stats` onto the existing handlers. Old flags stay as aliases. Docs use new forms.

## Decisions
- RUNS AFTER `local-executor` (it also edits cli.py help). Start only once that plan is landed; rebase on its cli.py.
- Mechanism: new `normalize_argv(argv)` in cli.py, called first in `main()`. If `argv[0]` in `SUBCOMMANDS = {"land","status","lint","relock-only","pending","stats"}`, drop it and append `--<name>` to the rest. `land x` -> `["x","--land"]`. No argparse subparsers. Other flags (`--no-window`, ...) pass through untouched.
- `land/status/lint/relock-only` need slug: missing -> existing `ap.error("slug is required")`. `pending`/`stats` take none.
- Slug named like a subcommand is not runnable by bare `run_plan.py <slug>`: use `run_plan.py <slug> --only ...` position (slug first). Note in docs not needed.
- Old flags all keep working and stay in `--help`. Add epilog listing subcommands.
- `--yes`: NOT dropped. Still referenced by tests/test_git_guard.py and .pi/extensions/deny-match.test.mjs (hidden no-op by design). Leave.
- `--session`: NOT removed. Used by .harness/bench/bench.py:646 and README. Note only.
- SECURITY: guards match only `--land`. `run_plan.py land` must be blocked too: edit LAND regex in .harness/hooks/git_guard.py and the `--land` check in .pi/extensions/deny-match.ts (tokens after run_plan.py include `land`).
- `status.py` "next: ... --relock-only" line stays (test_status asserts it).
- Do not edit historical plans, bench/, or docs/harness-improvements-*.md.

Verified: --yes used outside cli.py (`grep -rn -- --yes tests .pi`)
Verified: --session used by bench (`.harness/bench/bench.py:646`)
Unverified: `local-executor` plan not yet present in .harness/plans; its cli.py edits unknown.
Later: remove `--yes` after one more release; decide `--session` fate.

## interfaces
- `cli.normalize_argv(argv: list[str] | None) -> list[str] | None` (None -> None, else new list).
- `cli.SUBCOMMANDS` frozenset/set.
- `cli.main(argv)` unchanged signature.

## T1 normalize argv
FILES: .harness/runner/cli.py
MUST:
- add SUBCOMMANDS + normalize_argv per Decisions; main() calls it before parse_args
- `normalize_argv(["pending"]) == ["--pending"]`; `normalize_argv(["land","x","--no-window"]) == ["x","--no-window","--land"]`; `["x","--land"]` unchanged; `[]` and None safe
- epilog in build_parser listing the six subcommands; keep all flags
- do not touch other behavior or local-executor's edits
TEST: python -c "import sys; sys.path.insert(0,'.harness'); from runner.cli import normalize_argv as n; assert n(['pending'])==['--pending'] and n(['land','x'])==['x','--land'] and n(['x','--land'])==['x','--land'] and n([])==[]"

## T2 guard subcommand land
FILES: .harness/hooks/git_guard.py, .pi/extensions/deny-match.ts, tests/test_git_guard.py, .pi/extensions/deny-match.test.mjs
MUST:
- git_guard.blocked returns the land block for `python .harness/run_plan.py land slug` and `... slug --land`
- same in deny-match.ts (`land` token after run_plan.py)
- `run_plan.py status slug`, `run_plan.py lint slug`, `run_plan.py slug` stay allowed
- add test cases named test_blocks_land_subcommand (py) and matching case in the mjs file
TEST: python -m pytest tests/test_git_guard.py -k land_subcommand -q && npx tsc --noEmit --incremental --tsBuildInfoFile .harness/tsc.tsbuildinfo

## T3 cli tests
FILES: tests/test_cli_subcommands.py
MUST:
- tests for normalize_argv: each of six subcommands, flag passthrough, unchanged old flags, empty
- test build_parser().parse_args(normalize_argv(["land","s"])).land is True and .slug == "s"
- test `main(["status"])` with no slug exits via argparse error (SystemExit 2)
TEST: python -m pytest tests/test_cli_subcommands.py -q

## T4 agent docs
FILES: .harness/HARNESS.md, .harness/MAIN.md, AGENTS.md, .claude/agents/planner.md, .pi/planner.md, .opencode/agent/planner.md, .harness/run_plan.py
MUST:
- examples use `run_plan.py land <slug>`, `status`, `lint`, `relock-only`, `pending`, `stats`; one line says old `--flag` forms still work
- run_plan.py: only its usage docstring (line ~5) gets the subcommands; no code change
- keep every other line verbatim; no new sections
TEST: python -c "from pathlib import Path as P; [P(f).read_text(encoding='utf-8').index('run_plan.py land') for f in ['.harness/HARNESS.md','.harness/MAIN.md','AGENTS.md']]"

## T5 user docs
FILES: README.md, docs/FLOWS.md, docs/flows.html, docs/session-flows.html, packages/ufoz-harness/README.md, packages/ufoz-harness/kit_readme.md
MUST:
- same rewrite as T4; README flag table lists subcommands and marks old flags as aliases
- keep `--session` and `--yes` rows/text as is
- if packages/ufoz-harness tests compare kit files, keep them passing
TEST: python -c "from pathlib import Path as P; [P(f).read_text(encoding='utf-8').index('run_plan.py land') for f in ['README.md','docs/FLOWS.md','packages/ufoz-harness/kit_readme.md']]"

## T6 write summary
FILES: .harness/plans/cli-subcommands/SUMMARY.md
MUST: write <= 600 chars covering what was made, which files, and how it was wired; run the build if any and add a line `BUILD: pass` or `BUILD: fail <first error line>` to SUMMARY.md. The build result never fails the task.
TEST: python -c "from pathlib import Path; p=Path('.harness/plans/cli-subcommands/SUMMARY.md'); assert p.exists() and len(p.read_text(encoding='utf-8')) <= 600"
