Added `--executor acp[:model]`: one warm `agy acp` process per plan over JSON-RPC stdio.
Files: .harness/runner/executors/acp.py (client, AcpExecutor, denied()), executors/__init__.py (REGISTRY "acp"), tests/fake_acp_server.py, tests/test_acp_executor.py.
Wiring: lazy spawn in start(); session/new + accept-edits + set_model; permission requests rejected for .pi/deny.json bash prefixes; timeout->124, quota->75; ctx rotation via HARNESS_ACP_ROTATE.
BUILD: pass (7 tests)
