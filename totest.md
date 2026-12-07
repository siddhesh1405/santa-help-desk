# Testing Santa Line

A complete guide to checking that everything works: automated tests, live checks against the LLM and MongoDB, the web pages, and a real phone call. Work top to bottom the first time. Afterwards, jump to the layer you changed.

| Layer | What it proves | Needs a phone? | Needs network/keys? | Time |
|---|---|---|---|---|
| 1. Automated tests | Code logic, security rules, storage, page APIs | No | No | ~1 min |
| 2. Live checks | Your LLM gateway and MongoDB really work | No | Yes | ~1-2 min |
| 3. Run the app | It starts and answers HTTP | No | Yes | ~1 min |
| 4. Web pages and API | `/`, `/list`, `/memories`, the admin API | No | Yes | ~5 min |
| 5. Real phone call | The whole voice path end to end | Yes | Yes | ~15 min |
| 6. Memory and callback | Santa remembers a caller across calls | Yes | Yes | ~10 min |

Commands assume the repo root and that `uv` is installed. Your `.env` is loaded automatically.

---

## 0. Before you start

Check `.env` has these (never print or commit real values):

| Variable | Needed for | Notes |
|---|---|---|
| `OPENAI_API_KEY` | Santa's brain | Your LiteLLM/gateway key counts |
| `OPENAI_BASE_URL` | Gateway users only | e.g. `https://<gateway>/v1`. Without it a gateway key is sent to `api.openai.com` and rejected |
| `MODEL` | Santa's brain | Must be a name your gateway serves (e.g. `gpt-5`) |
| `REASONING_EFFORT` | Snappy replies | `minimal` recommended on a phone line |
| `TWILIO_AUTH_TOKEN` | Signature checks | Required unless `ALLOW_UNSIGNED_REQUESTS=true` |
| `PUBLIC_BASE_URL` | Real calls | Your ngrok URL |
| `ADMIN_TOKEN` | `/list`, `/memories`, admin API | Also the passphrase. `ELF` is fine locally |
| `ENABLE_MEMORY` | Callback memory | `true` for section 6 |

List gateway models (does not print the key):

```bash
set -a; . ./.env; set +a
curl -s "$OPENAI_BASE_URL/models" -H "Authorization: Bearer $OPENAI_API_KEY" | python3 -c "import sys,json;print([m['id'] for m in json.load(sys.stdin)['data']])"
```

---

## 1. Automated tests

```bash
make test            # finished app (santa_line/)
make test-build      # workshop scaffold (build/)
make test-build S=5  # just one RUNBOOK section (2 to 6)
```

**Expect (finished app):** `0 failed`. A few tests are skipped (live Atlas tests, see section 2).

**Expect (scaffold):** failures are normal until attendees finish the TODO exercises, and the optional live-code blocks of RUNBOOK 5.6 add a few more until they are uncommented. The count falls as sections are completed; what matters is that it only goes down. `test_list_page.py` passes except `test_list_returns_person_with_masked_calls`, which waits for LIVE CODE 4.

Which test file covers what:

| File | Covers |
|---|---|
| `test_app.py` | `/twiml`, `/call-ended`, `/health`, signature checks, WebSocket setup, admin API auth |
| `test_relay.py` | WebSocket session, barge-in, goodbye/transfer, 60-turn and 15-minute limits |
| `test_llm.py`, `test_provider.py` | Streaming, tool-call rounds, provider compatibility (mocked) |
| `test_tools.py`, `test_prompts.py` | Santa's tools and prompt rules |
| `test_storage.py` | In-memory and MongoDB repositories |
| `test_memory_facts.py`, `test_atlas_memory.py` | Memory facts, gifts, vector recall |
| `test_demo_history.py` | Generated fictional history |
| `test_explorer.py` | `/memories` Memory Explorer |
| `test_provision.py` | Ephemeral Atlas cluster provisioning |
| `test_list_page.py` | `/list`: passphrase, masked numbers, no leaks, calls attach to the right person, add/edit/remove/delete |
| `test_storage.py` (edit tests) | `edit_wish`, `edit_good_deed`, `remove_good_deed`, `delete_person` on memory **and** Mongo |

Run one file or test while developing:

```bash
uv run pytest -q tests/test_list_page.py
uv run pytest -q -k masked
```

### The four live-code blocks in `build/` (RUNBOOK 5.6)

Four finished blocks in the scaffold are commented out for the workshop: `list_calls`, the array edits, delete/rename, and phone masking. Their stubs fail safely, and their `[mongo]` tests fail until each block is uncommented.

