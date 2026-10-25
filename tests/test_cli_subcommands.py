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
