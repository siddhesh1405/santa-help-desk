"""Santa's List: a passphrase-gated page to look people up by name and watch their list update."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .storage.models import normalize_key

log = logging.getLogger(__name__)
Text = Field(min_length=1, max_length=200)


class Clean(BaseModel):
    """Request bodies: trim whitespace, and reject text with nothing in it (e.g. "  " or "!!!")."""

    model_config = ConfigDict(str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def not_empty(cls, value, info):
        if isinstance(value, str) and info.field_name != "team" and not normalize_key(value):
            raise ValueError("can't be empty")
        return value


class NewText(Clean):
    text: str = Text


class EditText(Clean):
    old: str = Text
    new: str = Text


class NewPerson(Clean):
    name: str = Field(min_length=1, max_length=80)
    team: str | None = Field(default=None, max_length=80)


class Rename(Clean):
    name: str = Field(min_length=1, max_length=80)


MANUAL_PHONE = "manual"  # people added by hand have no caller; this can never match a real number


class TeamUpdate(Clean):
    team: str = Field(max_length=80)

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Santa's List</title>
<style>
 :root{--red:#b3202a;--dark-red:#7d1219;--green:#165b33;--gold:#f2c14e;--cream:#fffaf0}
 *{box-sizing:border-box}
 body{margin:0;font-family:"Trebuchet MS",system-ui,sans-serif;color:#2b2118;min-height:100vh;
  background:linear-gradient(180deg,#0f3d26 0,#165b33 180px,#fffaf0 180px)}
 body::before{content:"";position:fixed;inset:0;pointer-events:none;opacity:.35;
  background-image:radial-gradient(#fff 1.5px,transparent 2px),radial-gradient(#fff 1px,transparent 1.5px);
  background-size:90px 90px,55px 55px;background-position:0 0,30px 40px;
  animation:snow 18s linear infinite}
 @keyframes snow{to{background-position:20px 900px,10px 700px}}
 @media (prefers-reduced-motion:reduce){body::before{animation:none}}
 main{position:relative;max-width:760px;margin:0 auto;padding:1.5rem 1rem 3rem}
 header{text-align:center;color:var(--cream);padding:.5rem 0 1.2rem}
 h1{font-family:Georgia,serif;font-size:2.4rem;margin:.2rem 0;color:var(--gold);text-shadow:2px 2px 0 var(--dark-red)}
 .sub{margin:0;font-style:italic}
 .stripe{height:10px;border-radius:5px;margin:.6rem 0 1rem;
  background:repeating-linear-gradient(45deg,var(--red) 0 14px,#fff 14px 28px)}
 .search{display:flex;flex-wrap:wrap;gap:.5rem;background:var(--cream);border:3px solid var(--gold);
  border-radius:14px;padding:.8rem;box-shadow:0 4px 12px rgba(0,0,0,.25)}
 input{flex:1 1 180px;font-size:1rem;padding:.6rem .8rem;border:2px solid var(--green);border-radius:8px;background:#fff}
 input:focus{outline:3px solid var(--gold)}
 button{font-size:1rem;font-weight:bold;padding:.6rem 1.1rem;border:0;border-radius:8px;cursor:pointer;
  background:var(--red);color:#fff;box-shadow:0 3px 0 var(--dark-red)}
 button:hover{background:#c9252f} button:active{transform:translateY(2px);box-shadow:0 1px 0 var(--dark-red)}
 #msg{margin:.9rem 0;text-align:center;font-weight:bold}
 .muted{color:#5c4a3a}.err{color:var(--red)}
 .card{background:var(--cream);border:2px solid var(--green);border-left:10px solid var(--red);
  border-radius:12px;padding:.9rem 1.1rem;margin:.9rem 0;box-shadow:0 3px 8px rgba(0,0,0,.18)}
 h3{margin:0;font-family:Georgia,serif;color:var(--dark-red);font-size:1.35rem}
 h3::before{content:"\1F9DD  "}
 .team{color:var(--green);font-size:.9rem;font-weight:bold;margin-bottom:.4rem}
 .label{display:inline-block;margin-top:.4rem;padding:.1rem .6rem;border-radius:999px;font-size:.85rem;font-weight:bold}
 .wish{background:var(--red);color:#fff}.nice{background:var(--green);color:#fff}
 ul{margin:.3rem 0 .4rem;padding-left:1.3rem;list-style:none}
 .wishes li::before{content:"\1F381 "}.deeds li::before{content:"\2B50 "}
 li{margin:.15rem 0} li::before{margin-right:.4rem}
 h2{font-family:Georgia,serif;color:var(--gold);text-shadow:1px 1px 0 var(--dark-red);margin:1.6rem 0 .4rem}
 table{width:100%;border-collapse:collapse;background:var(--cream);border:2px solid var(--green);border-radius:10px;overflow:hidden;font-size:.9rem}
 th{background:var(--green);color:#fff;text-align:left;padding:.4rem .6rem} td{padding:.4rem .6rem;border-top:1px solid #e5d5c5}
 .num{font-family:ui-monospace,monospace;letter-spacing:1px}
 .flag{background:#fff0c2;color:var(--dark-red);font-weight:bold}
 .calls{margin:.3rem 0 .2rem;font-size:.85rem}.calls div{padding:.15rem 0;border-top:1px dotted #d9c7b3}
 .tag{display:inline-block;border-radius:999px;padding:0 .5rem;background:#e8f1ea;color:var(--green);font-weight:bold}
 .tag.warn{background:#fff0c2;color:var(--dark-red)}
 .tools{display:inline-flex;gap:.2rem;margin-left:.4rem}
 .tools button,.bar button,td button{font-size:.8rem;padding:.05rem .4rem;box-shadow:none;border:1px solid var(--green);
  background:#fff;color:var(--green);font-weight:normal;border-radius:6px}
 .tools button:hover,.bar button:hover,td button:hover{background:var(--green);color:#fff}
 .tools .del:hover,.bar .del:hover{background:var(--red);border-color:var(--red)}
 .bar{margin-top:.5rem;display:flex;flex-wrap:wrap;gap:.4rem}
 .bar .del{border-color:var(--red);color:var(--red)}
 footer{text-align:center;color:#5c4a3a;font-size:.85rem;margin-top:2rem}
</style></head><body><main>
<header><h1>&#127877; Santa's List &#127876;</h1>
<p class="sub">Check it twice &mdash; see who's naughty or nice, and what the elves are wrapping.</p></header>
<div class="stripe"></div>
<div class="search"><input id="pass" type="password" placeholder="Elf passphrase" autocomplete="off" aria-label="Passphrase">
<input id="name" placeholder="Name (blank = everyone)" autocomplete="off" aria-label="Name">
<button id="go">Check the list &#10024;</button>
<button id="addbtn" type="button" title="Add someone the phone line missed">+ Add a name</button></div>
<p id="msg" class="muted">Whisper the elf passphrase and a name. The list refreshes every 5 seconds.</p>
<div id="out"></div>
<h2>&#128222; Recent calls</h2>
<p class="muted" style="margin:.2rem 0">Numbers are blocked out; only the last two digits are shown.</p>
<table><thead><tr><th>When</th><th>Caller</th><th>Who</th><th>Length</th><th>Outcome</th><th></th></tr></thead>
<tbody id="calls"><tr><td colspan="6" class="muted">Enter the passphrase to see calls.</td></tr></tbody></table>
<footer>Made at the North Pole &#10052; Ho ho ho!</footer></main>
<script>
const $ = id => document.getElementById(id);
let timer = null;
function when(iso){return new Date(iso).toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});}
function len(sec){return sec===null?'live':(Math.floor(sec/60)+'m '+String(sec%60).padStart(2,'0')+'s');}
function btn(label, fn, cls){const b=el('button',label,cls); b.type='button'; b.onclick=fn; return b;}
async function write(method, path, body){
  const r = await fetch(path, {method, cache:'no-store',
    headers:{Authorization:'Bearer ' + $('pass').value, 'Content-Type':'application/json'},
    body: body===undefined ? undefined : JSON.stringify(body)});
  if(!r.ok){
    let why = 'Error '+r.status;
    try{ const j = await r.json(); if(typeof j.detail==='string') why = j.detail; else if(j.detail) why='That text is not allowed (1-200 characters).'; }catch(e){}
    $('msg').textContent = why; $('msg').className='err'; return false;
  }
  await load(); return true;
}
function itemList(p, kind, items, cls){
  const ul = el('ul', undefined, cls);
  if(!items.length) ul.append(el('li','(none yet)'));
  for(const it of items){
    const text = kind==='wishes' ? it : it;
    const li = el('li', text);
    const t = el('span', undefined, 'tools');
    t.append(btn('\u270f\ufe0f', () => edit(p,kind,text)), btn('\ud83d\uddd1', () => removeItem(p,kind,text), 'del'));
    li.append(t); ul.append(li);
  }
  return ul;
}
const path = (p,kind) => '/api/list/' + p.id + '/' + kind;
async function add(p,kind){
  const text = prompt(kind==='wishes' ? 'New wish for '+p.name+':' : 'New good deed for '+p.name+':');
  if(text && text.trim()) await write('POST', path(p,kind), {text});
}
async function edit(p,kind,old){
  const text = prompt('Change it to:', old);
  if(text && text.trim() && text!==old) await write('PUT', path(p,kind), {old, new:text});
}
async function removeItem(p,kind,text){
  if(confirm('Remove "'+text+'" from '+p.name+"'s list?")) await write('DELETE', path(p,kind)+'?text='+encodeURIComponent(text));
}
async function addPerson(path){
  const name = prompt('Name to add (fix what the phone line heard):');
  if(!name || !name.trim()) return;
  const team = prompt('Team (optional):', '');
  await write('POST', path, {name, team: team && team.trim() ? team : null});
}
const addManual = () => addPerson('/api/list');
const addName = p => addPerson('/api/list/' + p.id + '/people');
async function rename(p){
  const name = prompt('Correct name for "'+p.name+'":', p.name);
  if(!name || !name.trim() || name===p.name) return;
  if(await write('POST', '/api/list/'+p.id+'/rename', {name}) ) $('msg').textContent='Renamed. If '+name.trim()+' was already on the list, the two were merged.';
}
async function nameCall(x){
  const name = prompt('Who was on this call?');
  if(!name || !name.trim()) return;
  await write('POST', '/api/list/calls/'+x.id+'/people', {name});
}
async function editTeam(p){
  const team = prompt('Team for '+p.name+':', p.team||'');
  if(team!==null) await write('PATCH', '/api/list/'+p.id, {team});
}
async function removePerson(p){
  if(confirm('Delete '+p.name+' and everything stored about them (list, memories, name on calls)? This cannot be undone.'))
    await write('DELETE', '/api/list/'+p.id);
}
function el(tag, text, cls){const e=document.createElement(tag); if(text!==undefined) e.textContent=text; if(cls) e.className=cls; return e;}
async function load(){
  const r = await fetch('/api/list?name=' + encodeURIComponent($('name').value),
    {headers:{Authorization:'Bearer ' + $('pass').value}, cache:'no-store'});
  const out = $('out'); out.replaceChildren();
  if(r.status===401){ $('msg').textContent="That's not the elf passphrase."; $('msg').className='err'; return; }
  if(!r.ok){ $('msg').textContent='Error '+r.status; $('msg').className='err'; return; }
  const people = await r.json();
  $('msg').className='muted';
  $('msg').textContent = people.length ? people.length+' on the list' : 'Nobody by that name on the list yet. Call Santa to get on it!';
  for(const p of people){
    const c = el('div',undefined,'card');
    c.append(el('h3',p.name), el('div',p.team||'','team'));
    c.append(el('span','Wishes','label wish'));
    c.append(itemList(p, 'wishes', p.wishes, 'wishes'));
    c.append(el('span','Nice list','label nice'));
    c.append(itemList(p, 'deeds', p.good_deeds, 'deeds'));
    c.append(el('span','Calls','label nice'));
    const k = el('div',undefined,'calls');
    if(!p.calls.length) k.append(el('div','(no calls recorded)'));
    for(const x of p.calls){
      const row = el('div'); row.append(
        el('span', when(x.started_at)+' \u00b7 '+len(x.seconds)+' \u00b7 '),
        el('span', x.caller, 'num'), document.createTextNode(' '),
        el('span', x.outcome, 'tag'));
      for(const f of x.flags) { row.append(document.createTextNode(' '), el('span','\u26a0 flagged: '+f,'tag warn')); }
      k.append(row);
    }
    c.append(k);
    const bar = el('div',undefined,'bar');
    bar.append(btn('+ wish', () => add(p,'wishes')), btn('+ good deed', () => add(p,'deeds')),
      btn('Rename', () => rename(p)), btn('+ name', () => addName(p)),
      btn('Edit team', () => editTeam(p)), btn('Delete person', () => removePerson(p), 'del'));
    c.append(bar);
    out.append(c);
  }
  loadCalls();
}
async function loadCalls(){
  const r = await fetch('/api/list/calls', {headers:{Authorization:'Bearer ' + $('pass').value}, cache:'no-store'});
  const body = $('calls'); body.replaceChildren();
  if(!r.ok) return;
  const calls = await r.json();
  if(!calls.length){ const t=el('tr'); const d=el('td','No calls yet.','muted'); d.colSpan=6; t.append(d); body.append(t); return; }
  for(const x of calls){
    const t = el('tr', undefined, x.flags.length ? 'flag' : '');
    t.append(el('td',when(x.started_at)), el('td',x.caller,'num'),
      el('td',x.people.join(', ')||'(unknown yet)'), el('td',len(x.seconds)),
      el('td',x.outcome + (x.flags.length ? ' \u26a0 '+x.flags.length+' flag(s)' : '')));
    const act = el('td'); act.append(btn('+ name', () => nameCall(x))); t.append(act);
    body.append(t);
  }
}
$('addbtn').onclick = () => { if(!$('pass').value){ $('msg').textContent='Enter the passphrase first.'; $('msg').className='err'; return; } addManual(); };
$('go').onclick = () => { clearInterval(timer); load(); timer = setInterval(load, 5000); };
for (const id of ['pass','name']) $(id).addEventListener('keydown', e => { if(e.key==='Enter') $('go').click(); });
</script></body></html>"""


