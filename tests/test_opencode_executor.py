"""Tests for the opencode v2 executor's stream handling (no server, no network)."""
import base64
import io
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".harness"))
from runner.executors import opencode  # noqa: E402
from runner.executors.opencode import OpenCodeAgentExecutor, OpenCodeExecutor  # noqa: E402
from runner.executors import REGISTRY  # noqa: E402
from runner.procs import EXIT_TIMEOUT  # noqa: E402


class _StubReader:
    def is_alive(self):
        return True

    def join(self, timeout=None):
        pass


@pytest.fixture
def quiet_executor(monkeypatch):
    """An executor wired to a stub v2 server that accepts the prompt then says nothing."""
    monkeypatch.setenv("HARNESS_OPENCODE_IDLE_S", "0.1")
    calls = []

    def fake_http(url, path, body=None, timeout=600, token=None):
        calls.append((path, body, token))
        if path == "/api/session":
            return {"data": {"id": "s1"}}
        return {"data": {"id": "msg-1"}}

    monkeypatch.setattr(opencode, "_http", fake_http)
    ex = OpenCodeExecutor(model="test/model")
    ex.url = "http://127.0.0.1:1"
    ex.token = "tok"
    ex._reader = _StubReader()
    ex._connected = threading.Event()
    ex._connected.set()
    ex._events = []
    ex._calls = calls
    return ex


def test_opencode_agent_backend_is_registered():
    assert REGISTRY["opencode-agent"] is OpenCodeAgentExecutor


def test_agent_backend_injects_agent_into_config_and_session(monkeypatch):
    ex = OpenCodeAgentExecutor(model="test/model")
    config = ex._build_config()
    agent = config["agent"]["executor"]
    assert agent["mode"] == "primary"
    assert "You are the implementer" in agent["prompt"]
    assert agent["model"] == "test/model"
    assert agent["temperature"] == 0.1
    calls = []

    def fake_http(url, path, body=None, timeout=600, token=None):
        calls.append((path, body))
        return {"data": {"id": "s1"}}

    monkeypatch.setattr(opencode, "_http", fake_http)
    ex.url, ex.token = "http://127.0.0.1:1", "tok"
    assert ex._new_session() == "s1"
    assert calls[0][0] == "/api/session"
    assert calls[0][1]["agent"] == "executor"


def test_run_passes_executor_rules_by_default(monkeypatch):
    ex = OpenCodeExecutor(model="test/model")
    seen = {}

    def fake_stream(prompt, log, timeout, session, system_text=None):
        seen["system"] = system_text
        return 0, ex._usage(), "s1", True

    monkeypatch.setattr(ex, "_stream", fake_stream)
    monkeypatch.setattr(opencode, "_executor_prompt", lambda rules=None: "RULES")
    ex.run("brief", io.StringIO(), 10)
    assert seen["system"] == "RULES"


def test_basic_auth_uses_opencode_user():
    headers = opencode._auth("secret")
    assert base64.b64decode(headers["Authorization"].split(" ", 1)[1]) == b"opencode:secret"


def test_new_session_uses_v2_model_shape(quiet_executor):
    assert quiet_executor._new_session() == "s1"
    path, body, token = quiet_executor._calls[0]
    assert path == "/api/session"
    assert body["model"] == {"providerID": "test", "id": "model"}
    assert token == "tok"


def test_idle_watchdog_aborts_a_silent_session(quiet_executor):
    t0 = time.monotonic()
    code, _usage, session, answered = quiet_executor._stream("hi", io.StringIO(), 60, None)
    elapsed = time.monotonic() - t0
    assert code == EXIT_TIMEOUT
    assert session == "s1"
    assert answered is False
    assert elapsed < 30, elapsed
    assert [c[0] for c in quiet_executor._calls] == [
        "/api/session", "/api/session/s1/prompt"]


def test_saw_event_is_set_for_matching_events(quiet_executor):
    events = [{"type": "session.text.delta", "data": {"sessionID": "other", "delta": "no"}}]
    usage = quiet_executor._usage()
    seen = {}
    assert quiet_executor._drain(events, "s1", io.StringIO(), usage, seen)["saw_event"] is False
    events.append({"type": "session.text.delta", "data": {"sessionID": "s1", "delta": "hi"}})
    out = io.StringIO()
    state = quiet_executor._drain(events, "s1", out, usage, seen)
    assert state["saw_event"] is True
    assert state["text"] is True
    assert out.getvalue() == "hi"


def test_usage_and_completion_events(quiet_executor):
    events = [
        {"type": "session.usage.updated", "data": {"sessionID": "s1", "cost": 0.5,
          "tokens": {"input": 10, "output": 2, "reasoning": 1, "cache": {"read": 3, "write": 4}}}},
        {"type": "session.execution.succeeded", "data": {"sessionID": "s1"}},
    ]
    usage = quiet_executor._usage()
    state = quiet_executor._drain(events, "s1", io.StringIO(), usage, {})
    assert state["idle"] is True
    assert usage == {"input": 10, "output": 2, "reasoning": 1,
                     "cache_read": 3, "cache_write": 4, "cost": 0.5}
