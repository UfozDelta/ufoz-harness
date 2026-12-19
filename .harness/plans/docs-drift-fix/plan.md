# Plan: docs-drift-fix

## Goal
Correct factual drift left by commit 63f0537. Text only — no behavior, no code logic.
Keep `AGENTS.md` and `.harness/MAIN.md` (both are load-bearing); regenerate the shipped kit last.

## Decisions
- `AGENTS.md` (auto-loaded by pi/opencode) and `.harness/MAIN.md` (backend-neutral copy it points to) stay. Only replace stale model names, in both files.
- Truth: executor default `opencode/deepseek-v4.1-flash` (`pi.py:18`, `opencode.py:29`, `.env.example:13`); planner default `opencode/muse-spark-1.3` (`planner.py:24`); executor backend default `agent:haiku` (`cli.py:110`). Short surface: pi, opencode, opencode-agent, agy, claude, agent:haiku (`cli.py:24`); local backends need `--advanced`.
- Red-first is ON by default only for acceptance that calls `checks/<name>.py` (`plan.py:81-82`); lean smoke checks skip it. Correct the wording, do not change code.
- Kit is generated: edit `packages/ufoz-harness/kit_readme.md`, then run `export_kit.py`. Never hand-edit `packages/ufoz-harness/kit/` (gitignored).
- `docs/ARCHITECTURE.md` section 8 is a historical verbatim snapshot — label it, don't rewrite ~90 lines.
- `log.md` is history: change resolved `Open:` labels to `Fixed:`, keep every entry.
- Acceptance commands are one-line `python -c` reads; `red_first: true` except the final export task (writes ignored kit files). No `checks/` scripts.

## interfaces
None. No test or code parses these lines; no API changes.

## T1 Sync model names in rule files
FILES: AGENTS.md, .harness/MAIN.md
MUST:
- In each file replace both `opencode/space-bunny-free` mentions: executor default -> `opencode/deepseek-v4.1-flash`, planner default -> `opencode/muse-spark-1.3`.
- Keep all other wording and structure identical; neither file is deleted or merged.
TEST: python -c "from pathlib import Path; fs=['AGENTS.md','.harness/MAIN.md']; t=[Path(f).read_text(encoding='utf-8') for f in fs]; assert all('space-bunny-free' not in x and 'opencode/deepseek-v4.1-flash' in x and 'opencode/muse-spark-1.3' in x for x in t)"

## T2 Correct runner docstring and short rules
FILES: .harness/run_plan.py, .harness/HARNESS.md
MUST:
- `run_plan.py:1`: drop "pi executor agent (the default)"; say the executor is configurable and defaults to `agent:haiku`.
- `run_plan.py:25`: replace "red-first; off by default, opt in per task" with the accurate on-for-checks-script / off-for-lean-smoke wording.
- `HARNESS.md:5`: point to section 8 as a historical snapshot. `:9`: add opencode-agent/agy to the executor names. `:21`: drop the bare "opt-in" red-first tag or state the accurate rule.
- No rule meaning or behavior changes.
TEST: python -c "from pathlib import Path; fs=['.harness/run_plan.py','.harness/HARNESS.md']; t=[Path(f).read_text(encoding='utf-8') for f in fs]; assert all('pi executor agent (the default)' not in x and 'off by default, opt in per task' not in x for x in t) and ' opt-in' not in t[1] and 'historical snapshot' in t[1]"

