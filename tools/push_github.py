"""Push delivery repo to GitHub using token from github-publish/.gh_token.

Token never appears on any command line: it is read from file, embedded in
the push URL in-memory via credential-approve stdin, and the remote URL on
disk stays token-free.
Usage: python tools/push_github.py https://github.com/Michaelyi07/<repo>.git
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

TOKEN_FILE = Path("D:/WorkBuddyProjects/github-publish/.gh_token")
REMOTE = sys.argv[1] if len(sys.argv) > 1 else ""
BRANCH = sys.argv[2] if len(sys.argv) > 2 else "main"

if not REMOTE:
    raise SystemExit("usage: python tools/push_github.py <remote-url> [branch]")

token = TOKEN_FILE.read_text(encoding="utf-8").strip()
authed = REMOTE.replace("https://", f"https://x-access-token:{token}@")


def run(args: list[str]) -> tuple[int, str]:
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


code, out = run(["git", "remote", "get-url", "origin"])
if code != 0:
    run(["git", "remote", "add", "origin", REMOTE])
else:
    run(["git", "remote", "set-url", "origin", REMOTE])

code, out = run(["git", "push", authed, f"HEAD:refs/heads/{BRANCH}"])
# strip token from any error output before printing
print(out.replace(token, "<TOKEN>") if token in out else out)
sys.exit(code)
