"""Instructor check: the four commented-out "live code" blocks in build/ really work.

Copies build/ to a temp directory, uncomments every block that follows a
"# --- solution:" marker (in storage/mongo.py and list_page.py), then runs the live1-live4
tests against that copy. Your real build/ files are never modified.

    make check-live-code
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["santa_line/storage/mongo.py", "santa_line/list_page.py"]
MARKER = "# --- solution:"
# A block ends at the next banner ("# ====") or the first line that is not a comment.
BANNER = re.compile(r"^\s*# ={10,}")


def uncomment(text: str) -> tuple[str, int]:
    out, blocks, active = [], 0, False
    for line in text.split("\n"):
        if MARKER in line:
            active, blocks = True, blocks + 1
            out.append(line)
            continue
        if active:
            if BANNER.match(line) or not (line.strip() == "" or line.lstrip().startswith("#")):
                active = False
            elif line.strip() == "#":
                out.append("")
                continue
            elif line.lstrip().startswith("# "):
                indent = line[: len(line) - len(line.lstrip())]
                out.append(indent + line.lstrip()[2:])
                continue
        out.append(line)
    return "\n".join(out), blocks


def apply_model_answers(build: Path) -> None:
    """The live-code tests set up data through the earlier exercises (5.3 and 5.4), so give the
    temp copy the finished versions of those methods."""
    plan = {
        "santa_line/storage/mongo.py": ("MongoRepository", {"_ensure_person", "add_wishes", "remove_wish"}),
        "santa_line/storage/mongo_facts.py": ("MongoFacts", {"remember_fact", "_vector_recall"}),
    }
    for rel, (cls_name, wanted) in plan.items():
        def spans(text: str) -> dict[str, tuple[int, int]]:
            cls = next(n for n in ast.parse(text).body if isinstance(n, ast.ClassDef) and n.name == cls_name)
            return {n.name: (n.lineno - 1, n.end_lineno) for n in cls.body
                    if isinstance(n, ast.AsyncFunctionDef) and n.name in wanted}

        target = build / rel
        mine = target.read_text().split("\n")
        finished = (ROOT / rel).read_text().split("\n")
        theirs = spans("\n".join(finished))
        for name, (a, b) in sorted(spans("\n".join(mine)).items(), key=lambda kv: -kv[1][0]):
            mine[a:b] = finished[theirs[name][0]:theirs[name][1]]
        target.write_text("\n".join(mine))


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp) / "build"  # keep "/build/" in the path: tests/conftest.py checks for it
        shutil.copytree(ROOT / "build", build, ignore=shutil.ignore_patterns("__pycache__"))
        total = 0
        for rel in FILES:
            path = build / rel
            text, blocks = uncomment(path.read_text())
            compile(text, str(path), "exec")  # fail early if an uncommented block is not valid Python
            path.write_text(text)
            total += blocks
            print(f"uncommented {blocks} solution block(s) in {rel}")
        if total != 4:
            print(f"expected 4 solution blocks (3 in mongo.py, 1 in list_page.py), found {total}")
            return 1
        apply_model_answers(build)
        env = {**os.environ, "PYTHONPATH": str(build)}
        cmd = ["uv", "run", "pytest", "-q", "-m", "live1 or live2 or live3 or live4", str(ROOT / "tests"),
               "--rootdir", str(ROOT), "-p", "no:cacheprovider"]
        return subprocess.call(cmd, cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main())