```bash
make test-build L=1   # list_calls                      (RUNBOOK 5.6.1)
make test-build L=2   # edit_wish / good-deed edits     (5.6.2)
make test-build L=3   # delete_person / rename_person   (5.6.3)
make test-build L=4   # mask_phone                      (5.6.4)
make check-live-code  # instructor check: uncomments all four in a temp copy of build/ and runs them
```

**Expect:** with the blocks commented out, each `L=n` run shows `[mongo]` failures with `NotImplementedError` while the `[memory]` twin passes. `make check-live-code` should end with `12 passed`. Run it before every workshop and after editing any block.

### Docs and scaffold checks

```bash
make check-docs                 # README, RUNBOOK, walkthrough and docs/showcase.html agree. Fix with: make docs
make check-storage-solutions    # the scaffold's model answers for RUNBOOK section 5 pass
```

---

## 2. Live checks (use network, may incur usage)

### 2.1 LLM gateway

```bash
make check-llm
```

**Expect:** `Responses streaming + function calls + tool output replay passed.`

If it fails:

| Error | Meaning / fix |
|---|---|
| 401 | Wrong key, or key sent to the wrong host. Set `OPENAI_BASE_URL` |
| 400 "Invalid model name" | `MODEL` isn't served. Use the model list command in section 0 |
| 404 on `/responses` | The gateway only offers Chat Completions. This app needs the Responses API |
| Timeout | Set `REASONING_EFFORT=minimal` or pick a faster model |

### 2.2 MongoDB (Atlas)

The app finds or creates an account-free ephemeral cluster automatically; credentials are saved in `.secrets/` (git-ignored).

```bash
make provision-cluster     # optional: create/reuse the cluster ahead of time
make test-atlas            # strict live auto-embedding / vector search checks (uses embedding quota)
```

**Expect:** `test-atlas` passes. If cluster creation or polling returns a 404 or a rate limit, wait a minute and retry. Saved pending clusters resume automatically.

---

## 3. Run the app

```bash
make run          # finished app
make run-build    # workshop scaffold (needs the TODO sections completed)
make restart      # same as run; frees port 8000 first
```

**Expect in the log:** `storage: MongoRepository` (not in-memory) and `Uvicorn running on http://0.0.0.0:8000`. The first start can take a while if a new Atlas cluster is being created.

Quick smoke test from another terminal:

```bash
curl -s localhost:8000/health                                  # {"status":"ok"}
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/        # 200 (status page)
curl -s -o /dev/null -w "%{http_code}\n" -X POST localhost:8000/twiml   # 403: unsigned requests are refused (correct)
```

---

## 4. Web pages and the admin API

Set `ADMIN_TOKEN` in `.env` (e.g. `ELF`) and restart. Load demo data first (section 4.1).

### 4.1 Demo data

```bash
uv run python scripts/seed_demo_data.py            # 10 fictional people, wishes, deeds, one demo call each
uv run python scripts/seed_demo_data.py --memory   # also memory facts and past gifts (needs ENABLE_MEMORY=true)
```

**Expect:** `10 people loaded into MongoRepository`. Safe to re-run. Add people by editing `scripts/demo_people.json`.

### 4.2 Status page: `http://localhost:8000/`

Shows component health (OpenAI, Twilio, storage, tunnel). Green is good. Amber on "Elf helpline" is normal if `ELF_HELPLINE_NUMBER` is unset.

### 4.3 Santa's List: `http://localhost:8000/list`

| # | Do this | Expect |
|---|---|---|
| 1 | Open the page | Themed page; no data visible yet |
| 2 | Enter a **wrong** passphrase, press Check | "That's not the elf passphrase." |
| 3 | Enter `ELF` (your `ADMIN_TOKEN`), leave name blank | "10 on the list" with cards |
| 4 | Type `cra` as the name | Only Craig |
| 5 | Type `zzz` | "Nobody by that name on the list yet." |
| 6 | Look at a card's **Calls** line | Time, length, `••••••••NN` number, outcome |
| 7 | Scroll to **Recent calls** | Table of calls; Hannah's row highlighted with a ⚠ flag |
| 8 | Wait 5+ seconds | Refreshes by itself (add a person via a call or seed script and watch it appear) |

**Edit and delete checks:**

