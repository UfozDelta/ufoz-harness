# Plan: acp-executor
## Goal
New `--executor acp[:model]`: one warm `agy acp` process per plan, driven over JSON-RPC stdio. Real protocol captured by spike (agy 1.5.11); the old ACP_PLAN.md guesses are void.

## Decisions
- One module `.harness/runner/executors/acp.py` (client + `AcpExecutor`). `name="acp"`, `thread_safe=False`, `has_sessions=True`. Default model `gemini-3.8-flash-high`; `HARNESS_ACP_MODEL` env, `acp:<model>` wins. Binary: `HARNESS_ACP_BIN`, else `shutil.which("agy")`, else `%LOCALAPPDATA%/agy/bin/agy.exe`; none found -> `sys.exit` with hint. Command built in `AcpExecutor._cmd()` (tests override it).
- Spawn `[bin, "acp", "--disable-telemetry"]` with cwd = `os.getcwd()` (the worktree). NEVER pass `--dangerously-skip-permissions`. stdout reader thread + stderr drain thread (stderr to log). Reader death fails all pending requests at once.
- Wire (verified): `initialize {protocolVersion:1, clientCapabilities:{}}`; `session/new {cwd: abs, mcpServers:[]}` -> `sessionId`; `session/set_mode {sessionId, modeId:"accept-edits"}`; `session/set_model {sessionId, modelId}`; `session/prompt {sessionId, prompt:[{type:"text",text}]}` -> `{stopReason, usage:{inputTokens, outputTokens, cachedReadTokens, thoughtTokens}}`. No `ping` (-32601).
- Notifications `session/update`, key `params.update.sessionUpdate`: `agent_message_chunk` (`content.text`) -> log text; `tool_call` -> `[toolCall <name>] <args[:200]>`; `tool_call_update` with `status=="failed"` -> `[tool error]`; `usage_update` (`used`) -> remember ctx, write `[usage] ctx=<used>`.
- Server->client request `session/request_permission` (id may be a STRING, echo it back unchanged): read `params.toolCall.args.CommandLine` (fallback `rawInput.CommandLine`); if it starts with any `.pi/deny.json` `bash` entry (case-insensitive, after strip) reply option kind `reject_once`, else `allow_once`; log `[acp denied] <cmd>`. Any other server request -> error -32601 reply.
- Session: reuse the one process; `run(session=...)`: new ACP session when `session` falsy or != current id, else continue. Rules: `.pi/executor.md` (or `rules` path) text goes first in the prompt, then `Do the task described in <brief text>`; feedback text appended under `## Feedback from previous failed attempt`. Return `session=""` when `usage_update.used` > `HARNESS_ACP_ROTATE` (default 200000; 0 disables).
- Exit codes: timeout -> send `session/cancel` notification, wait 10s, else kill process (restarted lazily next run), return `EXIT_TIMEOUT` 124. Error response or log text matching `quota|rate limit|429|RESOURCE_EXHAUSTED` -> `EXIT_RATE_LIMIT` 75. Other error / `stopReason` not `end_turn` -> 1. Else 0.
- Usage: `input=inputTokens`, `output=outputTokens`, `reasoning=thoughtTokens`, `cache_read=cachedReadTokens`, `cost=0.0` (subscription).
- `probe()`: fresh `session/new` + tiny prompt `Health check, not a task. Reply OK.` (timeout 90s); True iff `stopReason=="end_turn"`.
- REGISTRY gets `"acp"`. No `agy -p` executor (YAGNI).
Verified: spike transcript (initialize, session/new, set_mode, set_model, prompt, request_permission) ran against agy 1.5.11.
Verified: cli.py builds executor via `get(name, model=...)` (cli.py:247-250); `thread_safe` checked at cli.py:294.
Unverified: rate-limit error shape (guessed regex); how `agy` reacts to `session/cancel`; whether non-shell tools (browser, MCP) ask permission; out-of-worktree edits are NOT blockable here (accept-edits auto-approves), the runner's out-of-`files` guard catches them.

## interfaces
- `from runner.executors import get, REGISTRY`; `get("acp", model=None)`.
- `from runner.executors.acp import AcpExecutor, denied(cmd, deny_list) -> bool`.
- `AcpExecutor.run(brief, log, timeout, feedback=None, session=None, rules=None, raw_prompt=None) -> ExecResult`.

## T1 acp executor
FILES: .harness/runner/executors/acp.py, .harness/runner/executors/__init__.py
MUST:
- acp.py as in Decisions; `denied(cmd, deny_list)` module-level pure function (prefix match, case-insensitive).
- `__init__` imports `AcpExecutor`; REGISTRY has `"acp"`.
- `AcpExecutor()` construct must not spawn anything (spawn in `start()`).
TEST: python -c "import sys; sys.path.insert(0,'.harness'); from runner.executors import REGISTRY as R; from runner.executors.acp import denied; assert R['acp'].thread_safe is False and R['acp'].name=='acp' and denied('git commit -m x',['git commit']) and not denied('git status',['git commit'])"

## T2 fake server and tests
FILES: tests/fake_acp_server.py, tests/test_acp_executor.py
MUST:
- fake_acp_server.py: stdlib-only stdio JSON-RPC server speaking the verified wire (initialize, session/new, set_mode, set_model, prompt). Behavior by env `FAKE_ACP`: `ok` (message chunk + usage + end_turn), `git` (asks permission for `git commit -m x` with string id `"7"`, echoes outcome into a chunk), `hang` (never answers prompt), `limit` (prompt error text `RESOURCE_EXHAUSTED`).
- tests monkeypatch `AcpExecutor._cmd` to `[sys.executable, fake]`; cases: ok (code 0, usage mapped, session id returned, log has chunk), git denied (`[acp denied]` in log, permission reply was reject), hang (timeout=2 -> 124), limit (-> 75), `run` twice reuses one process and one session, rotation returns "" when `HARNESS_ACP_ROTATE=1`.
TEST: python -m pytest tests/test_acp_executor.py -q

## T3 write summary
FILES: .harness/plans/acp-executor/SUMMARY.md
MUST: write <= 600 chars covering what was made, which files, how it was wired; run the build if any and add a line `BUILD: pass` or `BUILD: fail <first error line>`. The build result never fails the task.
TEST: python -c "from pathlib import Path; p=Path('.harness/plans/acp-executor/SUMMARY.md'); assert p.exists() and len(p.read_text(encoding='utf-8')) <= 600"
