"""Tests for the acp executor against a fake stdio server (tests/fake_acp_server.py)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".harness"))
from runner.executors import get  # noqa: E402
from runner.executors import acp  # noqa: E402
from runner.executors.acp import AcpExecutor  # noqa: E402

FAKE = str(Path(__file__).resolve().parent / "fake_acp_server.py")


@pytest.fixture
def env(tmp_path, monkeypatch):
    (tmp_path / ".pi").mkdir()
    (tmp_path / ".pi" / "executor.md").write_text("rules", encoding="utf-8")
    (tmp_path / ".pi" / "deny.json").write_text(json.dumps({"bash": ["git commit"]}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(AcpExecutor, "_cmd", lambda self: [sys.executable, FAKE])
    monkeypatch.setattr(acp, "CANCEL_GRACE", 1)
    monkeypatch.delenv("HARNESS_ACP_ROTATE", raising=False)
    return tmp_path


def _run(ex, tmp, name="log.txt", timeout=20, session=None):
    r = ex.run("plan.md, section `## T1`", str(tmp / name), timeout, session=session)
    return r, (tmp / name).read_text(encoding="utf-8")


def test_registered(env):
    assert isinstance(get("acp"), AcpExecutor)


def test_ok(env, monkeypatch):
    monkeypatch.setenv("FAKE_ACP", "ok")
    with AcpExecutor() as ex:
        r, log = _run(ex, env)
    assert r.code == 0
    assert r.session == "s1"
    assert (r.usage["input"], r.usage["output"], r.usage["reasoning"], r.usage["cache_read"]) == (11, 22, 44, 33)
    assert r.usage["cost"] == 0.0
    assert "hello pid=" in log
    assert "[usage] ctx=50" in log


def test_git_denied(env, monkeypatch):
    monkeypatch.setenv("FAKE_ACP", "git")
    with AcpExecutor() as ex:
        r, log = _run(ex, env)
    assert r.code == 0
    assert "[acp denied] git commit -m x" in log
    assert "outcome=reject-1" in log
    assert "id='7'" in log


def test_hang_times_out(env, monkeypatch):
    monkeypatch.setenv("FAKE_ACP", "hang")
    with AcpExecutor() as ex:
        r, _ = _run(ex, env, timeout=2)
        assert r.code == 124
        assert ex.client is None  # killed after the cancel grace


def test_quota_text_with_end_turn(env, monkeypatch):
    monkeypatch.setenv("FAKE_ACP", "quota")
    with AcpExecutor() as ex:
        r, _ = _run(ex, env)
    assert r.code == 75


def test_limit(env, monkeypatch):
    monkeypatch.setenv("FAKE_ACP", "limit")
    with AcpExecutor() as ex:
        r, _ = _run(ex, env)
    assert r.code == 75


def test_two_runs_reuse_process_and_session(env, monkeypatch):
    monkeypatch.setenv("FAKE_ACP", "ok")
    with AcpExecutor() as ex:
        r1, log1 = _run(ex, env, "a.txt")
        r2, log2 = _run(ex, env, "b.txt", session=r1.session)
    assert r1.session == r2.session == "s1"
    assert log1.split("hello ")[1].split("\n")[0] == log2.split("hello ")[1].split("\n")[0]


def test_rotation_returns_empty_session(env, monkeypatch):
    monkeypatch.setenv("FAKE_ACP", "ok")
    monkeypatch.setenv("HARNESS_ACP_ROTATE", "1")
    with AcpExecutor() as ex:
        r, _ = _run(ex, env)
    assert r.code == 0
    assert r.session == ""
