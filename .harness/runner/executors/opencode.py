"""The opencode executor: one warm `opencode serve` (v2 API) process per plan.

The installed CLI serves a JSON API under /api, protected by a password that `serve`
prints on stdout. Tasks run as sessions: POST /api/session, POST /api/session/<id>/prompt,
and completion/usage arrive on the SSE bus at GET /api/event. The executor config is
written into a throwaway config home, so the git deny-list and tool permissions still
apply. Rewritten for opencode CLI 2.x; older 0.x serve APIs are no longer supported.
"""
import base64
import json
from contextlib import nullcontext
import os
import queue
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .. import skills
from ..procs import EXIT_RATE_LIMIT, EXIT_TIMEOUT, TOKEN_KEYS, stop_process_tree
from .base import ExecResult, Executor

DEFAULT_MODEL = "opencode/deepseek-v4.1-flash"
AGENT_MD = ".opencode/agent/executor.md"
HEALTH_PROMPT = "Health check, not a task. Reply OK."
RATE_LIMIT_TEXT = "rate limit"
LIMIT_RE = re.compile(r"quota|rate limit|429|RESOURCE_EXHAUSTED|insufficient balance", re.I)
CONNECT_TIMEOUT = 15     # seconds for the event stream to connect
STARTUP_TIMEOUT = 120    # seconds for the server to print its password
VARIANT = os.environ.get("HARNESS_VARIANT", "medium")
PROFILES = ("default", "tools", "agent", "noproj")  # each profile stacks on the one before
DENIED_TOOLS = ("todowrite", "task", "websearch", "codesearch", "list", "lsp")  # skill stays allowed
BATCH_LINE = ("Read the brief and every FILES entry in ONE response using parallel tool calls; "
              "batch independent edits; do not glob or list before writing a new file.")


def opencode_command(*args):
    """Find the native CLI. npm installs a .cmd/.ps1 shim that Popen cannot exec, so look
    for the real binary in the shim's node_modules, then in the global npm prefix."""
    found = shutil.which("opencode")
    candidates = []
    if found:
        p = Path(found)
        if p.suffix.lower() == ".exe":
            candidates.append(p)
        candidates += [p.parent / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe",
                       p.parent / "node_modules" / "opencode-ai" / "bin" / "opencode.exe"]
    npm = Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules"
    candidates.append(npm / "@opencode" / "cli" / "bin" / "opencode.exe")
    for path in candidates:
        if path.is_file():
            return [str(path), *args]
    raise FileNotFoundError("native opencode.exe not found (npm @opencode/cli); install opencode")


def _profile_rank(profile):
    try:
        return PROFILES.index(profile)
    except ValueError:
        raise ValueError(f"HARNESS_OPENCODE_PROFILE must be one of {PROFILES} (default 'noproj'), not {profile!r}") from None


def _executor_prompt(rules=None):
    return Path(rules or ".pi/executor.md").read_text(encoding="utf-8")


def _agent_definition(path=AGENT_MD):
    """Parse the opencode agent markdown into (frontmatter keys, body prompt)."""
    text = Path(path).read_text(encoding="utf-8")
    meta, body = {}, text
    if text.startswith("---"):
        _, _, front_and_body = text.partition("---")
        front, _, body = front_and_body.partition("---")
        for line in front.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip()
    return meta, body.lstrip("\n")


def _deny_bash():
    return json.loads(Path(".pi/deny.json").read_text(encoding="utf-8")).get("bash", [])


def _agent_prompt():
    return _executor_prompt().strip() + "\n\n" + BATCH_LINE


