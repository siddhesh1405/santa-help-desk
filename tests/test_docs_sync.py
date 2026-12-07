import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_status_page_docs_are_in_sync():
    """README, RUNBOOK and docs/status-page.html must match docs/status-page.md (run `make docs`)."""
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "sync_docs.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