# ====================================================================================
# LIVE CODE 4 of 4: mask_phone  (RUNBOOK 5.6.4)
#
# WHAT IT DOES: blocks out a phone number before it is sent to the browser. The Santa's List
# page shows who called, but organizers and projectors should never show a full number.
#
# WHAT TO EXPLAIN: privacy is done on the SERVER. A number hidden only in the page's CSS or
# JavaScript is still in the network response. Here only the last two digits leave the
# server, so repeat callers can still be told apart. call_view() just below is an allow-list:
# it builds the response from named fields (masked number, timing, outcome, flags, a short
# call reference) so the full CallSid, the raw number and any transcript can never be
# included by accident, even if the stored record gains new fields.
#
# UNTIL ENABLED: the stub hides the WHOLE number (it fails closed, so nothing leaks while
# you are mid-workshop). TO ENABLE: uncomment the block under the stub; being defined later
# it replaces the stub. Then delete the stub.  Check: make test-build L=4
# ====================================================================================

def mask_phone(phone: str) -> str:
    return "\u2022" * 10  # fails closed: the whole number is hidden until LIVE CODE 4 is enabled

# --- solution: uncomment (Cmd+/ or Ctrl+/) to enable, then delete the stub above ---
# def mask_phone(phone: str) -> str:
#     """Block out a number, keeping only the last two digits so repeat callers are distinguishable."""
#     digits = [c for c in phone if c.isdigit()]
#     if len(digits) < 4:
#         return "\u2022\u2022\u2022\u2022"
#     return "\u2022" * 8 + "".join(digits[-2:])


