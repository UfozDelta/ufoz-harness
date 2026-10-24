# Plan: bench-relocate
## Goal
Lab bench (.harness/bench, 171 tracked files) leaves the portable kit. New home `bench/lab/`. Every path ref updated.
RUN AFTER drop-dup-skills and bench-isolation land (they touch bench.py/README/docs; rebase paths on their result).

## Decisions
- New dir: `bench/lab/` (sibling of bench/suite, bench/verify, bench/speed). Subdirs keep names: arms, judge, planners, tasks, runs, data. Files keep names: bench.py, staged.py, summarize_arms.py, RESULTS.md.
- MOVES ARE MECHANICAL. Group per directory: one task per source dir. Use a small python script with `shutil.move`, run once per task; byte-identical content except where MUST says edit. No git commands (executor is denied). Git sees delete+add; fine.
- `files` entries for moves are directory prefixes (old dir and new dir).
- bench.py `ROOT = parents[2]` stays valid (bench/lab/bench.py is also 2 deep). Change only `BENCH = ROOT / "bench" / "lab"`, the `rel.startswith(".harness/bench/")` guard to `"bench/lab/"`, docstring usage paths, RESULTS.md ref.
- staged.py: `parents[2] / ".harness"` import path for runner stays; it imports `bench` as sibling, unchanged.
- tests/test_staged.py sys.path -> `parents[1] / "bench" / "lab"`.
- bench/speed duel.py, latency.py: `ROOT / ".harness" / "bench" / "tasks"` -> `ROOT / "bench" / "lab" / "tasks"`.
- Untrack `bench/verify/results.csv` and `bench/verify/rules_failures.log` (only these two are tracked; suite results*.csv and free_arms.* already ignored, none tracked). Executor only edits .gitignore; MAIN SESSION runs `git rm --cached bench/verify/results.csv bench/verify/rules_failures.log` after landing.
- .gitignore: rewrite `.harness/bench/runs/`, `.harness/bench/data/`, `.harness/bench/tasks/*/contract.md` to `bench/lab/...`; add `bench/verify/results*.csv`, `bench/verify/rules_failures.log`. Keep `.harness/bench.csv` (selftest --bench output, stays in .harness).
- export_kit.py uses an explicit whitelist with no bench entry: no code change. selftest.py: only `.harness/bench.csv` refs, no change.
- Historical `.harness/plans/*` text keeps old paths (records).
- Main session after landing: move ignored on-disk `.harness/bench/runs` and `data` to `bench/lab/` by hand.

Verified: export_kit whitelist has no bench (`grep -n bench packages/ufoz-harness/export_kit.py`)
Verified: only 2 tracked results/log files (`git ls-files | grep -E "results.*\.csv|rules_failures|free_arms"`)
Verified: lint rejects source dir entries under .harness/ as too broad (`--lint`); tasks.json lists every old file explicitly, new side uses `bench/lab/<dir>/`.
Later: slim README bench section.

## interfaces
- `bench.BENCH` Path = ROOT/bench/lab; `bench.ROOT` unchanged. Importers: staged.py, tests/test_staged.py.
- CLI: `python bench/lab/bench.py run|score|plan|arm ...`, `python bench/lab/summarize_arms.py`.

## T1 move lab code
FILES: see tasks.json files (old paths listed per file; new paths under bench/lab/)
MUST: files, arms/, planners/ moved to bench/lab/; old paths gone
MUST: bench.py edits per Decisions; no `".harness" / "bench"` left in bench/lab/*.py
MUST: summarize_arms.py/RESULTS.md/bench.py docstrings say `bench/lab/`
TEST: python -c "import sys; sys.path.insert(0,'bench/lab'); import bench; from pathlib import Path; assert bench.BENCH==bench.ROOT/'bench'/'lab' and (bench.BENCH/'arms'/'K'/'CLAUDE.md').exists() and not Path('.harness/bench/bench.py').exists()"

## T2 move tasks
FILES: see tasks.json files (old paths listed per file; new paths under bench/lab/)
MUST: all 88 tracked task files moved (crm, large, large_lego, medium, shop, small), tree identical; mechanical, one script
TEST: python -c "from pathlib import Path as P; assert len([f for f in P('bench/lab/tasks').rglob('*') if f.is_file()])>=88 and not P('.harness/bench/tasks').exists()"

## T3 move judge
FILES: see tasks.json files (old paths listed per file; new paths under bench/lab/)
MUST: all 68 judge files incl. `_mapping.json` moved, tree identical; mechanical
TEST: python -c "from pathlib import Path as P; assert P('bench/lab/judge/_mapping.json').exists() and len([f for f in P('bench/lab/judge').rglob('*') if f.is_file()])>=68 and not P('.harness/bench/judge').exists()"

## T4 fix code refs
DEPS: T1
FILES: bench/speed/duel.py, bench/speed/latency.py, tests/test_staged.py
MUST: path refs per Decisions; no other edits
TEST: python -m pytest tests/test_staged.py -q

## T5 docs and ignore
DEPS: T1, T2, T3
FILES: .gitignore, README.md, docs/ARCHITECTURE.md, packages/ufoz-harness/kit_readme.md
MUST: .gitignore per Decisions; README lines 357/378/465-466, ARCHITECTURE:317, kit_readme:102 point to `bench/lab/`; README tree entry for `.harness/bench/` replaced by `bench/lab/`
MUST: kit_readme must not claim bench ships in kit
TEST: python -c "import subprocess as s; o=s.run(['git','grep','-nE','harness/bench[/ ]','--','.','!.harness/plans','!.gitignore'],capture_output=True,text=True).stdout; assert not o, o"

## T6 write summary
DEPS: T4, T5
FILES: .harness/plans/bench-relocate/SUMMARY.md
MUST: write <= 600 chars covering what was made, which files, and how it was wired; run the build if any and add a line `BUILD: pass` or `BUILD: fail <first error line>` to SUMMARY.md. The build result never fails the task.
MUST: mention main session still owes `git rm --cached` on 2 files
TEST: python -c "from pathlib import Path; p=Path('.harness/plans/bench-relocate/SUMMARY.md'); assert p.exists() and len(p.read_text(encoding='utf-8')) <= 600"