def opencode_config(deny_bash, profile="default"):
    """The config the executor runs under: no snapshot/lsp/formatter/autoupdate, no share,
    no title/summary generation, and no custom agent (the rules travel with each prompt as
    the system prompt). Questions and plan mode are denied so the run cannot block on them."""
    rank = _profile_rank(profile)
    agent = {"title": {"disable": True}, "summary": {"disable": True}}
    permission = {
        "edit": "allow",
        "question": "deny",
        "plan_enter": "deny",
        "plan_exit": "deny",
        "webfetch": "deny",
        "external_directory": "deny",
        "bash": {"*": "allow", **{f"{cmd} *": "deny" for cmd in deny_bash},
                 "*run_plan.py*--land*": "deny"},
    }
    if rank >= _profile_rank("tools"):
        permission.update({tool: "deny" for tool in DENIED_TOOLS})
    if rank >= _profile_rank("agent"):
        agent["executor"] = {"mode": "primary", "prompt": _agent_prompt()}
    config = {
        "snapshot": False,
        "lsp": False,
        "formatter": False,
        "autoupdate": False,
        "share": "disabled",
        "agent": agent,
        "permission": permission,
    }
    if skills.enabled():
        config["skills"] = {"paths": [str(d.resolve()) for d in skills.chosen_dirs()]}
    else:
        permission["skill"] = "deny"
    return config


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _model_parts(model):
    provider, _, api_model = model.partition("/")
    return provider, api_model


def _auth(token):
    if not token:
        return {}
    secret = base64.b64encode(("opencode:" + token).encode()).decode()
    return {"Authorization": "Basic " + secret}