def call_view(call, cid: str | None = None) -> dict:
    """A call as shown on the page: masked number, timing, outcome, flags. Never the transcript."""
    seconds = None
    if call.ended_at:
        seconds = max(0, int((call.ended_at - call.started_at).total_seconds()))
    return {
        "id": cid,  # opaque handle for "add a name to this call"
        "call_id": call.call_sid[-6:],  # short reference, not the full Twilio CallSid
        "caller": mask_phone(call.caller_phone),
        "started_at": call.started_at.isoformat(),
        "seconds": seconds,
        "outcome": call.outcome or ("in progress" if not call.ended_at else "ended"),
        "people": list(call.people),
        "flags": [f.concern for f in call.review_flags],
    }


def install_list(app: FastAPI, repo, require_admin) -> None:
    # Opaque person ids so the page can address a person without ever seeing their phone number.
    # The salt is per process, so ids can't be precomputed from a guessed number.
    salt = secrets.token_bytes(16)

    def person_id(p) -> str:
        return hmac.new(salt, f"{p.caller_phone}|{p.name_key}".encode(), hashlib.sha256).hexdigest()[:16]

    async def safe_calls(limit: int):
        """Workshop scaffold: until LIVE CODE 1 (list_calls) is enabled the page just shows no calls."""
        try:
            return await repo.list_calls(limit=limit)
        except NotImplementedError:
            log.warning("list_calls isn't enabled yet (RUNBOOK 5.6.1); showing no calls")
            return []

    def call_handle(call) -> str:
        return hmac.new(salt, f"call|{call.call_sid}".encode(), hashlib.sha256).hexdigest()[:16]

    async def find(pid: str):
        for p in await repo.list_people(limit=500):
            if hmac.compare_digest(person_id(p), pid):
                return p
        raise HTTPException(404, "That person is no longer on the list. Refresh the page.")

    @app.get("/list", response_class=HTMLResponse)
    async def list_page():
        # The page itself carries no data; every lookup needs the passphrase.
        return HTMLResponse(PAGE, headers={"Cache-Control": "no-store"})

    @app.get("/api/list", dependencies=[Depends(require_admin)])
    async def list_by_name(response: Response, name: str = ""):
        """Wishes, good deeds and calls: numbers are masked. Blank name lists everyone."""
        response.headers["Cache-Control"] = "no-store"
        key = normalize_key(name)
        people = [p for p in await repo.list_people(limit=500) if not key or p.name_key.startswith(key)]
        calls = await safe_calls(500)
        result = []
        for p in people:
            mine = [
                call_view(c, call_handle(c)) for c in calls
                if c.caller_phone == p.caller_phone
                and any(normalize_key(n) == p.name_key for n in c.people)
            ]
            result.append({
                "id": person_id(p),
                "name": p.name,
                "team": p.team,
                "wishes": [w.item for w in p.wishes],
                "good_deeds": [d.deed for d in p.good_deeds],
                "calls": mine[:10],
            })
        return result

    @app.get("/api/list/calls", dependencies=[Depends(require_admin)])
    async def recent_calls(response: Response, limit: int = 25):
        """Dashboard feed: most recent calls with masked numbers."""
        response.headers["Cache-Control"] = "no-store"
        return [call_view(c, call_handle(c)) for c in await safe_calls(max(1, min(limit, 100)))]

    # --- Organizer edits: same passphrase; every change is logged (ids and counts, never content) ---

    async def guarded(awaitable):
        try:
            return await awaitable
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        except NotImplementedError:
            raise HTTPException(501, "That storage method isn't enabled yet (see RUNBOOK sections 5.3 and 5.6).")

    @app.delete("/api/list/{pid}", dependencies=[Depends(require_admin)])
    async def delete_person(pid: str):
        p = await find(pid)
        removed = await guarded(repo.delete_person(p.caller_phone, p.name))
        log.info("list edit: deleted person %s", pid)
        return {"deleted": bool(removed)}

    @app.patch("/api/list/{pid}", dependencies=[Depends(require_admin)])
    async def set_team(pid: str, body: TeamUpdate):
        p = await find(pid)
        await guarded(repo.upsert_person(p.caller_phone, p.name, body.team.strip()))
        log.info("list edit: team changed for %s", pid)
        return {"ok": True}

    @app.post("/api/list/{pid}/wishes", dependencies=[Depends(require_admin)])
    async def add_wish(pid: str, body: NewText):
        p = await find(pid)
        await guarded(repo.add_wishes(p.caller_phone, p.name, [body.text]))
        log.info("list edit: wish added for %s", pid)
        return {"ok": True}

    @app.put("/api/list/{pid}/wishes", dependencies=[Depends(require_admin)])
    async def change_wish(pid: str, body: EditText):
        p = await find(pid)
        if await guarded(repo.edit_wish(p.caller_phone, p.name, body.old, body.new)) is None:
            raise HTTPException(404, "That wish has already changed. Refresh the page.")
        log.info("list edit: wish edited for %s", pid)
        return {"ok": True}

    @app.delete("/api/list/{pid}/wishes", dependencies=[Depends(require_admin)])
    async def delete_wish(pid: str, text: str):
        p = await find(pid)
        _, removed = await guarded(repo.remove_wish(p.caller_phone, p.name, text))
        if removed is None:
            raise HTTPException(404, "That wish has already changed. Refresh the page.")
        log.info("list edit: wish removed for %s", pid)
        return {"ok": True}

    @app.post("/api/list/{pid}/deeds", dependencies=[Depends(require_admin)])
    async def add_deed(pid: str, body: NewText):
        p = await find(pid)
        await guarded(repo.add_good_deed(p.caller_phone, p.name, body.text))
        log.info("list edit: good deed added for %s", pid)
        return {"ok": True}

    @app.put("/api/list/{pid}/deeds", dependencies=[Depends(require_admin)])
    async def change_deed(pid: str, body: EditText):
        p = await find(pid)
        if not await guarded(repo.edit_good_deed(p.caller_phone, p.name, body.old, body.new)):
            raise HTTPException(404, "That good deed has already changed. Refresh the page.")
        log.info("list edit: good deed edited for %s", pid)
        return {"ok": True}

    @app.delete("/api/list/{pid}/deeds", dependencies=[Depends(require_admin)])
    async def delete_deed(pid: str, text: str):
        p = await find(pid)
        if not await guarded(repo.remove_good_deed(p.caller_phone, p.name, text)):
            raise HTTPException(404, "That good deed has already changed. Refresh the page.")
        log.info("list edit: good deed removed for %s", pid)
        return {"ok": True}

    # --- Names: speech-to-text gets names wrong, so organizers can add, fix and merge them ---

    @app.post("/api/list", dependencies=[Depends(require_admin)])
    async def add_person(body: NewPerson):
        """Add someone by hand (no phone call needed)."""
        name = body.name.strip()
        if await repo.get_person(MANUAL_PHONE, name):
            raise HTTPException(409, f"{name} is already on the list")
        person = await guarded(repo.upsert_person(MANUAL_PHONE, name, (body.team or "").strip() or None))
        log.info("list edit: person added by hand %s", person_id(person))
        return {"id": person_id(person)}

    @app.post("/api/list/{pid}/people", dependencies=[Depends(require_admin)])
    async def add_person_for_same_caller(pid: str, body: NewPerson):
        """Add another name for the same caller (e.g. a name the phone line never caught)."""
        p = await find(pid)
        name = body.name.strip()
        if await repo.get_person(p.caller_phone, name):
            raise HTTPException(409, f"{name} is already on the list for this caller")
        person = await guarded(repo.upsert_person(p.caller_phone, name, (body.team or "").strip() or None))
        log.info("list edit: person added for the same caller as %s", pid)
        return {"id": person_id(person)}

    @app.post("/api/list/calls/{cid}/people", dependencies=[Depends(require_admin)])
    async def add_person_to_call(cid: str, body: NewPerson):
        """The call's name was missed or wrong: record who was on it (and put them on the list)."""
        call = next((c for c in await safe_calls(500) if hmac.compare_digest(call_handle(c), cid)), None)
        if call is None:
            raise HTTPException(404, "That call is no longer in the recent list. Refresh the page.")
        name = body.name.strip()
        person = await guarded(repo.upsert_person(call.caller_phone, name, (body.team or "").strip() or None))
        await repo.add_person_to_call(call.call_sid, person.name)
        log.info("list edit: name recorded on call %s", cid)
        return {"id": person_id(person)}

    @app.post("/api/list/{pid}/rename", dependencies=[Depends(require_admin)])
    async def rename(pid: str, body: Rename):
        """Fix a mis-heard name. If the corrected name already exists for this caller they are merged."""
        p = await find(pid)
        target = await repo.get_person(p.caller_phone, body.name)
        merged = bool(target) and target.name_key != p.name_key
        renamed = await guarded(repo.rename_person(p.caller_phone, p.name, body.name))
        if renamed is None:
            raise HTTPException(404, "That person is no longer on the list. Refresh the page.")
        log.info("list edit: person renamed %s (merged=%s)", pid, merged)
        return {"id": person_id(renamed), "merged": merged}
