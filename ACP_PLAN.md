# ACP executor (Antigravity `agy acp`)

Design record. The acp-executor plan was executed and its records removed.

Goal: `--executor acp[:model]` runs tasks through one warm `agy acp` process (JSON-RPC 2.0, line-delimited stdio) inside the plan's worktree. Models seen on this account: `gemini-3.8-flash-{high,medium,low}`, `claude-sonnet-4-6`, `claude-opus-4-6-thinking`, `gpt-oss-120b-medium`.

## Verified wire (agy 1.5.11)
- `initialize {protocolVersion:1, clientCapabilities:{}}`
- `session/new {cwd: absolute, mcpServers:[]}` -> `sessionId`, models, modes (`default`, `accept-edits`, `auto`, `plan`)
- `session/set_mode {sessionId, modeId}` / `session/set_model {sessionId, modelId}` -> `{}`
- `session/prompt {sessionId, prompt:[{type:"text", text}]}` -> `{stopReason:"end_turn", usage:{inputTokens, outputTokens, cachedReadTokens, thoughtTokens, totalTokens}}`
- Notifications `session/update`: `update.sessionUpdate` in `agent_message_chunk` (`content.text`), `tool_call`, `tool_call_update`, `usage_update` (`used`, `size`)
- Server request `session/request_permission` (id is a string): options `allow`/`deny`. Shell commands ask; `accept-edits` auto-approves file edits.
- No `ping` (error -32601).

## Corrections to the first draft
- Prompt is a content-block array, not a string; updates read from `params.update`, not `params.text`.
- Never use `--dangerously-skip-permissions`: use `accept-edits` + a permission handler that denies commands on the `.pi/deny.json` list (git ban).
- `probe()` = tiny prompt on a fresh session (no ping).
- Add: stderr drain, server-request replies, timeout kill (124), rate-limit mapping (75), session rotation, usage mapping.
- Drop the `agy -p` executor.

## Open
- Rate-limit error shape, `session/cancel` behavior, permission asks for non-shell tools: unverified.
- Out-of-worktree edits cannot be blocked at the protocol; the runner's out-of-`files` guard covers it.
