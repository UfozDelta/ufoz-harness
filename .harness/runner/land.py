"""`run_plan.py <slug> --land`: the user's one command to bring a finished worktree
plan into the main tree.

Order: a git merge brings in the code changes, then the worktree's plan records are
copied into .harness/plans/<slug> and committed there, so the main tree stays clean.
The merge is tried first as a fast-forward; if that fails (main moved on), a
`merge --no-ff` creates a merge commit instead. If that fallback also fails, the merge
is aborted and everything is left in place for manual recovery. On success, drop the
junctions, the worktree and the branch.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import worktree
from .plan import report_result
from .procs import lock_stale


def _git(*args, **kwargs):
    return subprocess.run(["git", *args], capture_output=True, check=False, **kwargs)


def _known_worktrees():
    out = _git("worktree", "list", "--porcelain").stdout.decode("utf-8", "replace")
    return [Path(line[len("worktree "):]).resolve()
            for line in out.splitlines() if line.startswith("worktree ")]


def land(slug):
    """Apply the worktree changes of `slug` to the current (main) tree with a merge
    (fast-forward first, then `merge --no-ff` if the fast-forward is not possible),
    then remove the worktree. Returns 0 on success, 1 when there is nothing to land
    into or the merge fails."""
    wt = (Path.cwd() / worktree.path_for(slug)).resolve()
    if wt not in _known_worktrees():
        print(f"no worktree for {slug}")
        return 1
    lock = wt / ".harness" / "plans" / slug / "run.lock"
    if lock.exists():
        if not lock_stale(lock):
            print("run in progress")
            return 1
        print("removing stale run lock (its process is gone)")
        lock.unlink()

    # `worktree remove --force` below deletes whatever is not on the branch: refuse to land a
    # plan that has unpassed tasks or uncommitted work, so nothing is lost silently.
    plan_dir = wt / ".harness" / "plans" / slug
    try:
        task_ids = [t["id"] for t in json.loads((plan_dir / "tasks.json").read_text(
            encoding="utf-8")).get("tasks", [])]
    except (OSError, ValueError, KeyError):
        task_ids = []
    unpassed = []
    for tid in task_ids:
        try:
            result = report_result((plan_dir / "items" / f"{tid}.report.md").read_text(encoding="utf-8"))
        except OSError:
            result = ""
        if result != "pass":
            unpassed.append(tid)
    if unpassed:
        print(f"not landing {slug}: tasks not passed: {unpassed}")
        return 1
    dirty = _git("-C", str(wt), "status", "--porcelain", "--", ".",
                 f":(exclude).harness/plans/{slug}").stdout.decode("utf-8", "replace").strip()
    if dirty:
        print(f"not landing {slug}: uncommitted changes in the worktree would be lost:\n{dirty}")
        return 1

    # Count the files that will change (for the report message)
    numstat = _git("diff", "--numstat", f"HEAD...harness/{slug}", "--", ".",
                    f":(exclude).harness/plans/{slug}").stdout.decode("utf-8", "replace")
    changed = len([line for line in numstat.splitlines() if line.strip()])

    # Attempt the fast-forward merge
    merge = _git("merge", "--ff-only", f"harness/{slug}")
    if merge.returncode != 0:
        # Main moved on: fall back to a real merge commit instead of giving up.
        merge = _git("merge", "--no-ff", "-m", f"land {slug}", f"harness/{slug}")
        if merge.returncode != 0:
            _git("merge", "--abort")  # a failed merge left MERGE_HEAD behind
            print(f"merge conflict landing {slug}; aborted, worktree kept: "
                  "resolve by hand or rebase harness/<slug>")
            print(merge.stderr.decode("utf-8", "replace").strip())
            print(merge.stdout.decode("utf-8", "replace").strip())
            return 1

    # Copy plan records after the merge: the branch may already carry tracked ones (SUMMARY.md),
    # and an untracked copy in this tree would make the merge abort.
    src = wt / ".harness" / "plans" / slug
    if src.is_dir():
        plan_dir = Path(".harness") / "plans" / slug
        plan_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, plan_dir, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("run.lock"))
        # Commit the copied records so the main tree stays clean. No -f: gitignored
        # files (logs/, land.patch, baseline) stay out. The pathspec commit keeps
        # unrelated staged work from being swept in.
        _git("add", f".harness/plans/{slug}")
        if _git("diff", "--cached", "--quiet", "--", f".harness/plans/{slug}").returncode != 0:
            commit = _git("commit", "-m", f"harness({slug}): plan records",
                          "--", f".harness/plans/{slug}")
            if commit.returncode != 0:
                print(f"warning: could not commit plan records for {slug}: "
                      + commit.stderr.decode("utf-8", "replace").strip())

    # Success: clean up the worktree and branch
    for name in worktree.SHARED_DIRS:
        link = wt / name
        if os.path.isjunction(link):
            os.rmdir(link)  # the link only, never the shared target
    _git("worktree", "remove", "--force", str(wt))
    if wt.is_dir() and not any(wt.iterdir()):
        try:
            wt.rmdir()  # git left an empty dir behind; Windows may still hold a handle
        except OSError:
            pass
    _git("branch", "-D", f"harness/{slug}")
    print(f"landed {slug}: {changed} files")
    return 0