## T3 Fix counts, lists and red-first in README/FLOWS/REFERENCE
FILES: README.md, docs/FLOWS.md, docs/REFERENCE.md
MUST:
- README: keep the four-backend badge but replace "five executors" / "one of four executors" with "four backends plus two subagent modes"; add opencode-agent/agy to the run-mode list.
- `docs/FLOWS.md`: selftest row no longer "one pi smoke plan" (it probes backends); executor table gains opencode-agent, agy, agent:haiku.
- `docs/REFERENCE.md`: alt text "one of four executors" -> four backends plus two modes; executor lists gain opencode-agent/agy/acp; lines 102-105 red-first wording corrected; "pi became the default executor" -> `agent:haiku` is the default.
TEST: python -c "from pathlib import Path; r=Path('README.md').read_text(encoding='utf-8'); f=Path('docs/FLOWS.md').read_text(encoding='utf-8'); d=Path('docs/REFERENCE.md').read_text(encoding='utf-8'); assert 'five executors' not in r and 'one of four executors' not in r and 'opencode-agent' in r and 'opencode-agent' in f and 'agy' in f and 'one pi smoke plan' not in f and 'opencode-agent' in d and 'agy' in d and 'Red-first is off by default' not in d"

## T4 Fix small factual pointers
FILES: ACP_PLAN.md, .opencode/agent/executor.md, log.md
MUST:
- `ACP_PLAN.md:3`: replace the dangling `.harness/plans/acp-executor/plan.md` pointer with a note that the plan was executed and its records removed; keep the design record.
- `.opencode/agent/executor.md:26`: drop the GOAL/CONTEXT/FILES/REQUIREMENTS/CONSTRAINTS brief claim; say the runner sends the `## T<n>` section of plan.md and the agent reads that file.
- `log.md`: mark resolved items Fixed — POSIX `!` (Git Bash used), red-first side effects (detached worktree), stale `run.lock` (auto-removed). Keep every entry and heading; leave genuinely Open items Open.
TEST: python -c "from pathlib import Path; a=Path('ACP_PLAN.md').read_text(encoding='utf-8'); e=Path('.opencode/agent/executor.md').read_text(encoding='utf-8'); l=Path('log.md').read_text(encoding='utf-8'); assert '.harness/plans/acp-executor/plan.md' not in a and 'GOAL, CONTEXT, FILES, REQUIREMENTS, CONSTRAINTS' not in e and 'Open: stale ' not in l and 'Open: lint could flag' not in l and 'Open: red-first for commands with side effects' not in l"

## T5 Label ARCHITECTURE section 8 and fix inventory
FILES: docs/ARCHITECTURE.md
MUST:
- Section 8 heading/intro: state it is a historical verbatim snapshot of the old HARNESS.md, not the live contract.
- Lines 226-229: registry includes local, acp/agy, opencode-agent; `llama`/`ollama` are aliases in `local.py`; opencode v2 prepends rules to prompt text, not a `system` field.
- Preserve sections 1-7 and the snapshot body; add labels/fix inventory lines only.
TEST: python -c "from pathlib import Path; t=Path('docs/ARCHITECTURE.md').read_text(encoding='utf-8'); assert 'historical snapshot' in t and 'REGISTRY = {pi, claude, opencode, llama, ollama}' not in t and 'llama.py' not in t"

## T6 Kit readme, re-export, summary
FILES: packages/ufoz-harness/kit_readme.md, .harness/plans/docs-drift-fix/SUMMARY.md
MUST:
- Fix backend list (four backends plus opencode-agent/agent:haiku modes), red-first wording, and the AGENTS.md role line (main-session rules, not executor rules).
- Run `python packages/ufoz-harness/export_kit.py` (build smoke); kit/ is ignored output.
- Write SUMMARY.md <= 600 chars: what was made, files, wiring, and `BUILD: pass` or `BUILD: fail <error>`. No git commands.
TEST: python packages/ufoz-harness/export_kit.py && python -c "from pathlib import Path; s=Path('packages/ufoz-harness/kit_readme.md').read_text(encoding='utf-8'); g=Path('packages/ufoz-harness/kit/.harness/README.md').read_text(encoding='utf-8'); assert 'opencode-agent' in s and 'agy' in s and s == g and Path('.harness/plans/docs-drift-fix/SUMMARY.md').exists()"

Unverified: opencode v2 executor works in this environment; kit export only writes ignored files; no full pytest run (earlier attempt timed out).
