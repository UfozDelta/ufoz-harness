# Plan → execute harness

Portable: copy `.harness/`, `.pi/`, `.claude/agents/`, add `@.harness/HARNESS.md` to CLAUDE.md. Remove that line to disable.

Detail: docs/ARCHITECTURE.md section 8 (historical snapshot: roles/executors, raw pi call, guards, bench/stats). This file is the short contract; meaning unchanged.

**Override.** Delegable work goes through the harness by default. "Do it here" / "inline" / "no harness" = do that task in-session (no plan, no clean-tree check); that task only unless the user says "always".

**Roles.** You decide, review, accept. `@planner` writes plans. Executors (`--executor BACKEND[:MODEL]`; `agent:haiku` via `@claude-executor` is the default; pi, opencode/opencode-agent/agy/llama/ollama/claude) write code via `.harness/run_plan.py` and never touch git or land; you may commit and land (`python .harness/run_plan.py land <slug>`). Confirm first only for outward-facing or destructive acts.

**Subcommands.** `python .harness/run_plan.py land | status | lint | relock-only <slug>`, `python .harness/run_plan.py pending | stats`; old `--flag` forms still work.

**Clean tree required.** A run refuses on a dirty tree (uncommitted/untracked outside `.gitignore`) naming the paths. `--no-worktree` skips. The slug's own `.harness/plans/<slug>/` is ignored.

**Delegate:** well-specified/mechanical edits, tests for known behavior, repetitive patterned multi-file edits, applying a decided design.

**Do not delegate:** architecture/design, ambiguous reqs needing clarification, unknown-cause debugging, security-sensitive code, final review/accept.

### Loop
1. **Decide.** Assumptions, success criteria; settle design with the user.
2. **Plan.** Small: write `.harness/plans/<slug>/` yourself. Large: `@planner` (check its `Unverified:`). Contract plan <= ~1.5k tokens: Decisions, interfaces, `## T<n>` (FILES/MUST/TEST); `tasks.json` (id, deps, files, acceptance). One-line smoke acceptance per task (red-first on for checks scripts, off for smoke); LAST task writes `SUMMARY.md` (<= 600 chars) + build smoke.
3. **Approve.** `python .harness/run_plan.py lint <slug>`; fix; show summary; wait for go. Haiku: run `--executor agent:haiku` (call 1 prints worktree + handoff), spawn `claude-executor` (no isolation, background) on `.worktrees/<slug>`; when done rerun the command (call 2 grades, writes reports, commits passes). Land with `python .harness/run_plan.py land <slug>`.
4. **Execute.** Background `python .harness/run_plan.py <slug>` (`--only T2` for one). Own worktree `.worktrees/<slug>` + live window (`--no-worktree` / `--no-window` opt out). One warm session (`--fresh` = new per task). Runner reruns acceptance, stops at first failure. Guards: out-of-`files` touch fails; tasks.json + checks hash-locked (re-edit → `python .harness/run_plan.py relock-only <slug>`); one retry via `feedback.md` + one repair pass. Logs under `.worktrees/<slug>/.../logs/`; read only tails on failure.
5. **Verify.** Read `SUMMARY.md` + short reports; `git diff` review. Trust nothing without them. Side effects/client state → `@reviewer`.
6. **Decide.** Accept, fix plan + rerun (skips passed), or discard. Land accepted work yourself (`python .harness/run_plan.py land <slug>`). After go, keep going; stop + ask only on a second failure of the same task, destructive acts, or design questions.
7. **Report.** Exactly: `Blocked on me:` / `Changed:` / `Found:` (`none` if empty).

### Failures
- Out-of-scope files listed: already reverted + retried; re-brief tighter FILES.
- Fails twice after re-brief: stop, read-only investigate, re-brief with diagnosis.
- pi exit 124 / empty log: check stdin closed + model reachable.
- Harness quirk to fix: `log.md` as `what → fix (or Open)`; copy `items/T<n>.quirks.md` at Verify. Unlanded: `python .harness/run_plan.py pending`.
