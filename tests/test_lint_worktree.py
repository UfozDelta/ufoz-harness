import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".harness"))
from runner import lint as lint_mod  # noqa: E402


def make_plan(tmp_path, plan_md="## T1\n"):
    """A plan dir at tmp_path/repo/plan inside a committed git repo (the main tree)."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo,
                   check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo,
                   check=True, capture_output=True)
    (repo / "base.txt").write_text("base", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo,
                   check=True, capture_output=True)
    plan_dir = repo / "plan"
    plan_dir.mkdir(parents=True, exist_ok=True)
    if plan_md:
        (plan_dir / "plan.md").write_text(plan_md, encoding="utf-8")
    return plan_dir


def test_red_first_side_effect_stays_in_worktree(tmp_path, monkeypatch, capsys):
    plan_dir = make_plan(tmp_path)
    repo = plan_dir.parent
    monkeypatch.chdir(repo)
    tasks = [{"id": "T1", "files": ["src/a.py"], "red_first": True,
              "acceptance": "python -c \"open('SIDE_MARKER','w').write('x');"
                            " raise SystemExit(1)\""}]
    code = lint_mod.lint(plan_dir, tasks, passed=set())
    out = capsys.readouterr().out
    assert code == 0
    assert "skipped red-first" not in out
    assert "changed the main tree" not in out
    assert not (repo / "SIDE_MARKER").exists()


def test_red_first_timeout_is_warn(tmp_path, monkeypatch, capsys):
    plan_dir = make_plan(tmp_path)
    repo = plan_dir.parent
    monkeypatch.chdir(repo)
    monkeypatch.setattr(lint_mod, "RED_FIRST_TIMEOUT", 1)
    tasks = [{"id": "T1", "files": ["src/a.py"], "red_first": True,
              "acceptance": "python -c \"import time; time.sleep(10)\""}]
    start = time.time()
    code = lint_mod.lint(plan_dir, tasks, passed=set())
    elapsed = time.time() - start
    out = capsys.readouterr().out
    assert code == 0
    assert "WARN" in out
    assert "timed out" in out
    assert elapsed < 8


def test_red_first_main_tree_change_warns(tmp_path, monkeypatch, capsys):
    plan_dir = make_plan(tmp_path)
    repo = plan_dir.parent
    monkeypatch.chdir(repo)
    target = (repo / "LEAK_MARKER").as_posix()
    tasks = [{"id": "T1", "files": ["src/a.py"], "red_first": True,
              "acceptance": f"python -c \"open('{target}','w').write('leak');"
                            " raise SystemExit(1)\""}]
    code = lint_mod.lint(plan_dir, tasks, passed=set())
    out = capsys.readouterr().out
    assert code == 0
    assert "changed the main tree" in out
    assert "LEAK_MARKER" in out
