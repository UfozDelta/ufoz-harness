from pathlib import Path
t = Path(".harness/HARNESS.md").read_text(encoding="utf-8")
n = len(t.split())
assert 300 <= n <= 480, n
for k in ("docs/ARCHITECTURE.md", "Clean tree", "--relock-only", "--land", "--pending", "Blocked on me:", "Failures", "agent:haiku"):
    assert k in t, k
assert Path("docs/ARCHITECTURE.md").exists()
