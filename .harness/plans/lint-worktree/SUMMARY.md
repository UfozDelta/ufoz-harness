Red-first lint times out slow checks and guards the main tree. lint.py gained RED_FIRST_TIMEOUT=60 passed to run_acceptance; a timeout warns and skips, and a git porcelain snapshot before/after the worktree loop warns naming changed paths. Files: .harness/runner/lint.py, tests/test_lint_worktree.py (isolation, timeout-warn, leak-warn tests).
BUILD: pass (no build script; T2 pytest green)
