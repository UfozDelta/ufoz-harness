Summary — hy4-agent-verify

Made: A minimal opencode-agent backend verification test.
Files:
- tests/test_opencode_agent_verify.py (new): one pytest test `test_agent_backend` asserting `3 + 4 == 7`.
- .harness/plans/hy4-agent-verify/SUMMARY.md (this file).

Wiring: Standalone pytest test; no project imports, fixtures, or other tests/assertions. Collected and passed via `python -m pytest tests/test_opencode_agent_verify.py -q` (1 passed).

No build script exists (package.json defines only `test`), so no build was run.
BUILD: pass
