import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".harness"))
from runner import cli  # noqa: E402
from runner.cli import build_parser, normalize_argv  # noqa: E402


@pytest.mark.parametrize("name", sorted(cli.SUBCOMMANDS))
def test_each_subcommand_normalizes(name):
    assert normalize_argv([name, "s"]) == ["s", f"--{name}"]


def test_pending_and_stats_take_no_slug():
    assert normalize_argv(["pending"]) == ["--pending"]
    assert normalize_argv(["stats"]) == ["--stats"]


def test_flag_passthrough():
    assert normalize_argv(["land", "x", "--no-window"]) == ["x", "--no-window", "--land"]
    assert normalize_argv(["status", "s", "--only", "t1"]) == ["s", "--only", "t1", "--status"]


def test_old_flags_unchanged():
    assert normalize_argv(["x", "--land"]) == ["x", "--land"]
    assert normalize_argv(["x", "--status"]) == ["x", "--status"]
    assert normalize_argv(["x", "--lint"]) == ["x", "--lint"]
    assert normalize_argv(["s", "--relock-only"]) == ["s", "--relock-only"]
    assert normalize_argv(["--pending"]) == ["--pending"]
    assert normalize_argv(["--stats"]) == ["--stats"]


def test_empty_and_none():
    assert normalize_argv([]) == []
    assert normalize_argv(None) is None


def test_parser_sees_land_subcommand():
    args = build_parser().parse_args(normalize_argv(["land", "s"]))
    assert args.land is True
    assert args.slug == "s"


def test_main_status_without_slug_exits_2():
    with pytest.raises(SystemExit) as exc:
        cli.main(["status"])
    assert exc.value.code == 2


def test_help_is_short_by_default(capsys):
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "Backends: pi, opencode" in out
    assert "Typical session:" in out
    assert "lint my-task" in out
    assert "--no-window" not in out


def test_help_with_advanced_is_full(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--advanced", "--help"])
    assert exc.value.code == 0
    assert "usage:" in capsys.readouterr().out


def test_advanced_backend_is_gated(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["s", "--executor", "local", "--lint"])
    assert "advanced" in str(exc.value)
    assert "local" in str(exc.value)


def test_basic_backends_are_the_four_plus_modes():
    assert {"pi", "opencode", "opencode-agent", "agy", "claude", "agent"} <= cli.BASIC_BACKENDS


def test_no_slug_lists_known_plans(capsys, monkeypatch):
    monkeypatch.setattr(cli, "_known_plans", lambda: ["alpha", "beta"])
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2
    assert "Available plans: alpha, beta" in capsys.readouterr().err


def test_missing_plan_prints_actionable_hint(capsys):
    assert cli.main(["does-not-exist", "--lint"]) == 1
    assert "no plan for" in capsys.readouterr().err


def test_advanced_flags_are_gated():
    with pytest.raises(SystemExit) as exc:
        cli.main(["s", "--parallel", "2", "--lint"])
    assert "--parallel" in str(exc.value)
    assert "advanced" in str(exc.value)