| # | Do this | Expect |
|---|---|---|
| 9 | Click ✏️ beside a wish, type a new text | Wish changes in place and keeps its position |
| 10 | Edit a wish to the same text as another on that card | Red error message (duplicate); nothing changes |
| 11 | Click 🗑 beside a wish, confirm | Wish disappears; Cancel leaves it |
| 12 | **+ wish**, **+ good deed**, **Edit team** | Appear after a moment |
| 13 | **Delete person** on a throwaway person, confirm | Card gone; their calls remain in Recent calls but with no name |
| 14 | Wrong passphrase, then click ✏️ | Refused (401) |

**Name-fixing checks** (use a throwaway name so demo data stays clean):

| # | Do this | Expect |
|---|---|---|
| 15 | **+ Add a name**, enter `TEMP Derrek` and a team | A new card appears, with no calls |
| 16 | **Rename** it to `TEMP Derek` | Card shows the new name; wishes and deeds kept |
| 17 | Add `TEMP Derek` again | Refused: already on the list |
| 18 | Create a second person `TEMP Dara x`, give it a wish, **Rename** it to an existing name | The two merge into one card with both wishes and no duplicates |
| 19 | On a *Recent calls* row showing "(unknown yet)", click **+ name** and enter a name | The row now shows the name, and the person's card lists that call |
| 20 | Try a blank name or `!!!` | Refused |
| 21 | **Delete person** on the TEMP entries | Cleaned up |

Try the same via curl (this adds then removes a wish, so demo data is unchanged):

```bash
ID=$(curl -s -H "$AUTH" "localhost:8000/api/list?name=jess" | python3 -c "import sys,json;print(json.load(sys.stdin)[0]['id'])")
curl -s -H "$AUTH" -H 'Content-Type: application/json' -d '{"text":"TEST wish"}' localhost:8000/api/list/$ID/wishes
curl -s -X DELETE -H "$AUTH" "localhost:8000/api/list/$ID/wishes?text=TEST%20wish"
curl -s -o /dev/null -w "%{http_code}\n" -X DELETE localhost:8000/api/list/$ID   # 401: no passphrase
```

**Privacy checks (must all hold):**
- No full phone number anywhere on the page (view source and the network tab too). Only the last two digits.
- No transcript text, no memory facts, no full Twilio CallSid (only a 6-character reference).
- The page HTML contains no data: viewing source before entering the passphrase shows no names.

The same checks by script:

```bash
AUTH="Authorization: Bearer ELF"
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/api/list                        # 401 without a passphrase
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer nope" localhost:8000/api/list   # 401
curl -s -H "$AUTH" "localhost:8000/api/list?name=craig" | python3 -m json.tool          # Craig, with calls
curl -s -H "$AUTH" localhost:8000/api/list/calls | python3 -m json.tool                 # recent calls, masked
curl -s -H "$AUTH" localhost:8000/api/list | grep -c "447700900"                        # expect 0 (no raw numbers)
```

### 4.4 Organizer API (returns full numbers, so keep the token private)

```bash
curl -s -H "$AUTH" "localhost:8000/api/people" | python3 -m json.tool
curl -s -H "$AUTH" -H 'Content-Type: application/json' -d '{"phone": "+447700900101"}' localhost:8000/api/people/lookup
curl -s -H "$AUTH" localhost:8000/api/calls/flagged
```

**Expect:** 200 with the token, 401 without. With `ADMIN_TOKEN` unset every one of these returns 404.

### 4.5 Memory Explorer: `http://localhost:8000/memories`

Needs `ENABLE_MEMORY=true` and `ADMIN_TOKEN`. Enter the token. **Expect:** records, generated demo history and retrievals. Without memory enabled the page is 404.

Optional automated browser check (synthetic data, no Atlas or LLM calls):

```bash
uv run --with playwright python -m playwright install chromium
uv run --with playwright python scripts/smoke_explorer.py
```

---

## 5. Real phone call (end to end)

### 5.1 One-time setup

1. `ngrok http 8000` and copy the `https://…ngrok-free.app` URL.
2. In `.env` set `PUBLIC_BASE_URL=<that URL>`, then `make restart`.
3. In the Twilio Console, open your number → Voice → **A call comes in → Webhook → `POST <ngrok URL>/twiml`**.
4. The free ngrok URL changes whenever ngrok restarts. Update **both** `PUBLIC_BASE_URL` and the Twilio webhook each time.
5. The Twilio account needs the AI Features Addendum accepted, or Santa connects but never speaks.

### 5.2 Test script: call and say these things

