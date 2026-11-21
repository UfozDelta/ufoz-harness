# Summary: hy4-verify

T1 created `tests/test_hy4_verify.py` with exactly one test, `test_backend_alive`, which asserts `2 * 3 == 6`. It uses no fixtures and no external dependencies.

Wiring: pytest auto-discovers files named `tests/test_*.py`, so the new test is collected directly by `python -m pytest tests/test_hy4_verify.py -q` without any config or source interface changes.

T2 writes this summary. No other files were changed and no git commands were run.

BUILD: pass