def _http(url, path, body=None, timeout=600, token=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {**_auth(token), **({"Content-Type": "application/json"} if data is not None else {})}
    request = urllib.request.Request(f"{url}{path}", data=data, headers=headers,
                                     method="GET" if body is None else "POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


def _serve_env(base_env, config_dir, cwd, profile="default"):
    env = dict(base_env, XDG_CONFIG_HOME=str(config_dir), PWD=str(cwd),
               OPENCODE_DISABLE_CLAUDE_CODE="1", OPENCODE_DISABLE_EXTERNAL_SKILLS="1")
    if _profile_rank(profile) >= _profile_rank("noproj"):
        env["OPENCODE_DISABLE_PROJECT_CONFIG"] = "1"
    return env


def _read_events(url, events, connected, responses, token=None):
    """Follow the SSE bus. The stream is global, so callers filter events by sessionID."""
    try:
        request = urllib.request.Request(f"{url}/api/event", headers=_auth(token))
        with urllib.request.urlopen(request, timeout=1800) as response:
            responses.append(response)
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if not data:
                    continue
                try:
                    payload = json.loads(data)
                except json.JSONDecodeError:
                    continue
                events.append(payload)
                if payload.get("type") == "server.connected":
                    connected.set()
    except Exception:
        pass


class OpenCodeExecutor(Executor):
    name = "opencode"
    has_sessions = True
    thread_safe = False  # one shared server and event stream per plan

    def __init__(self, model=None):
        self.model = model or os.environ.get("HARNESS_MODEL", DEFAULT_MODEL)
        self.url = None
        self.token = None
        self.process = None
        self._config = None
        self._reader = None
        self._events = []
        self._connected = threading.Event()
        self._response = []
        self._log_lock = threading.Lock()
        self.profile = os.environ.get("HARNESS_OPENCODE_PROFILE", "noproj")
        self.agent_name = None

    def _build_config(self):
        return opencode_config(_deny_bash(), self.profile)

    # -- process ---------------------------------------------------------------------
    def start(self):
        if self.process is not None and self.process.poll() is None and self.token:
            return
        self._config = tempfile.TemporaryDirectory(prefix="harness-oc-")
        config_dir = Path(self._config.name)
        path = config_dir / "opencode" / "opencode.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self._build_config(), indent=2) + "\n",
                        encoding="utf-8")
        port = _free_port()
        self.url = f"http://127.0.0.1:{port}"
        env = _serve_env(os.environ, config_dir, os.getcwd(), self.profile)
        self.process = subprocess.Popen(opencode_command("serve", "--port", str(port)),
                                        cwd=os.getcwd(), env=env, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        lines = queue.Queue()

        def drain_stdout():
            for raw in self.process.stdout:
                lines.put(raw.decode("utf-8", "replace").strip())

        threading.Thread(target=drain_stdout, daemon=True).start()
        self.token = None
        deadline = time.monotonic() + STARTUP_TIMEOUT
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"opencode serve exited with status {self.process.returncode}")
            try:
                line = lines.get(timeout=0.2)
            except queue.Empty:
                line = None
            match = re.search(r"server password\s+(\S+)", line, re.I) if line else None
            if match:
                self.token = match.group(1)
            if self.token:
                try:
                    urllib.request.urlopen(self.url, timeout=1)
                    return
                except urllib.error.HTTPError:
                    return
                except (urllib.error.URLError, TimeoutError):
                    pass
        self.stop()
        raise TimeoutError(f"opencode serve did not print a password within {STARTUP_TIMEOUT}s")

    def stop(self):
        if self.process is not None:
            stop_process_tree(self.process)  # ends the SSE stream, so the reader thread exits
            self.process = None
        if self._config is not None:
            self._config.cleanup()
            self._config = None
        self.token = None
        self.url = None
        self._reader = None
        self._events = []
        self._response = []

    def _w(self, log, text):
        try:
            log.write(text)
            log.flush()
        except (ValueError, OSError):
            pass

    # -- sessions --------------------------------------------------------------------
    def _new_session(self):
        provider, api_model = _model_parts(self.model)
        body = {"title": "harness", "model": {"providerID": provider, "id": api_model}}
        if self.agent_name:
            body["agent"] = self.agent_name
        resp = _http(self.url, "/api/session", body, token=self.token)
        return ((resp or {}).get("data") or {}).get("id")

    def _prompt(self, sid, text):
        return _http(self.url, f"/api/session/{sid}/prompt", {"text": text},
                     timeout=30, token=self.token)

    # -- event draining ----------------------------------------------------------------
    @staticmethod
    def _drain(events, sid, log, usage, seen):
        """Apply queued events for `sid` to the log and usage. Returns terminal state."""
        state = {"saw_event": False, "idle": False, "error": None, "text": False}
        while events:
            ev = events.pop(0)
            data = ev.get("data") or {}
            if data.get("sessionID") not in (None, sid):
                continue
            kind = ev.get("type", "")
            state["saw_event"] = True
            if kind == "session.text.delta":
                text = data.get("delta", "")
                seen.setdefault("text", []).append(text)
                log.write(text)
                log.flush()
                state["text"] = True
            elif kind == "session.tool.called":
                seen["tools"] = seen.get("tools", 0) + 1
                args = json.dumps(data.get("input") or {})[:200]
                log.write(f"[tool {data.get('name', '?')}] {args}\n")
                log.flush()
            elif kind in ("session.tool.error", "session.tool.failed"):
                log.write(f"[tool error] {json.dumps(data)[:200]}\n")
                log.flush()
            elif kind == "session.reasoning.delta":
                seen.setdefault("reasoning", []).append(data.get("delta", ""))
            elif kind == "session.usage.updated":
                tokens = data.get("tokens") or {}
                cache = tokens.get("cache") or {}
                usage.update(input=tokens.get("input", 0) or 0,
                             output=tokens.get("output", 0) or 0,
                             reasoning=tokens.get("reasoning", 0) or 0,
                             cache_read=cache.get("read", 0) or 0,
                             cache_write=cache.get("write", 0) or 0,
                             cost=data.get("cost", 0.0) or 0.0)
            elif kind == "session.execution.succeeded":
                state["idle"] = True
            elif kind in ("session.execution.failed", "session.error"):
                state["error"] = json.dumps(data)
        return state

    def _usage(self):
        return {**dict.fromkeys(TOKEN_KEYS, 0), "cost": 0.0}

    def _stream(self, prompt, log, timeout, session, system_text=None):
        """Send one prompt and follow its session to completion. Returns
        (code, usage, session id, whether any assistant text came back)."""
        if self.process is None or not self.token:
            self.start()
        url = self.url
        if self._reader is None or not self._reader.is_alive():
            self._events, self._connected, self._response = [], threading.Event(), []
            self._reader = threading.Thread(
                target=_read_events, args=(url, self._events, self._connected,
                                           self._response, self.token), daemon=True)
            self._reader.start()
        if not self._connected.wait(CONNECT_TIMEOUT):
            return 1, self._usage(), session, False
        events = self._events
        if session:
            sid = session
        else:
            try:
                sid = self._new_session()
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
                return 1, self._usage(), session, False
            if not sid:
                return 1, self._usage(), session, False
        text = (system_text + "\n\n" + prompt) if system_text else prompt
        events.clear()  # drop the prior turn's tail on a warm session
        try:
            self._prompt(sid, text)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
            return 1, self._usage(), sid, False
        usage, seen = self._usage(), {}
        answered = False
        deadline = time.monotonic() + timeout
        idle_timeout = float(os.environ.get("HARNESS_OPENCODE_IDLE_S", 300))
        last_event = time.time()
        code = EXIT_TIMEOUT
        log_ctx = (open(log, "a", encoding="utf-8", errors="replace")
                   if isinstance(log, (str, os.PathLike)) else nullcontext(log))
        with log_ctx as log_file:
            while time.monotonic() < deadline:
                state = self._drain(events, sid, log_file, usage, seen)
                answered = answered or state["text"]
                if state["saw_event"]:
                    last_event = time.time()
                if state["idle"]:
                    code = 0
                    break
                if state["error"]:
                    blob = state["error"] + "".join(seen.get("text", []))
                    code = EXIT_RATE_LIMIT if LIMIT_RE.search(blob) else 1
                    break
                if time.time() - last_event > idle_timeout:
                    self._w(log_file, f"[harness] no session event for {idle_timeout:.0f}s, aborting\n")
                    code = EXIT_TIMEOUT
                    break
                time.sleep(0.05)
            else:
                self.stop()
        return code, usage, sid, answered

    # -- executor interface -----------------------------------------------------------
    def run(self, brief, log, timeout, feedback=None, session=None, rules=None) -> ExecResult:
        prompt = f"Do the task described in {brief}"
        if session:
            prompt = (f"Next task in the same plan: {brief}. The earlier tasks are done and verified; "
                      f"same rules, touch only this task's FILES. Finish with DONE: or BLOCKED:")
        if feedback:
            prompt += f". Your previous attempt failed its acceptance check; read {feedback} first, then fix the work"
        # The runner doesn't pass `rules`; without this fallback the primary backend
        # would run with no "touch only FILES / DONE: or BLOCKED:" instructions.
        system = _executor_prompt(rules)
        code, usage, sid, _ = self._stream(prompt, log, timeout, session, system)
        return ExecResult(code=code, usage=usage, session=sid)

    def probe(self) -> bool:
        import tempfile as _tempfile
        with _tempfile.TemporaryFile(mode="w+", encoding="utf-8") as out:
            _, _, _, answered = self._stream(HEALTH_PROMPT, out, 90, None)
        return answered


class OpenCodeAgentExecutor(OpenCodeExecutor):
    """The opencode subagent executor: `--executor opencode-agent[:model]`.

    Mirrors the Claude `agent:haiku` option: tasks run through the repository's
    `.opencode/agent/executor.md` agent instead of the bare executor prompt. The agent
    definition is injected into the throwaway config (project config is disabled), and
    every v2 session is created with `agent: executor`.
    """
    name = "opencode-agent"

    def __init__(self, model=None):
        meta, body = _agent_definition()
        super().__init__(model=model or os.environ.get("HARNESS_MODEL") or meta.get("model"))
        self.agent_name = "executor"
        self._agent_meta, self._agent_body = meta, body

    def _build_config(self):
        config = super()._build_config()
        agent = config.setdefault("agent", {}).setdefault("executor", {})
        agent["mode"] = self._agent_meta.get("mode") or "primary"
        agent["prompt"] = self._agent_body + "\n\n" + _executor_prompt()
        agent["model"] = self.model
        if "temperature" in self._agent_meta:
            try:
                agent["temperature"] = float(self._agent_meta["temperature"])
            except ValueError:
                pass
        return config

    def run(self, brief, log, timeout, feedback=None, session=None, rules=None) -> ExecResult:
        # The agent prompt carries the rules; don't send a second system copy.
        return self._run_with_agent(brief, log, timeout, feedback, session)

    def _run_with_agent(self, brief, log, timeout, feedback, session):
        prompt = f"Do the task described in {brief}"
        if session:
            prompt = (f"Next task in the same plan: {brief}. The earlier tasks are done and verified; "
                      f"same rules, touch only this task's FILES. Finish with DONE: or BLOCKED:")
        if feedback:
            prompt += f". Your previous attempt failed its acceptance check; read {feedback} first, then fix the work"
        code, usage, sid, _ = self._stream(prompt, log, timeout, session)
        return ExecResult(code=code, usage=usage, session=sid)
