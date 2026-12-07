#!/usr/bin/env python3
"""Keep the docs in step: the status-page section in README.md, RUNBOOK.md and docs/status-page.html,
plus docs/showcase.html, which embeds README.md, RUNBOOK.md and walkthrough.md (see scripts/showcase.py).

Single source of truth: docs/status-page.md
  - README.md and RUNBOOK.md contain it between <!-- status-page:start --> / <!-- status-page:end -->
  - docs/status-page.html is generated from it

    python scripts/sync_docs.py          # rewrite the three files
    python scripts/sync_docs.py --check  # exit 1 if any is out of date (used by `make check-docs` and pytest)
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import showcase  # noqa: E402  (scripts/showcase.py)

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs" / "status-page.md"
HTML_OUT = ROOT / "docs" / "status-page.html"
SHOWCASE_OUT = ROOT / "docs" / "showcase.html"
SCREENSHOT = ROOT / "docs" / "status-page.png"
TARGETS = [ROOT / "README.md", ROOT / "RUNBOOK.md"]
BLOCK = re.compile(r"(<!-- status-page:start -->\n).*?(<!-- status-page:end -->)", re.S)


def inline(text: str, img_prefix: str = "") -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)",
                 lambda m: f'<img src="{m[2].removeprefix("docs/")}" alt="{m[1]}">', out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    return out


def render_body(md: str) -> str:
    parts = []
    for block in re.split(r"\n\s*\n", md.strip()):
        lines = block.splitlines()
        if lines[0].startswith("|"):
            rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines
                    if not re.fullmatch(r"\|?[\s|:-]+\|?", ln)]
            head, *rest = rows
            th = "".join(f"<th>{inline(c)}</th>" for c in head)
            tr = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rest)
            parts.append(f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>")
        elif lines[0].startswith("!["):
            parts.append(f"<p class=\"shot\">{inline(lines[0])}</p>")
        else:
            parts.append(f"<p>{inline(' '.join(lines))}</p>")
    return "\n".join(parts)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Santa Line: reading the status page</title>
<style>
 :root{{color-scheme:light dark}}
 body{{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}}
 img{{max-width:100%;max-height:34rem;border-radius:8px;border:1px solid #8884}}
 .shot{{text-align:center}}
 table{{border-collapse:collapse;width:100%;font-size:.92rem}}
 th,td{{border:1px solid #8886;padding:.45rem .6rem;text-align:left;vertical-align:top}}
 th{{background:#8882}}
 code{{background:#8883;padding:.05rem .3rem;border-radius:4px}}
 footer{{opacity:.6;font-size:.8rem;margin-top:2rem}}
</style></head><body>
<h1>Santa Line: reading the status page</h1>
{body}
<footer>Generated from docs/status-page.md by scripts/sync_docs.py. Do not edit by hand.</footer>
</body></html>
"""


def expected() -> dict[Path, str]:
    md = SOURCE.read_text().strip() + "\n"
    files = {HTML_OUT: PAGE.format(body=render_body(md))}
    for path in TARGETS:
        text = path.read_text()
        if not BLOCK.search(text):
            sys.exit(f"{path.name}: missing <!-- status-page:start --> / <!-- status-page:end --> markers")
        files[path] = BLOCK.sub(lambda m: m[1] + md + m[2], text)
    files[SHOWCASE_OUT] = showcase.build(
        readme=files[ROOT / "README.md"],
        runbook=files[ROOT / "RUNBOOK.md"],
        walkthrough=(ROOT / "walkthrough.md").read_text(),
        status_md=md,
        status_png=SCREENSHOT.read_bytes(),
    )
    return files


def main() -> int:
    check = "--check" in sys.argv
    stale = [p for p, new in expected().items() if not p.exists() or p.read_text() != new]
    if check:
        for p in stale:
            print(f"out of date: {p.relative_to(ROOT)}")
        if stale:
            print("run: make docs")
        return 1 if stale else 0
    for p, new in expected().items():
        if p in stale:
            p.write_text(new)
            print(f"updated {p.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
