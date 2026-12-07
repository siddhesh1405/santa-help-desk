"""Builds docs/showcase.html: one self-contained page that explains how Santa Line works
and embeds README.md, RUNBOOK.md and walkthrough.md (rendered) as tabs.

No third-party dependencies: a small Markdown renderer covers the subset these docs use.
Called by scripts/sync_docs.py, so `make docs` / `make check-docs` keep it in step.
"""
from __future__ import annotations

import base64
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAB_FOR_FILE = {"readme.md": "readme", "runbook.md": "runbook", "walkthrough.md": "walkthrough"}

# ----------------------------------------------------------------------------- markdown


def slugify(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text, flags=re.UNICODE)
    return text.replace(" ", "-")


class Renderer:
    def __init__(self, doc_id: str, images: dict[str, str]):
        self.doc = doc_id
        self.images = images
        self.slugs: dict[str, int] = {}
        self.toc: list[tuple[int, str, str]] = []

    # ---- inline
    def inline(self, text: str) -> str:
        stash: list[str] = []

        def keep(s: str) -> str:
            stash.append(s)
            return f"\x00{len(stash) - 1}\x00"

        text = re.sub(r"`([^`]+)`", lambda m: keep(f"<code>{html.escape(m[1], quote=False)}</code>"), text)
        text = re.sub(r"<(br|kbd|/kbd|sub|/sub|sup|/sup)\s*/?>", lambda m: keep(f"<{m[1]}>"), text)
        text = html.escape(text, quote=False)
        text = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", self._img, text)
        text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", self._link, text)
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
        text = re.sub(r"(?<![\w])_(?!\s)(.+?)(?<!\s)_(?![\w])", r"<em>\1</em>", text)
        text = re.sub(r"(?<![\"'>=])(https?://[^\s<)]+)", r'<a href="\1" target="_blank" rel="noopener">\1</a>', text)
        return re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m[1])], text)

    def _img(self, m: re.Match) -> str:
        alt, src = m[1], html.unescape(m[2])
        src = self.images.get(src, src)
        return f'<img src="{src}" alt="{alt}" loading="lazy">'

    def _link(self, m: re.Match) -> str:
        label, url = m[1], html.unescape(m[2])
        if re.match(r"https?://", url):
            return f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{label}</a>'
        if url.startswith("#"):
            return f'<a href="#{self.doc}-{url[1:]}" data-jump>{label}</a>'
        path, _, frag = url.partition("#")
        tab = TAB_FOR_FILE.get(Path(path).name.lower())
        if tab:
            target = f"{tab}-{frag}" if frag else tab
            return f'<a href="#{target}" data-jump>{label}</a>'
        return f'<span class="path" title="{html.escape(url)}">{label}</span>'

    # ---- blocks
    def render(self, md: str) -> str:
        return self._blocks(md.replace("\t", "    ").splitlines())

    def _blocks(self, lines: list[str]) -> str:
        out: list[str] = []
        i = 0
        n = len(lines)
        while i < n:
            line = lines[i]
            s = line.strip()
            if not s:
                i += 1
            elif s.startswith("<!--"):
                while i < n and "-->" not in lines[i]:
                    i += 1
                i += 1
            elif s.startswith("```"):
                lang = s[3:].strip()
                i += 1
                code = []
                while i < n and not lines[i].strip().startswith("```"):
                    code.append(lines[i])
                    i += 1
                i += 1
                out.append(self._code(code, lang))
            elif re.match(r"#{1,6}\s", s):
                level = len(s) - len(s.lstrip("#"))
                text = s[level:].strip()
                slug = slugify(text)
                count = self.slugs.get(slug, 0)
                self.slugs[slug] = count + 1
                slug = slug if count == 0 else f"{slug}-{count}"
                self.toc.append((level, re.sub(r"[`*]", "", text), slug))
                out.append(f'<h{level} id="{self.doc}-{slug}">{self.inline(text)}</h{level}>')
                i += 1
            elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", s):
                out.append("<hr>")
                i += 1
            elif s.startswith("|") and i + 1 < n and re.fullmatch(r"\|?[\s|:-]+\|?", lines[i + 1].strip()) and "-" in lines[i + 1]:
                j = i + 2
                while j < n and lines[j].strip().startswith("|"):
                    j += 1
                out.append(self._table(lines[i:j]))
                i = j
            elif s.startswith(">"):
                j = i
                while j < n and lines[j].strip().startswith(">"):
                    j += 1
                out.append(self._quote([re.sub(r"^\s*> ?", "", x) for x in lines[i:j]]))
                i = j
            elif re.match(r"(?:[-*+]|\d+\.)\s", s):
                i = self._list(lines, i, out)
            elif s.startswith("<"):
                out.append(s)
                i += 1
            else:
                j = i
                para = []
                while j < n and lines[j].strip() and not self._starts_block(lines[j].strip()):
                    para.append(lines[j].strip())
                    j += 1
                out.append(f"<p>{self.inline(' '.join(para))}</p>")
                i = max(j, i + 1)
        return "\n".join(out)

    @staticmethod
    def _starts_block(s: str) -> bool:
        return bool(
            s.startswith(("```", ">", "|", "<details", "</details", "<summary", "<!--"))
            or re.match(r"#{1,6}\s", s)
            or re.match(r"(?:[-*+]|\d+\.)\s", s)
        )

    @staticmethod
    def _code(code: list[str], lang: str) -> str:
        body = html.escape("\n".join(code), quote=False)
        label = f'<span class="lang">{html.escape(lang)}</span>' if lang else ""
        return f'<div class="codeblock">{label}<pre><code>{body}</code></pre></div>'

    def _table(self, rows: list[str]) -> str:
        def cells(r: str) -> list[str]:
            r = r.strip().strip("|")
            return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r)]

        head, body = cells(rows[0]), [cells(r) for r in rows[2:]]
        th = "".join(f"<th>{self.inline(c)}</th>" for c in head)
        tr = "".join("<tr>" + "".join(f"<td>{self.inline(c)}</td>" for c in r) + "</tr>" for r in body)
        return f'<div class="tablewrap"><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'

    def _quote(self, inner: list[str]) -> str:
        kind = "quote"
        m = re.match(r"\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$", inner[0]) if inner else None
        if m:
            kind = m[1].lower()
            inner = inner[1:]
        title = f'<div class="alert-title">{kind.capitalize()}</div>' if m else ""
        return f'<blockquote class="{kind}">{title}{self._blocks(inner)}</blockquote>'

    def _list(self, lines: list[str], i: int, out: list[str]) -> int:
        n = len(lines)
        items: list[dict] = []  # {indent, ordered, text, extra}
        while i < n:
            line = lines[i]
            m = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", line)
            if m:
                items.append({"indent": len(m[1]), "ordered": m[2][0].isdigit(), "text": m[3], "extra": []})
                i += 1
            elif not line.strip():
                # a blank line continues the list only if the next non-blank line is indented or a bullet
                j = i
                while j < n and not lines[j].strip():
                    j += 1
                if j < n and items and (lines[j].startswith("  ") or re.match(r"^\s*([-*+]|\d+\.)\s", lines[j])):
                    i = j
                else:
                    break
            elif items and line.startswith(" ") :
                if line.strip().startswith("```"):
                    lang = line.strip()[3:].strip()
                    i += 1
                    code = []
                    while i < n and not lines[i].strip().startswith("```"):
                        code.append(lines[i].strip() if False else lines[i])
                        i += 1
                    i += 1
                    indent = min((len(c) - len(c.lstrip()) for c in code if c.strip()), default=0)
                    items[-1]["extra"].append(self._code([c[indent:] for c in code], lang))
                else:
                    items[-1]["text"] += " " + line.strip()
                    i += 1
            else:
                break
        out.append(self._build_list(items, 0)[0])
        return i

    def _build_list(self, items: list[dict], pos: int) -> tuple[str, int]:
        base = items[pos]["indent"]
        tag = "ol" if items[pos]["ordered"] else "ul"
        parts = []
        while pos < len(items) and items[pos]["indent"] >= base:
            it = items[pos]
            if it["indent"] > base:  # deeper than expected: treat as same level
                pass
            text = it["text"]
            box = ""
            cm = re.match(r"\[( |x|X)\]\s+(.*)$", text)
            if cm:
                box = f'<input type="checkbox" disabled{" checked" if cm[1] != " " else ""}> '
                text = cm[2]
            pos += 1
            sub = ""
            if pos < len(items) and items[pos]["indent"] > base:
                sub, pos = self._build_list(items, pos)
            parts.append(f'<li>{box}{self.inline(text)}{"".join(it["extra"])}{sub}</li>')
            if pos < len(items) and items[pos]["indent"] < base:
                break
        return f"<{tag}>{''.join(parts)}</{tag}>", pos


