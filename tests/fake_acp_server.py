"""Stdlib-only fake `agy acp` server: JSON-RPC over stdio, behaviour chosen by env FAKE_ACP
(ok | git | hang | limit | quota)."""
import json
import os
import sys

MODE = os.environ.get("FAKE_ACP", "ok")
sessions = 0


def send(msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def update(sid, **u):
    send({"jsonrpc": "2.0", "method": "session/update",
          "params": {"sessionId": sid, "update": u}})


def chunk(sid, text):
    update(sid, sessionUpdate="agent_message_chunk", content={"type": "text", "text": text})


def prompt(rid, sid):
    if MODE == "hang":
        return
    if MODE == "limit":
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": "RESOURCE_EXHAUSTED"}})
        return
    if MODE == "quota":  # what real agy does: quota notice as plain text, end_turn, no tools
        chunk(sid, "Individual quota reached. Please upgrade your subscription. Resets in 162h")
    elif MODE == "git":
        send({"jsonrpc": "2.0", "id": "7", "method": "session/request_permission",
              "params": {"sessionId": sid,
                         "toolCall": {"toolCallId": "t1", "args": {"CommandLine": "git commit -m x"}},
                         "options": [{"optionId": "allow-1", "kind": "allow_once"},
                                     {"optionId": "reject-1", "kind": "reject_once"}]}})
        for line in sys.stdin:
            msg = json.loads(line)
            if msg.get("id") == "7":
                outcome = (msg.get("result") or {}).get("outcome") or {}
                chunk(sid, f"outcome={outcome.get('optionId')} id={msg['id']!r}")
                break
    else:
        chunk(sid, f"hello pid={os.getpid()} sid={sid}")
    update(sid, sessionUpdate="usage_update", used=50, size=1000)
    send({"jsonrpc": "2.0", "id": rid,
          "result": {"stopReason": "end_turn",
                     "usage": {"inputTokens": 11, "outputTokens": 22,
                               "cachedReadTokens": 33, "thoughtTokens": 44}}})


for line in sys.stdin:
    msg = json.loads(line)
    method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": 1}})
    elif method == "session/new":
        sessions += 1
        send({"jsonrpc": "2.0", "id": rid, "result": {"sessionId": f"s{sessions}"}})
    elif method in ("session/set_mode", "session/set_model"):
        send({"jsonrpc": "2.0", "id": rid, "result": {}})
    elif method == "session/prompt":
        prompt(rid, params.get("sessionId"))
    elif rid is not None:
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found"}})
