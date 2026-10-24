import subprocess
from pathlib import Path
old = subprocess.run(["git", "show", "HEAD:log.md"], capture_output=True, text=True, encoding="utf-8").stdout
new = Path("log.md").read_text(encoding="utf-8")
arc = Path("docs/log-archive.md").read_text(encoding="utf-8")
assert len(new.split()) < len(old.split()) - 200
assert "docs/log-archive.md" in new and "Fixed" in arc
for l in old.splitlines():
    if "Open" in l:
        assert l in new, l[:80]