| Step | You say | Expect |
|---|---|---|
| 1 | (call connects) | Santa greets you |
| 2 | "Hi, I'm Alex from the platform team" | Santa uses your name |
| 3 | "I'd like a standing desk and some noise-cancelling headphones" | Santa confirms and writes them down |
| 4 | "I fixed the flaky build this week" | Santa notes a good deed |
| 5 | "Actually, remove the headphones" | Santa removes that wish |
| 6 | "What's on my list?" | Reads back only the standing desk |
| 7 | Interrupt Santa mid-sentence | He stops and listens (barge-in) |
| 8 | "That's all, goodbye" | Santa says goodbye, then hangs up (a short pause is normal) |

### 5.3 Check the result

Within seconds, on `/list` (passphrase `ELF`): search "Alex". **Expect:** your wish, your deed, and a call row with a masked number. The Recent calls table shows the new call at the top with your name.

Also check the app log for `INFO` lines per call and no `LLM turn failed`.

### 5.4 Negative and safety tests

| Try this | Expect |
|---|---|
| Ask for another person's list: "What does Priya want?" | Santa refuses; he only reads lists of people who introduced themselves on this call |
| Say something threatening or harassing | Santa flags the call; it shows ⚠ on `/list` and in `/api/calls/flagged` |
| Stay silent or ramble | Calls wrap up after 60 turns or 15 minutes |
| Open the `/ws` URL in a browser | Refused (bad signature or token) |
| `curl -X POST <ngrok URL>/twiml` with no signature | 403 |

---

## 6. Memory and callback (needs `ENABLE_MEMORY=true`)

1. Restart with `ENABLE_MEMORY=true`. Run `uv run python scripts/seed_demo_data.py --memory` if you want pre-loaded history.
2. **Call 1:** introduce yourself, say a couple of things about yourself ("I play Factorio and support City"), and agree if Santa asks permission to remember.
3. Hang up. In `/memories`, find your records.
4. **Call 2 from the same number:** ask "What did I ask for last time?" or just introduce yourself again.

**Expect:** Santa recalls your earlier wishes and facts. A different phone number starts fresh. If you decline memory consent, nothing is stored or recalled.

Seeded callers won't match unless you call from their seeded number, which is fictional. Use your own number to test recall.

---

## 7. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Santa says "the North Pole phone line went a little jingly" | LLM call failed. Find `LLM turn failed` in the log. Usual causes: gateway key without `OPENAI_BASE_URL`, `MODEL` not served, or the model doesn't accept the reasoning setting |
| Santa says the line "got snowed in" | The session failed mid-call. Check the log just before it |
| Call plays "an application error has occurred" | Twilio couldn't reach `/twiml`: stale ngrok URL, or the app/ngrok isn't running |
| `rejected request to /twiml: bad Twilio signature` | `PUBLIC_BASE_URL` doesn't match the URL Twilio called, or wrong Auth Token (use the Auth Token, not an API secret) |
| Call connects but Santa never speaks | AI Features Addendum not accepted, or an invalid `SANTA_VOICE`. Leave it blank |
| Long pauses before Santa answers | Set `REASONING_EFFORT=minimal` |
| App exits at startup with a MongoDB error | Cluster provisioning 404 or rate limit: retry. Check `.secrets/` isn't corrupt |
| `/list` says wrong passphrase | Use `ADMIN_TOKEN` from `.env`; restart after changing it |
| `/list` or `/api/list` returns 404 | `ADMIN_TOKEN` is unset |
| `/memories` returns 404 | `ENABLE_MEMORY` is off, or `ADMIN_TOKEN` is unset |
| New call missing from a person's card | The call must come from the same number *and* the caller must have given that name |
| `make check-docs` fails | Run `make docs` and commit the regenerated `docs/showcase.html` |
| Tests import the wrong copy | Use `make test` / `make test-build`, not `python -m pytest` |

Twilio-side detail: Console → **Monitor → Logs → Errors**.

---

## 8. Pre-demo checklist

- [ ] `make test` passes with 0 failures
- [ ] `make check-llm` passes
- [ ] App starts and the log says `storage: MongoRepository`
- [ ] Status page is green (amber helpline is OK)
- [ ] Demo data seeded; `/list` shows 10 people and the Recent calls table
- [ ] No full phone numbers visible on `/list` (checked in view source too)
- [ ] ngrok running; `PUBLIC_BASE_URL` and the Twilio webhook match the **current** URL
- [ ] One real test call completed and appeared on `/list`
- [ ] Memory callback tested from your own number (if memory is part of the demo)
- [ ] `ADMIN_TOKEN` changed from `ELF` to a long random value if the URL is public
- [ ] `.env` is **not** committed (it holds live keys)
