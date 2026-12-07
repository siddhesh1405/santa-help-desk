"use strict";
const $ = id => document.getElementById(id);
let token = "", callers = [], selected = null, generation = 0, refreshing = false, refreshAgain = false;
let facts = [], projection = {points: []}, hits = new Set(), batches = [];
let pendingBatch = null, job = null, jobVersion = 0, consent = false, workshop = false, serverRunning = false, clearing = false;

async function request(path, body, signal) {
  const response = await fetch(`/api/memory/${path}`, {
    method: body ? "POST" : "GET", cache: "no-store", signal,
    headers: {Authorization: `Bearer ${token}`, "Content-Type": "application/json"},
    ...(body ? {body: JSON.stringify(body)} : {})
  });
  if (!response.ok) {
    let detail;
    try {detail = (await response.json()).detail;} catch (_) { /* Show a generic HTTP error. */ }
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status}). Check access, configuration and server logs.`);
  }
  return response;
}
async function api(path, body) {return (await request(path, body)).json();}
function text(tag, value, cls) {const el = document.createElement(tag); el.textContent = value; if(cls) el.className = cls; return el;}
function showSource(batch, ids) {
  document.querySelectorAll(".source-selected").forEach(el => el.classList.remove("source-selected"));
  for (const id of ids) {
    const bubble = document.getElementById(`message-${batch}-${id}`);
    if(bubble) {bubble.classList.add("source-selected"); bubble.scrollIntoView({block:"nearest", behavior:"smooth"}); bubble.focus({preventScroll:true});}
  }
}
function documentCard(parent, title, meta, doc) {
  const card = text("article", "", "card"); card.append(text("p", title), text("small", meta));
  if(doc.batch_id && doc.source_message_ids?.length) {
    const link = text("button", "Show source message →", "source-link"); link.type = "button";
    link.addEventListener("click", () => showSource(doc.batch_id, doc.source_message_ids)); card.append(document.createElement("br"), link);
  }
  const details = document.createElement("details"); details.append(text("summary", "MongoDB fields"), text("pre", JSON.stringify(doc, null, 2))); card.append(details); parent.append(card);
}
function progress(stage, message) {
  const stages = ["generating", "extracting", "saving", "embedding", "ready"];
  const current = stages.indexOf(stage);
  document.querySelectorAll("#generation-steps li").forEach((el, i) => {
    el.className = current > i ? "done" : current === i ? "active" : "";
  });
  $("generation-status").textContent = message;
  $("conversation-status").textContent = message;
}
function controls() {
  const busy = Boolean(job || serverRunning || clearing);
  $("generation-controls").hidden = !workshop;
  $("generate-button").disabled = !selected || !consent || busy || Boolean(pendingBatch) || batches.length >= 3;
  $("theme").disabled = busy;
  $("retry-generation").hidden = !pendingBatch;
  $("retry-generation").disabled = busy || !consent;
  $("clear-generated").disabled = busy || !batches.length;
  $("people").disabled = Boolean(job || clearing);
}
function renderConversations() {
  const host = $("conversations"); host.replaceChildren();
  for(const batch of [...batches].reverse()) {
    if(!batch.conversations?.length) continue;
    host.append(text("p", `Generated batch · ${batch.theme || "fictional history"} · ${batch.status}`, "batch-label"));
    for(const conversation of batch.conversations) {
      host.append(text("div", `Christmas ${conversation.year} · Fictional`, "conversation-year"));
      for(const message of conversation.messages) {
        const bubble = text("div", "", `bubble ${message.role}`);
        bubble.id = `message-${batch.batch_id}-${message.id}`; bubble.tabIndex = -1;
        bubble.append(text("small", message.role === "santa" ? "SANTA" : "FICTIONAL CALLER"), text("p", message.text));
        host.append(bubble);
      }
    }
  }
  if(!host.children.length) host.append(text("p", "Generated Santa and caller messages will appear here, grouped by Christmas year.", "muted"));
}
function clearSelection() {
  generation++; jobVersion++; job?.controller.abort(); job = null; pendingBatch = null;
  clearing = false;
  facts = []; batches = []; projection = {points: []}; hits.clear(); consent = false; serverRunning = false;
  for (const id of ["facts", "gifts", "wishes", "results", "activity", "map"]) $(id).replaceChildren();
  $("count").textContent = "0"; $("pipeline").textContent = "Run a query to inspect it.";
  $("search-status").textContent = "Select a caller and retrieve relevant memories.";
  $("map-status").textContent = "Waiting for embeddings…";
  $("map-detail").textContent = "Hover or focus a point to inspect a memory.";
  progress("", "Select a caller who has granted memory permission."); renderConversations(); controls();
}
function drawMap() {
  $("map").replaceChildren();
  const byKey = new Map(facts.map(f => [f.fact_key, f]));
  for (const point of projection.points || []) {
    const fact = byKey.get(point.fact_key); if (!fact) continue;
    const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    dot.setAttribute("cx", String(300 + point.x * 250)); dot.setAttribute("cy", String(190 - point.y * 145));
    dot.setAttribute("r", "8"); dot.setAttribute("tabindex", "0"); dot.setAttribute("role", "button");
    dot.setAttribute("aria-label", fact.text); dot.setAttribute("class", `${fact.period} ${hits.has(fact.fact_key) ? "hit" : ""}`);
    const inspect = () => {$("map-detail").textContent = `${fact.text} · ${fact.subject} · ${fact.year ?? "year unknown"} · ${fact.period}`;};
    dot.addEventListener("mouseenter", inspect); dot.addEventListener("focus", inspect);
    dot.addEventListener("click", () => {inspect(); if(fact.batch_id) showSource(fact.batch_id, fact.source_message_ids);});
    $("map").append(dot);
  }
}
function embeddingProgress() {
  if(job || pendingBatch || serverRunning || !batches.length) return;
  const generated = facts.filter(f => f.batch_id);
  if(!generated.length) {progress("", "No generated facts remain. You can create another batch."); return;}
  if(!Array.isArray(projection.embedding_keys)) {
    progress("embedding", "History saved. Embedding readiness is not visible yet; see the map status."); return;
  }
  const ready = new Set(projection.embedding_keys);
  const count = generated.filter(f => ready.has(f.fact_key)).length;
  progress(count === generated.length ? "ready" : "embedding",
    count === generated.length ? `History saved · ${count} embeddings visible. Try a semantic query or call Santa again.` : `Waiting for Atlas embeddings… ${count}/${generated.length} generated facts ready.`);
}
async function loadPeople() {
  const gen = generation;
  const people = await api("people"); if (gen !== generation || !token) return;
  callers = people;
  const previous = selected ? JSON.stringify(selected) : "";
  $("people").replaceChildren(new Option("Select a caller…", ""));
  callers.forEach((p, i) => $("people").append(new Option(`${p.name} · …${p.phone.slice(-4)}`, String(i))));
  const index = callers.findIndex(p => JSON.stringify({phone:p.phone, name:p.name}) === previous);
  if(index >= 0) $("people").value = String(index);
  else if(selected) {selected = null; clearSelection();}
}
async function refresh() {
  if(!token) return;
  if(refreshing) {refreshAgain = true; return;}
  refreshing = true;
  const gen = generation, version = jobVersion;
  try {
    await loadPeople(); if(!selected || gen !== generation) return;
    const scope = {...selected};
    const snapshot = await api("snapshot", scope); if(gen !== generation || version !== jobVersion) return;
    facts = snapshot.facts; consent = snapshot.memory_consent; workshop = snapshot.workshop_demo; serverRunning = snapshot.demo_running;
    batches = snapshot.demo_batches || [];
    if(!job) {
      const incomplete = batches.find(b => b.status !== "complete");
      if(incomplete) {pendingBatch = {batch_id:incomplete.batch_id, theme:incomplete.theme}; progress("", incomplete.error || "An unfinished batch is saved. Retry it to resume.");}
    }
    renderConversations(); controls();
    $("count").textContent = String(facts.length);
    $("state").textContent = `Index: ${snapshot.index_status} · ${snapshot.model} · Permission: ${consent ? "yes" : "no"}`;
    $("demo").textContent = workshop ? "Workshop mode: generated conversations and history are fictional—not actual previous calls." : "Caller-reported history. Orders and received gifts are not independently verified.";
    if(!job && !pendingBatch && !batches.length) progress("", consent ? "Ready to generate three fictional past conversations." : "Introduce this caller and grant memory permission on a call first.");
    $("facts").replaceChildren();
    facts.forEach(f => documentCard($("facts"), f.text, `${f.subject} · ${f.period} · ${f.year ?? "year unknown"} · ${f.batch_id ? "LLM-generated fiction" : f.source} · recorded ${new Date(f.updated_at).toLocaleString()}`, f));
    if(!facts.length) $("facts").append(text("p", "No memories yet. Call Santa, introduce yourself and grant memory permission.", "muted"));
    $("gifts").replaceChildren();
    snapshot.gifts.forEach(g => documentCard($("gifts"), g.item, `${g.year ?? "year unknown"} · ${g.status} · ${g.batch_id ? "LLM-generated fiction" : g.source}`, g));
    $("wishes").replaceChildren(); snapshot.wishes.forEach(w => $("wishes").append(text("p", `${w.item} · added ${new Date(w.added_at).toLocaleDateString()}`)));
    $("activity").replaceChildren();
    [...snapshot.activity].reverse().forEach(a => {const card = text("article", "", "card");card.append(text("small", `${a.origin} · ${a.mode} · ${new Date(a.timestamp).toLocaleTimeString()}`), text("p", a.query || "Returning caller: recent facts"), text("p", a.facts.map(f => f.text).join("; ")));$("activity").append(card);});
    $("limits").textContent = snapshot.limits + " Refreshes every 8 seconds; map cached for up to 15 seconds.";
    const map = await api("projection", scope); if(gen !== generation || version !== jobVersion) return;
    projection = map;
    $("map-status").textContent = projection.message + (projection.available ? ` ${(projection.explained_variance * 100).toFixed(0)}% variance represented.` : "");
    drawMap(); embeddingProgress();
  } catch(error) {if(gen === generation) $("error").textContent = error.message;}
  finally {refreshing = false; if(refreshAgain) {refreshAgain = false; queueMicrotask(refresh);}}
}
async function generateHistory(retry = false) {
  if(!selected || job || clearing) return;
  const gen = generation;
  const batch = retry ? pendingBatch : {batch_id:crypto.randomUUID(), theme:$("theme").value};
  if(!batch) return;
  pendingBatch = batch; job = {controller:new AbortController()}; jobVersion++;
  controls(); $("error").textContent = ""; progress("generating", retry ? "Resuming the saved batch…" : "Generating fictional past conversations…");
  let finished = false;
  function onEvent(event) {
    if(gen !== generation) return;
    if(event.type === "stage") progress(event.stage, event.message);
    if(event.type === "history") {
      const existing = batches.find(b => b.batch_id === batch.batch_id);
      if(existing) existing.conversations = event.conversations;
      else batches.unshift({...batch, status:"extracting", conversations:event.conversations});
      renderConversations();
    }
    if(event.type === "saved") progress("saving", `${event.saved.facts} memories and ${event.saved.gifts} gifts saved…`);
    if(event.type === "error") throw new Error(event.message);
    if(event.type === "complete") {
      finished = true; pendingBatch = null;
      progress("embedding", `${event.saved.facts} memories and ${event.saved.gifts} gifts saved. Checking Atlas embeddings…`);
    }
  }
  try {
    const response = await request("demo/generate", {...selected, ...batch}, job.controller.signal);
    const reader = response.body.getReader(), decoder = new TextDecoder(); let buffered = "";
    try {
      while(true) {
        const {value, done} = await reader.read();
        buffered += decoder.decode(value, {stream:!done});
        const lines = buffered.split("\n"); buffered = lines.pop();
        for(const line of lines) if(line.trim()) onEvent(JSON.parse(line));
        if(done) {if(buffered.trim()) onEvent(JSON.parse(buffered)); break;}
      }
    } finally {reader.releaseLock();}
    if(!finished) throw new Error("The progress connection ended early. Retry this batch to resume.");
  } catch(error) {
    if(gen === generation) {progress("", error.message); $("error").textContent = error.message;}
  } finally {
    if(gen === generation) {job = null; jobVersion++; serverRunning = false; controls(); await refresh();}
  }
}
$("login").addEventListener("submit", async event => {
  event.preventDefault(); token = $("token").value.trim(); $("token").value = ""; generation++;
  try {await loadPeople(); $("workspace").hidden = false; $("logout").hidden = false; $("login").hidden = true; $("error").textContent = "";}
  catch(error) {token = ""; $("error").textContent = error.message;}
});
$("logout").addEventListener("click", () => {
  token = ""; selected = null; callers = []; clearSelection(); workshop = false; controls();
  $("people").replaceChildren(); $("state").textContent = ""; $("demo").textContent = ""; $("query").value = ""; $("error").textContent = "";
  $("workspace").hidden = true; $("logout").hidden = true; $("login").hidden = false;
});
$("people").addEventListener("change", () => {const person = callers[$("people").value]; clearSelection(); selected = person ? {phone:person.phone, name:person.name} : null; refresh();});
$("refresh").addEventListener("click", refresh);
$("generate").addEventListener("submit", event => {event.preventDefault(); generateHistory();});
$("retry-generation").addEventListener("click", () => generateHistory(true));
$("clear-generated").addEventListener("click", async () => {
  if(!selected || job || clearing) return;
  const gen = generation; clearing = true; controls();
  try {
    const result = await api("demo/clear", {...selected}); if(gen !== generation) return;
    pendingBatch = null; batches = []; jobVersion++; hits.clear(); $("results").replaceChildren(); renderConversations();
    progress("", `Cleared ${result.removed.facts} generated facts and ${result.removed.gifts} generated gifts. Caller-supplied records are preserved.`);
    $("error").textContent = ""; await refresh();
  } catch(error) {if(gen === generation) $("error").textContent = error.message;}
  finally {if(gen === generation) {clearing = false; controls();}}
});
$("search").addEventListener("submit", async event => {
  event.preventDefault(); if(!selected) {$("error").textContent = "Select a caller first.";return;}
  const gen = generation; $("search-button").disabled = true;
  try {
    const result = await api("search", {...selected, query:$("query").value}); if(gen !== generation) return;
    $("results").replaceChildren(); hits = new Set(result.facts.map(f => f.fact_key));
    result.facts.forEach((f, i) => documentCard($("results"), `${i + 1}. ${f.text}`, result.mode === "vector" && f.score !== null ? `Atlas similarity score: ${f.score.toFixed(4)}` : "No vector score: keyword/recent retrieval", f));
    $("search-status").textContent = `${result.mode.toUpperCase()} · ${result.elapsed_ms} ms · ${result.facts.length} results. ${result.reason || ""}`;
    $("pipeline").textContent = result.pipeline ? JSON.stringify(result.pipeline, null, 2) : "No vector pipeline executed. This result uses the local keyword/recent fallback.";
    $("error").textContent = ""; drawMap();
  } catch(error) {if(gen === generation) $("error").textContent = error.message;}
  finally {$("search-button").disabled = false;}
});
setInterval(() => {if(!document.hidden) refresh();}, 8000);
