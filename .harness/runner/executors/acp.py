"""The acp executor: one warm `agy acp` process per plan, driven over JSON-RPC on stdio.

The process is spawned lazily (start()) and reused by every task; each run is a
`session/prompt` on an ACP session. Server->client permission requests are answered here:
shell commands matching `.pi/deny.json` are rejected, everything else is allowed.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..procs import EXIT_RATE_LIMIT, EXIT_TIMEOUT, TOKEN_KEYS, stop_process_tree
from .base import ExecResult, Executor

HEALTH_PROMPT = "Health check, not a task. Reply OK."
DEFAULT_MODEL = "gemini-3.8-flash-high"
LIMIT_RE = re.compile(r"quota|rate limit|429|RESOURCE_EXHAUSTED", re.I)
SETUP_TIMEOUT = 60
CANCEL_GRACE = 10


def denied(cmd, deny_list) -> bool:
    """True when `cmd` starts with any deny-list entry (case-insensitive, after strip)."""
    cmd = (cmd or "").strip().lower()
    return any(cmd.startswith(d.strip().lower()) for d in deny_list if d.strip())


def rotate_limit():
    """Context size above which the session is rotated: HARNESS_ACP_ROTATE tokens
    (default 200000, 0 disables rotation)."""
    try:
        return int(os.environ.get("HARNESS_ACP_ROTATE", 200000))
    except ValueError:
        return 200000


def _deny_list():
    try:
        return json.loads(Path(".pi/deny.json").read_text(encoding="utf-8")).get("bash", [])
    except (OSError, ValueError):
        return []


class _Client:
    """JSON-RPC over the child's stdio: a reader thread routes responses, notifications and
    server requests; a drain thread forwards stderr."""

    def __init__(self, cmd, cwd, on_update, on_permission, on_stderr):
        self.p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.on_update, self.on_permission, self.on_stderr = on_update, on_permission, on_stderr
        self.write_lock = threading.Lock()
        self.pending = {}
        self.next_id = 1
        self.dead = False
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()

    def _send(self, msg):
        data = (json.dumps(msg) + "\n").encode("utf-8")
        with self.write_lock:
            try:
                self.p.stdin.write(data)
                self.p.stdin.flush()
            except (OSError, ValueError):
                pass

    def _read(self):
        for line in self.p.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if "method" in msg and "id" in msg:
                self._server_request(msg)
            elif "method" in msg:
                if msg["method"] == "session/update":
                    self.on_update(msg.get("params") or {})
            elif "id" in msg:
                slot = self.pending.pop(msg["id"], None)
                if slot is not None:
                    slot["resp"] = msg
                    slot["ev"].set()
        self.dead = True  # reader death fails every pending request at once
        for slot in list(self.pending.values()):
            slot["resp"] = {"error": {"message": "acp process exited"}}
            slot["ev"].set()
        self.pending.clear()

    def _drain(self):
        for line in self.p.stderr:
            self.on_stderr(line)

    def _server_request(self, msg):
        if msg["method"] == "session/request_permission":
            self._send({"jsonrpc": "2.0", "id": msg["id"],
                        "result": self.on_permission(msg.get("params") or {})})
        else:
            self._send({"jsonrpc": "2.0", "id": msg["id"],
                        "error": {"code": -32601, "message": "method not found"}})

    def send(self, method, params):
        """Fire a request; returns the slot to wait() on."""
        slot = {"ev": threading.Event(), "resp": None}
        if self.dead:
            slot["resp"] = {"error": {"message": "acp process exited"}}
            slot["ev"].set()
            return slot
        rid = self.next_id
        self.next_id += 1
        self.pending[rid] = slot
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        return slot

    @staticmethod
    def wait(slot, timeout):
        """The response dict, or None on timeout."""
        return slot["resp"] if slot["ev"].wait(timeout) else None

    def request(self, method, params, timeout=SETUP_TIMEOUT):
        resp = self.wait(self.send(method, params), timeout)
        return resp if resp is not None else {"error": {"message": f"{method} timed out"}}

    def notify(self, method, params):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})


class AcpExecutor(Executor):
    name = "acp"
    has_sessions = True
    thread_safe = False  # one shared process and session per plan

    def __init__(self, model=None):
        self.model = model or os.environ.get("HARNESS_ACP_MODEL") or DEFAULT_MODEL
        self.client = None
        self.sid = None
        self._log = None
        self._eol = True
        self._log_lock = threading.Lock()
        self.state = {}

    # -- process ---------------------------------------------------------------------
    def _cmd(self):
        binary = os.environ.get("HARNESS_ACP_BIN") or shutil.which("agy")
        if not binary:
            local = Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"
            binary = str(local) if local.exists() else None
        if not binary:
            sys.exit("acp executor: agy not found; install it or set HARNESS_ACP_BIN")
        return [binary, "acp", "--disable-telemetry"]

    def start(self):
        if self.client is not None and not self.client.dead and self.client.p.poll() is None:
            return
        self.client = _Client(self._cmd(), os.getcwd(), self._on_update, self._on_permission,
                              self._on_stderr)
        self.sid = None
        resp = self.client.request("initialize", {"protocolVersion": 1, "clientCapabilities": {}})
        if "error" in resp:
            self.stop()
            raise RuntimeError(f"acp initialize failed: {resp['error']}")

    def stop(self):
        client, self.client, self.sid = self.client, None, None
        if client is not None:
            try:
                client.p.stdin.close()
            except Exception:
                pass
            stop_process_tree(client.p)

    # -- log -------------------------------------------------------------------------
    def _w(self, text, line=True):
        with self._log_lock:
            if self._log is None:
                return
            if line and not self._eol:
                self._log.write(b"\n")
            self._log.write(text.encode("utf-8", "replace"))
            self._eol = text.endswith("\n")
            if line and not self._eol:
                self._log.write(b"\n")
                self._eol = True
            self._log.flush()

    def _on_stderr(self, line):
        self._w(line.decode("utf-8", "replace"))

    # -- notifications and permissions ------------------------------------------------
    def _on_update(self, params):
        u = params.get("update") or {}
        kind = u.get("sessionUpdate")
        if kind == "agent_message_chunk":
            text = (u.get("content") or {}).get("text") or ""
            self.state["text"] = self.state.get("text", "") + text
            self._w(text, line=False)
        elif kind == "tool_call":
            self.state["tools"] += 1
            name = u.get("name") or u.get("title") or u.get("kind") or "?"
            args = json.dumps(u.get("args") or u.get("rawInput") or {})[:200]
            self._w(f"[toolCall {name}] {args}\n")
        elif kind == "tool_call_update" and u.get("status") == "failed":
            self._w(f"[tool error] {json.dumps(u.get('content') or '')[:200]}\n")
        elif kind == "usage_update":
            self.state["ctx"] = u.get("used") or 0
            self._w(f"[usage] ctx={self.state['ctx']}\n")

    def _on_permission(self, params):
        tool = params.get("toolCall") or {}
        cmd = ((tool.get("args") or {}).get("CommandLine")
               or (tool.get("rawInput") or {}).get("CommandLine") or "")
        deny = denied(cmd, _deny_list())
        if deny:
            self._w(f"[acp denied] {cmd}\n")
        want = "reject_once" if deny else "allow_once"
        for opt in params.get("options") or []:
            if opt.get("kind") == want:
                return {"outcome": {"outcome": "selected", "optionId": opt.get("optionId")}}
        return {"outcome": {"outcome": "cancelled"}}

    # -- sessions --------------------------------------------------------------------
    def _new_session(self):
        """A fresh ACP session in accept-edits mode on self.model; its id, or None."""
        resp = self.client.request("session/new", {"cwd": os.getcwd(), "mcpServers": []})
        sid = (resp.get("result") or {}).get("sessionId")
        if not sid:
            self._w(f"[acp error] session/new: {resp.get('error')}\n")
            return None
        for method, extra in (("session/set_mode", {"modeId": "accept-edits"}),
                              ("session/set_model", {"modelId": self.model})):
            resp = self.client.request(method, {"sessionId": sid, **extra})
            if "error" in resp:
                self._w(f"[acp warn] {method}: {resp['error']}\n")
        return sid

    @staticmethod
    def _prompt_params(sid, text):
        return {"sessionId": sid, "prompt": [{"type": "text", "text": text}]}

    def run(self, brief, log, timeout, feedback=None, session=None, rules=None,
            raw_prompt=None) -> ExecResult:
        usage = {**dict.fromkeys(TOKEN_KEYS, 0), "cost": 0.0}
        self.state = {"text": "", "ctx": 0, "tools": 0}
        with open(log, "wb") as f:
            self._log, self._eol = f, True
            try:
                return self._run(brief, timeout, feedback, session, rules, usage)
            finally:
                self._log = None

    def _run(self, brief, timeout, feedback, session, rules, usage):
        try:
            self.start()
        except RuntimeError as e:
            self._w(f"[acp error] {e}\n")
            return ExecResult(1, usage, None)
        if not session or session != self.sid:
            self.sid = self._new_session()
            if self.sid is None:
                return ExecResult(1, usage, None)
        rules_text = Path(rules or ".pi/executor.md").read_text(encoding="utf-8")
        # `brief` is a pointer ("plan.md, section ## T1 ..."), not a file: the agent reads it itself
        text = f"{rules_text}\n\nDo the task described in {brief}"
        if feedback:
            text += ("\n\n## Feedback from previous failed attempt\n"
                     + Path(feedback).read_text(encoding="utf-8"))
        sid = self.sid
        slot = self.client.send("session/prompt", self._prompt_params(sid, text))
        resp = self.client.wait(slot, timeout)
        if resp is None:
            self.client.notify("session/cancel", {"sessionId": sid})
            if self.client.wait(slot, CANCEL_GRACE) is None:
                self.stop()
            return ExecResult(EXIT_TIMEOUT, usage, self.sid)
        result = resp.get("result") or {}
        u = result.get("usage") or {}
        usage.update(input=u.get("inputTokens", 0) or 0, output=u.get("outputTokens", 0) or 0,
                     reasoning=u.get("thoughtTokens", 0) or 0,
                     cache_read=u.get("cachedReadTokens", 0) or 0)
        code = 0
        if "error" in resp:
            self._w(f"[acp error] {resp['error']}\n")
            blob = json.dumps(resp["error"]) + self.state["text"]
            code = EXIT_RATE_LIMIT if LIMIT_RE.search(blob) else 1
        elif result.get("stopReason") != "end_turn":
            code = EXIT_RATE_LIMIT if LIMIT_RE.search(self.state["text"]) else 1
        elif not self.state["tools"] and LIMIT_RE.search(self.state["text"]):
            # agy reports a spent quota as plain text with end_turn: no tool ran, nothing was done
            code = EXIT_RATE_LIMIT
        limit = rotate_limit()
        rotate = 0 < limit < self.state["ctx"]
        return ExecResult(code, usage, "" if rotate else self.sid)

    def probe(self) -> bool:
        self._log = None
        try:
            self.start()
        except RuntimeError:
            return False
        sid = self._new_session()
        if sid is None:
            return False
        resp = self.client.request("session/prompt", self._prompt_params(sid, HEALTH_PROMPT),
                                   timeout=90)
        return (resp.get("result") or {}).get("stopReason") == "end_turn"
