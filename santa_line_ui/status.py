"""Public status page: the Santa hotline number and the health of each moving part.

Nothing secret is exposed: each component reports only ok / warn / down and a short note.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx


OK, WARN, DOWN = "ok", "warn", "down"


async def _storage(repo: Any, settings: Any) -> dict[str, Any]:
    kind = "MongoDB" if settings.mongodb_uri else "In-memory (lost on restart)"
    ping = getattr(repo, "ping", None)
    try:
        if ping:
            await asyncio.wait_for(ping(), timeout=3)
    except Exception as exc:
        return _row("Storage", DOWN, f"{kind}: {type(exc).__name__}")
    return _row("Storage", OK if settings.mongodb_uri else WARN, kind)


async def _public_url(settings: Any) -> dict[str, Any]:
    base = settings.public_base_url
    if not base:
        return _row("Public URL / tunnel", WARN, "PUBLIC_BASE_URL not set; not checked")
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            resp = await client.get(f"{base}/health")
        if resp.status_code == 200:
            return _row("Public URL / tunnel", OK, "Reachable from the internet")
        return _row("Public URL / tunnel", DOWN, f"Answered HTTP {resp.status_code}")
    except Exception as exc:
        return _row("Public URL / tunnel", DOWN, f"Unreachable: {type(exc).__name__}")


def _row(name: str, status: str, detail: str) -> dict[str, Any]:
    return {"name": name, "status": status, "detail": detail}


async def collect(settings: Any, repo: Any, started_at: float) -> dict[str, Any]:
    storage, public = await asyncio.gather(_storage(repo, settings), _public_url(settings))
    components = [
        _row("Santa Line server", OK, "Accepting requests"),
        storage,
        public,
        _row(
            "Twilio webhook security",
            OK if settings.twilio_auth_token else WARN,
            "Signatures required"
            if settings.twilio_auth_token
            else "Unsigned requests allowed (local testing only)",
        ),
        _row(
            "OpenAI (Santa's brain)",
            OK if settings.openai_api_key else DOWN,
            f"Model {settings.model}" if settings.openai_api_key else "No API key configured",
        ),
        _row(
            "Elf helpline transfer",
            OK if settings.elf_helpline_number else WARN,
            "Configured" if settings.elf_helpline_number else "Not configured; no live transfer",
        ),
        _row(
            "Elves' admin API",
            OK if settings.admin_token else WARN,
            "Enabled" if settings.admin_token else "Disabled (no ADMIN_TOKEN)",
        ),
    ]
    statuses = {c["status"] for c in components}
    overall = DOWN if DOWN in statuses else WARN if WARN in statuses else OK
    return {
        "phone_number": settings.hotline_number,
        "overall": overall,
        "uptime_seconds": int(time.time() - started_at),
        "components": components,
    }


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Santa Line status</title>
<style>
 :root{color-scheme:light dark;--ok:#1a7f37;--warn:#9a6700;--down:#cf222e}
 body{font:16px/1.5 system-ui,sans-serif;max-width:640px;margin:0 auto;padding:2rem 1rem}
 h1{margin:0 0 .25rem} .num{font-size:2.2rem;font-weight:700;margin:.5rem 0}
 .num a{color:inherit;text-decoration:none}
 .banner{padding:.6rem 1rem;border-radius:8px;font-weight:600;margin:1rem 0;color:#fff}
 .banner.ok{background:var(--ok)}.banner.warn{background:var(--warn)}.banner.down{background:var(--down)}
 ul{list-style:none;padding:0;margin:0}
 li{display:flex;gap:.75rem;align-items:baseline;padding:.6rem 0;border-bottom:1px solid #8883}
 .dot{width:.8rem;height:.8rem;border-radius:50%;flex:none;align-self:center}
 .dot.ok{background:var(--ok)}.dot.warn{background:var(--warn)}.dot.down{background:var(--down)}
 .name{font-weight:600}.detail{opacity:.7;font-size:.9rem;display:block}
 footer{opacity:.6;font-size:.85rem;margin-top:1rem}
</style></head><body>
<h1>🎅 Santa Line</h1>
<div>Call Santa at</div>
<div class="num"><a id="num" href="#">…</a></div>
<div id="banner" class="banner warn">Checking…</div>
<ul id="list"></ul>
<footer id="foot"></footer>
<script>
const label={ok:"All systems operational",warn:"Running with warnings",down:"Something is down"};
function esc(s){const d=document.createElement("div");d.textContent=s;return d.innerHTML}
async function refresh(){
 try{
  const r=await fetch("/api/status");const d=await r.json();
  const n=document.getElementById("num");n.textContent=d.phone_number;
  n.href="tel:"+d.phone_number.replace(/[^+\\d]/g,"");
  const b=document.getElementById("banner");b.className="banner "+d.overall;b.textContent=label[d.overall];
  document.getElementById("list").innerHTML=d.components.map(c=>
   `<li><span class="dot ${c.status}"></span><span><span class="name">${esc(c.name)}</span>`+
   `<span class="detail">${esc(c.detail)}</span></span></li>`).join("");
  const m=Math.floor(d.uptime_seconds/60);
  document.getElementById("foot").textContent=`Up ${m} min · updated ${new Date().toLocaleTimeString()}`;
 }catch(e){
  const b=document.getElementById("banner");b.className="banner down";b.textContent="Status unavailable: server unreachable";
 }
}
refresh();setInterval(refresh,10000);
</script></body></html>
"""
