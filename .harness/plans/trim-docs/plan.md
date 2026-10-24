# Plan: trim-docs
## Goal
Cut per-turn token cost: HARNESS.md to ~400 words (loop + failures); detail to docs/ARCHITECTURE.md; Fixed log.md entries to docs/log-archive.md.
## Decisions
- Rule meaning unchanged. Every guard/rule that changes behavior stays in HARNESS.md in short form; prose, examples, role detail, raw-pi command, bench/stats notes move.
- HARNESS.md keeps: title, portable line, override, roles one-liner, clean-tree rule, delegate/do-not-delegate (one line each), Loop 1-7 (incl. `--relock-only`, `--land`, `--pending`, haiku two-call flow, three-line report), Failures. Add pointer `Detail: docs/ARCHITECTURE.md section 8`. Target 350-450 words.
- T1 first appends `## 8. Harness rules (moved from HARNESS.md)` to docs/ARCHITECTURE.md, holding the full original text of removed detail (copy from current HARNESS.md before T2 edits it). Section 7 "Known limits" stays; do not renumber.
- log.md: a bullet/paragraph containing the word `Open` stays. A bullet containing `Fixed`/`fixed` and no `Open` moves verbatim to docs/log-archive.md under its original heading. The whole `## Also fixed in this session` section moves. Keep a heading in log.md only if a bullet remains under it. Top incident sections (What happened .. Workarounds) stay. Add header line to log.md: `Fixed entries: docs/log-archive.md`.
- No test/selftest/lint parses HARNESS.md or log.md text. Verified: grep of tests, .harness/selftest.py, .harness/runner, hooks, .pi (only selftest checks AGENTS.md exists).
- AGENTS.md untouched (out of scope).
Verified: HARNESS.md 1052 words, AGENTS.md 917, log.md 2869 (`wc -w`).
Unverified: tree is dirty (runner/*.py, tests, accept-bash plan); commit or stash before running.
Later: trim AGENTS.md.
## interfaces
None. Docs only.
## T1 Move detail to ARCHITECTURE
FILES: docs/ARCHITECTURE.md
MUST:
- Append `## 8. Harness rules (moved from HARNESS.md)` at end; lossless copy of all HARNESS.md text T2 will drop (roles/executors, raw pi call, verify/health/bench notes, haiku detail, guard list).
- Sections 1-7 byte-identical.
TEST: python .harness/plans/trim-docs/checks/check_t1.py
## T2 Trim HARNESS.md
FILES: .harness/HARNESS.md
MUST:
- 350-450 words; contains `docs/ARCHITECTURE.md`.
- Still contains: `Clean tree`, `--relock-only`, `--land`, `--pending`, `Blocked on me:`, `Failures`, `agent:haiku`, `git`.
- No rule meaning changed; only compress.
TEST: python .harness/plans/trim-docs/checks/check_t2.py
## T3 Archive fixed log
FILES: log.md, docs/log-archive.md
MUST:
- Apply log.md rule in Decisions. Create docs/log-archive.md with `# Log archive (Fixed entries)`.
- Every line of original log.md (`git show HEAD:log.md`) containing `Open` is still in log.md.
- log.md has fewer words than before.
TEST: python .harness/plans/trim-docs/checks/check_t3.py
## T4 write summary
FILES: .harness/plans/trim-docs/SUMMARY.md
MUST: write <= 600 chars covering what was made, which files, and how it was wired; run the build if any and add a line `BUILD: pass` or `BUILD: fail <first error line>` to SUMMARY.md. The build result never fails the task.
TEST: python -c "from pathlib import Path; p=Path('.harness/plans/trim-docs/SUMMARY.md'); assert p.exists() and len(p.read_text(encoding='utf-8'))<=600"
