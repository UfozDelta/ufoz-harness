import subprocess
from pathlib import Path
a = Path("docs/ARCHITECTURE.md").read_text(encoding="utf-8")
old = subprocess.run(["git", "show", "HEAD:docs/ARCHITECTURE.md"], capture_output=True, text=True, encoding="utf-8").stdout
assert "## 8. Harness rules (moved from HARNESS.md)" in a
assert a.startswith(old.rstrip()[:2000]) and old.rstrip() in a, "sections 1-7 changed"
sec = a.split("## 8. Harness rules", 1)[1]
for k in ("--relock-only", "--land", "pi-launcher", "--bench"):
    assert k in sec, k