def render_doc(doc_id: str, md: str, images: dict[str, str]) -> tuple[str, str]:
    r = Renderer(doc_id, images)
    body = r.render(md)
    toc = "".join(
        f'<a class="toc{lvl}" href="#{doc_id}-{slug}" data-jump>{html.escape(text)}</a>'
        for lvl, text, slug in r.toc
        if lvl in (2, 3)
    )
    return body, toc


# ----------------------------------------------------------------------------- page

OVERVIEW = """
<section class="hero">
  <p class="eyebrow">Twilio ConversationRelay + OpenAI + MongoDB</p>
  <h1>🎅 Santa Line</h1>
  <p class="lede">A coworker dials a phone number and talks to Santa. Santa asks who's calling, writes their
  Christmas wishes on his list, notes good deeds for the nice list, and says goodbye. Organizers read the list afterwards.</p>
  <div class="number">+1 251 313 7980</div>
</section>

<h2 id="overview-flow">How a call flows</h2>
<p>Twilio handles the audio: ConversationRelay turns the caller's speech into text and Santa's text back into speech.
This app only exchanges <strong>text</strong> with it over a WebSocket, and in between asks the LLM what Santa says next.</p>

<div class="arch">
  <div class="node ext"><b>Caller</b><span>dials the number</span></div>
  <div class="arrow">→</div>
  <div class="node ext"><b>Twilio Voice</b><span>speech-to-text, text-to-speech</span></div>
  <div class="arrow">⇄</div>
  <div class="node app"><b>Santa Line</b><span>FastAPI: <code>/twiml</code> <code>/ws</code> <code>/call-ended</code></span></div>
  <div class="arrow">⇄</div>
  <div class="stack">
    <div class="node ext"><b>OpenAI</b><span>streams Santa's reply, calls tools</span></div>
    <div class="node store"><b>SantaRepository</b><span>memory <i>or</i> MongoDB</span></div>
  </div>
</div>

<ol class="steps">
  <li><b>The call comes in → <code>POST /twiml</code></b><p>Twilio calls the webhook. The app checks the <code>X-Twilio-Signature</code> and returns TwiML that starts ConversationRelay, with a single-use, expiring token in the WebSocket URL.</p></li>
  <li><b>ConversationRelay connects → <code>WS /ws</code></b><p>Signature and token are checked, a <code>RelaySession</code> is created, and the <code>setup</code> message carries the call SID and caller number.</p></li>
  <li><b>The caller speaks → <code>prompt</code></b><p>The text goes into the history and the LLM turn starts as a separate asyncio task, so the socket keeps reading while Santa talks.</p></li>
  <li><b>Santa thinks and talks</b><p>Text streams to Twilio token by token, so Santa starts speaking before the sentence is finished. Tool calls run and their results go back to the model.</p></li>
  <li><b>Tools touch the list</b><p><code>save_person</code>, <code>add_wishes</code>, <code>remove_wish</code>, <code>read_wish_list</code>, <code>record_good_deed</code>, <code>flag_for_review</code>, <code>end_call</code>, and optionally <code>transfer_to_helper</code>. List tools only work for names introduced on <em>this</em> call.</p></li>
  <li><b>The caller talks over Santa → <code>interrupt</code></b><p>The running turn is cancelled and the history is trimmed to what the caller actually heard. Database writes are shielded from cancellation.</p></li>
  <li><b>Goodbye → <code>end_call</code></b><p>The farewell can't be interrupted. The app waits for it to finish speaking, then sends <code>end</code>.</p></li>
  <li><b>The session ends → <code>POST /call-ended</code></b><p>The app hangs up, or dials the elf helpline for a transfer. The call record is saved when the WebSocket closes.</p></li>
</ol>

<h2 id="overview-status">Check it's healthy: the status page</h2>
%%STATUS%%

<h2 id="overview-run">Run it</h2>
<div class="codeblock"><span class="lang">bash</span><pre><code>uv sync
cp .env.example .env     # set OPENAI_API_KEY and TWILIO_AUTH_TOKEN
make run                 # listens on :8000
ngrok http 8000          # second terminal; put the URL in PUBLIC_BASE_URL, then make restart</code></pre></div>
<p>Then point your Twilio number's <strong>A call comes in</strong> at <strong>Webhook</strong> →
<code>https://&lt;your-ngrok-host&gt;/twiml</code> (POST). The <code>/twiml</code> path is required, and it must be a Webhook, not a Studio Flow.</p>

<h2 id="overview-docs">Which document do I read?</h2>
<div class="cards">
  <a class="card" href="#walkthrough" data-jump><b>Walkthrough</b><span>Fresh checkout to first call in about 20 minutes, plus a tour of the code.</span></a>
  <a class="card" href="#readme" data-jump><b>README</b><span>Reference: configuration table, tools, MongoDB schema, admin API.</span></a>
  <a class="card" href="#runbook" data-jump><b>RUNBOOK</b><span>The workshop version: build Santa in <code>build/</code> with tasks, solutions and checkpoints.</span></a>
</div>
"""

CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1f2328;--mut:#656d76;--line:#d0d7de;--soft:#f6f8fa;--acc:#c0392b;--link:#0969da;
 --note:#0969da;--tip:#1a7f37;--important:#8250df;--warning:#9a6700;--caution:#cf222e}
@media(prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--mut:#8d96a0;--line:#30363d;--soft:#161b22;--acc:#ff6b5e;--link:#4493f8;
 --note:#4493f8;--tip:#3fb950;--important:#ab7df8;--warning:#d29922;--caution:#f85149}}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:4.5rem}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:10;background:var(--bg);border-bottom:1px solid var(--line);display:flex;gap:.25rem;align-items:center;padding:.5rem 1rem;flex-wrap:wrap}
header .brand{font-weight:700;margin-right:1rem}
header a.tab{padding:.4rem .8rem;border-radius:6px;color:var(--mut);text-decoration:none;font-weight:600}
header a.tab:hover{background:var(--soft)}header a.tab.on{color:var(--fg);background:var(--soft);box-shadow:inset 0 -2px var(--acc)}
.layout{display:flex;max-width:84rem;margin:0 auto;padding:0 1rem}
nav.toc{width:16rem;flex:none;position:sticky;top:3.6rem;align-self:flex-start;max-height:calc(100vh - 4rem);overflow:auto;padding:1rem 1rem 1rem 0;font-size:.85rem}
nav.toc a{display:block;color:var(--mut);text-decoration:none;padding:.15rem 0}nav.toc a:hover{color:var(--fg)}nav.toc a.toc3{padding-left:.9rem}
main{flex:1;min-width:0;padding:1.5rem 0 4rem 1.5rem}
section.tabpane{display:none}section.tabpane.on{display:block}
section.tabpane.overview{max-width:68rem;margin:0 auto}
h1,h2,h3,h4{line-height:1.25}h2{border-bottom:1px solid var(--line);padding-bottom:.3rem;margin-top:2.2rem}
a{color:var(--link)}span.path{font-family:ui-monospace,Menlo,monospace;font-size:.88em;border-bottom:1px dotted var(--mut);cursor:help}
code{font:.88em ui-monospace,Menlo,monospace;background:var(--soft);padding:.1rem .35rem;border-radius:5px;border:1px solid var(--line)}
.codeblock{position:relative;margin:1rem 0}.codeblock pre{margin:0;background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:1rem;overflow:auto}
.codeblock pre code{background:none;border:0;padding:0;font-size:.85rem;line-height:1.5}
.codeblock .lang{position:absolute;top:.35rem;right:.6rem;font-size:.7rem;color:var(--mut);text-transform:uppercase}
.tablewrap{overflow:auto;margin:1rem 0}table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{border:1px solid var(--line);padding:.45rem .65rem;text-align:left;vertical-align:top}th{background:var(--soft)}
img{max-width:100%;border-radius:8px;border:1px solid var(--line)}p.shot,.shot{text-align:center}
blockquote{margin:1rem 0;padding:.1rem 1rem;border-left:4px solid var(--line);color:var(--mut)}
blockquote.note,blockquote.tip,blockquote.important,blockquote.warning,blockquote.caution{color:var(--fg);background:var(--soft);border-radius:0 8px 8px 0}
blockquote.note{border-color:var(--note)}blockquote.tip{border-color:var(--tip)}blockquote.important{border-color:var(--important)}
blockquote.warning{border-color:var(--warning)}blockquote.caution{border-color:var(--caution)}
.alert-title{font-weight:700;margin-top:.5rem}blockquote.note .alert-title{color:var(--note)}blockquote.tip .alert-title{color:var(--tip)}
blockquote.important .alert-title{color:var(--important)}blockquote.warning .alert-title{color:var(--warning)}blockquote.caution .alert-title{color:var(--caution)}
details{margin:1rem 0;border:1px solid var(--line);border-radius:8px;padding:.2rem 1rem}summary{cursor:pointer;font-weight:600;padding:.5rem 0}
hr{border:0;border-top:1px solid var(--line);margin:2rem 0}li{margin:.2rem 0}
.hero{text-align:center;padding:2rem 0 1rem}.hero h1{font-size:3rem;margin:.2rem 0}.eyebrow{color:var(--acc);font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:.8rem;margin:0}
.lede{font-size:1.15rem;color:var(--mut);max-width:42rem;margin:0 auto}.number{font-size:2.2rem;font-weight:800;margin-top:1rem;letter-spacing:.02em}
.arch{display:flex;align-items:center;gap:.4rem;flex-wrap:wrap;justify-content:center;margin:1.5rem 0}
.arch .arrow{font-size:1.5rem;color:var(--mut)}.stack{display:flex;flex-direction:column;gap:.6rem}
.node{border:1px solid var(--line);border-radius:10px;padding:.6rem .8rem;background:var(--soft);min-width:8rem;max-width:13rem;text-align:center}
.node b{display:block}.node span{font-size:.8rem;color:var(--mut)}.node.app{border-color:var(--acc);box-shadow:0 0 0 2px color-mix(in srgb,var(--acc) 25%,transparent)}
.node.store{border-style:dashed}
ol.steps{counter-reset:s;list-style:none;padding:0}ol.steps li{counter-increment:s;position:relative;padding:.2rem 0 .6rem 3rem;margin:0}
ol.steps li::before{content:counter(s);position:absolute;left:0;top:.1rem;width:2rem;height:2rem;border-radius:50%;background:var(--acc);color:#fff;font-weight:700;display:grid;place-items:center}
ol.steps li p{margin:.2rem 0 0;color:var(--mut)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:1rem;margin:1rem 0}
.card{display:block;border:1px solid var(--line);border-radius:10px;padding:1rem;text-decoration:none;color:var(--fg);background:var(--soft)}
.card:hover{border-color:var(--acc)}.card b{display:block;font-size:1.1rem;margin-bottom:.2rem}.card span{color:var(--mut);font-size:.9rem}
footer{border-top:1px solid var(--line);color:var(--mut);font-size:.8rem;text-align:center;padding:1.5rem}
@media(max-width:60rem){nav.toc{display:none}main{padding-left:0}}
"""

JS = """
const tabs=['overview','readme','runbook','walkthrough'];
function show(hash){
  hash=(hash||location.hash||'#overview').slice(1)||'overview';
  const tab=tabs.find(t=>hash===t||hash.startsWith(t+'-'))||'overview';
  document.querySelectorAll('.tabpane').forEach(e=>e.classList.toggle('on',e.id==='pane-'+tab));
  document.querySelectorAll('header a.tab').forEach(e=>e.classList.toggle('on',e.dataset.tab===tab));
  document.querySelectorAll('nav.toc').forEach(e=>e.style.display=e.dataset.tab===tab?'':'none');
  const el=document.getElementById(hash);
  if(el&&hash!==tab)el.scrollIntoView(); else window.scrollTo(0,0);
}
window.addEventListener('hashchange',()=>show());show();
"""


def build(readme: str, runbook: str, walkthrough: str, status_md: str, status_png: bytes) -> str:
    uri = "data:image/png;base64," + base64.b64encode(status_png).decode()
    images = {"docs/status-page.png": uri}

    status_html = Renderer("overview", images).render(status_md)
    overview = OVERVIEW.replace("%%STATUS%%", status_html)

    docs = {}
    for doc_id, md in (("readme", readme), ("runbook", runbook), ("walkthrough", walkthrough)):
        docs[doc_id] = render_doc(doc_id, md, images)

    labels = [("overview", "How it works"), ("walkthrough", "Walkthrough"), ("readme", "README"), ("runbook", "RUNBOOK")]
    header = "".join(f'<a class="tab" data-tab="{t}" href="#{t}" data-jump>{html.escape(l)}</a>' for t, l in labels)
    navs = "".join(f'<nav class="toc" data-tab="{k}">{v[1]}</nav>' for k, v in docs.items())
    panes = f'<section class="tabpane overview" id="pane-overview">{overview}</section>' + "".join(
        f'<section class="tabpane" id="pane-{k}">{v[0]}</section>' for k, v in docs.items()
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Santa Line: how it works</title>
<style>{CSS}</style></head><body>
<header><span class="brand">🎅 Santa Line</span>{header}</header>
<div class="layout">{navs}<main>{panes}</main></div>
<footer>Generated by scripts/sync_docs.py from README.md, RUNBOOK.md, walkthrough.md and docs/status-page.md. Do not edit by hand.</footer>
<script>{JS}</script></body></html>
"""
