# Santa Line

Call Santa from any phone. Santa (an LLM speaking through Twilio ConversationRelay) learns who's calling, writes their Christmas wishes on Santa's list, notes their good deeds for the nice list, and hangs up with a jolly goodbye. Built for an office holiday line: callers are adult coworkers.

Python port of the architecture in [Forge Virtual Vanguard](https://github.com/kaustavdm/forge-virtual-vanguard) (Twilio's ConversationRelay workshop), with a pluggable storage layer and an automatically provisioned MongoDB backend.

## About this workshop project

This repository is Siddhesh Kamble's workshop project from **MUG Dublin × Twilio — Build an AI-Powered Santa Help Desk**, held on **4 December 2026** at Twilio's Dublin office in partnership with MongoDB.

The Santa hotline, storage implementation, dashboard, and workshop exercises come from the provided workshop code. This repository preserves that reference application; it is not an application written from scratch by the attendee. My changes include replacing the list editor's native browser prompts with in-page dialogs for embedded-browser compatibility. Local credentials and live database records are excluded.

### Credits

- **Darragh O'Connor** — original workshop repository; the original MIT copyright notice is preserved in [LICENSE](LICENSE).
- **Twilio and MongoDB** — workshop and technology sessions.
- Event hosts: **Iris Ouyang, Harshit Mehta, Suhani Chawla, and Darragh O'Connor**.
- [Forge Virtual Vanguard](https://github.com/kaustavdm/forge-virtual-vanguard) — upstream architecture referenced by the workshop.

I also completed MongoDB Quests at the event. Those exercises were not saved and are not included here.

For a concise setup using your own accounts and credentials, see **[SETUP.md](SETUP.md)**.

## Choose your path

- **Just want to run Santa?** Follow the [walkthrough](walkthrough.md) from setup through your first call.
- **Taking the workshop?** Start with [pre-work](pre_work_items.md), then follow the [RUNBOOK](RUNBOOK.md) in order. `build/README.md` is the quick reference for the attendee scaffold.
- **Looking up a setting, endpoint, or data shape?** Use this README as the reference.

## Workshop or finished app?

| Path / command | Purpose |
|---|---|
| `santa_line/` · `make run` | Finished reference application and presenter demo |
| `build/santa_line/` · `make run-build` | Attendee scaffold: implement the `TODO(<section>)` exercises |
| `santa_line_ui/` | Shared, pre-built status and Memory Explorer UI assets |
| `RUNBOOK.md` | Workshop tasks, solutions, and section checkpoints |
| `make test` / `make test-build S=5` | Test the reference app / check the attendee's storage exercises |

`build/` is teaching source code, not generated output. An untouched scaffold deliberately
fails tests for its unfinished exercises. The quick start below runs the reference app.

**Optional workshop story: Santa across Christmases.** With memory enabled, tell Santa a
fictional previous-year gift history and current interests, hang up, restart the app, and
call again. MongoDB retains the records; vector search retrieves relevant interests for
personalized suggestions. Open `/memories` to inspect saved records and retrievals.

```
 Phone ──► Twilio Voice ──POST /twiml──► this app ──TwiML <Connect><ConversationRelay url=wss://…/ws>
                │
                └── ConversationRelay (STT + TTS) ◄──WebSocket /ws──► RelaySession ──► OpenAI (Responses API, streaming + tools)
                                                                           │
                                                                           └──► SantaRepository ──► MemoryRepository | MongoRepository
 When Santa ends the session ──POST /call-ended──► <Hangup/> or <Dial> a human elf
```

## Quick start

New to the project? The [walkthrough](walkthrough.md) has the complete first-call path. The [RUNBOOK](RUNBOOK.md) is for the workshop: tasks, solutions and checkpoints for building the attendee scaffold.

Prerequisites: Python 3.11+, [uv](https://docs.astral.sh/uv/), [ngrok](https://ngrok.com/), a key for a model endpoint supporting the streaming **Responses API and function tools**, and a Twilio account with a voice-enabled number. ConversationRelay needs the **AI Features Addendum** accepted in the Twilio Console (Voice → Settings → General).

Run these commands from the repository root. Set `OPENAI_API_KEY` and `TWILIO_AUTH_TOKEN` in `.env`; start ngrok before the app so you can also set `PUBLIC_BASE_URL` to its forwarding URL. This makes Twilio signature validation reliable behind the tunnel.

```bash
uv sync
cp .env.example .env
```

In **Terminal 1**, start the tunnel and copy its HTTPS forwarding URL:

```bash
ngrok http 8000
```

Set `PUBLIC_BASE_URL=https://<your-ngrok-host>` in `.env`, then start the app in **Terminal 2**:

```bash
make run
```

The first startup creates or resumes an Atlas ephemeral cluster; this can take a few minutes. To do that wait before starting the app, run `make provision-cluster` after setting up `.env`. Once the app is up, `http://localhost:8000/` is a status page showing the hotline number (`HOTLINE_NUMBER`, default `+35312238851`) and the health of each component. `make restart` starts the app again and frees its port if another copy is still running.

### Connect your Twilio number

1. Start the tunnel: `ngrok http 8000`. Copy the `https://….ngrok-free.app` (or `.ngrok.app`) Forwarding URL.
2. Set `PUBLIC_BASE_URL` in `.env` to that URL and run `make restart`.
3. In the [Twilio Console](https://console.twilio.com/), go to **Phone Numbers → Manage → Active numbers**, pick the number, then **Configure → Voice Configuration**:
   - **Configure with:** Webhook, TwiML Bin, Function, Studio Flow, Proxy Service
   - **A call comes in:** **Webhook** (not Studio Flow)
   - **URL:** `https://<your-ngrok-host>/twiml`. The `/twiml` path is required.
   - **HTTP:** POST
4. Save, then call the number.

Use the Auth Token and Account SID of the **same Twilio account that owns the number**. A token from another account makes every request fail signature validation (403). Account SIDs start with `AC`.

On the free ngrok plan the URL changes whenever ngrok restarts. Update `PUBLIC_BASE_URL` and the Twilio webhook each time. Any tool that gives Twilio a public HTTPS URL to port 8000 works instead (Cloudflare Tunnel, Tailscale Funnel, or deploying the app to a host such as Render or Fly.io).

### Status page

<!-- status-page:start -->
Open `http://localhost:8000/` to see the hotline number and the health of each component. The screenshot shows a typical local setup: the server, webhook security and OpenAI are green, and the rest are amber warnings.

![Santa Line status page](https://github.com/user-attachments/assets/d7058a76-1d0e-4e18-87e4-7b27bd565084)

| Row | What it checks | Amber/red means | Fix |
|---|---|---|---|
| Santa Line server | The app is up and accepting requests | Red: the page can't load | `make restart` |
| Storage | Whether people and wish lists are kept in memory or MongoDB | Amber "In-memory (lost on restart)": all data vanishes when the app restarts | Switch to MongoDB (see "Plugging in MongoDB" / section 5.3) |
| Public URL / tunnel | `PUBLIC_BASE_URL` is set and reachable from outside | Amber "not set; not checked": the check was skipped. Red: the tunnel is unreachable | Start ngrok, set `PUBLIC_BASE_URL`, `make restart` |
| Twilio webhook security | `TWILIO_AUTH_TOKEN` is set, so request signatures are enforced | Amber: unsigned requests would be accepted | Set `TWILIO_AUTH_TOKEN` |
| OpenAI (Santa's brain) | An OpenAI key is configured, and which model is used | Amber/red: Santa can't think | Set `OPENAI_API_KEY` |
| Elf helpline transfer | `ELF_HELPLINE_NUMBER` is set | Amber "Not configured": no live transfer, Santa says the elves are busy | Optional: set `ELF_HELPLINE_NUMBER=+1…` |
| Elves' admin API | `ADMIN_TOKEN` is set | Amber "Disabled": the read-only organizer API returns 404 | Optional: set a long random `ADMIN_TOKEN` |

The banner summarizes the worst row: green "All systems operational", amber "Running with warnings", red "Something is down". The page never shows secrets, only ok/warn/down and a short note. Amber rows for optional features (helpline, admin API) are fine for local testing, but fix them before sharing the number.
<!-- status-page:end -->

### Troubleshooting calls

| Symptom | Cause | Fix |
|---|---|---|
| Only hold music | The number's **A call comes in** is a Studio Flow (e.g. "Voice IVR") or other handler | Switch it to Webhook → `…/twiml` |
| "We are sorry, an application error occurred" | Twilio's webhook failed. Open `http://localhost:4040` (ngrok inspector) and read the status code | See below |
| ngrok shows `POST / 405` | Webhook URL is missing `/twiml` | Add `/twiml` |
| ngrok shows `POST /twiml 403` | Bad signature: wrong-account `TWILIO_AUTH_TOKEN`, or `PUBLIC_BASE_URL` doesn't match the URL Twilio calls | Fix the token / URL, then `make restart` |
| ngrok shows nothing, or 502/504 | Tunnel not running, stale URL, or app not running | Restart ngrok, update webhook and `PUBLIC_BASE_URL` |
| Call connects, then drops with an error line | WebSocket rejected or ConversationRelay not enabled | Accept the AI Features Addendum (Voice → Settings → General); check app logs for "rejected WebSocket" |

`TWILIO_AUTH_TOKEN` (Twilio Console → Account → API keys & tokens → Auth Token) is required. With it, every request to `/twiml`, `/call-ended` and the WebSocket must carry a valid `X-Twilio-Signature`. Each call also gets its own expiring, single-use WebSocket URL, so a captured handshake can't be replayed. The app refuses to start without it; for local poking around only, `ALLOW_UNSIGNED_REQUESTS=true` disables the checks. Setting `PUBLIC_BASE_URL` to your public https URL makes the signed-URL reconstruction exact behind ngrok or a load balancer.

## Plugging in MongoDB

Run the app: startup creates an Atlas ephemeral cluster automatically, waits for it to
be active, saves its credentials privately, and connects. Restarts reuse the same cluster.
**No MongoDB signup, URI entry, or credential copying is required.** You can run
`make provision-cluster` beforehand to move setup time out of the first startup.
The database defaults to `santa_line` (optionally set `MONGODB_DB`).

**Where MongoDB plugs in.** The finished app already has all of this. In the workshop scaffold `build/santa_line/`, each place is marked with a `MONGODB BACKEND` or `TODO(5.3)` comment:

| Where | What | Action |
|---|---|---|
| `build/santa_line/storage/mongo.py` | `_ensure_person`, `add_wishes`, `remove_wish` (marked `TODO(5.3)`) | Implement the list storage |
| `build/santa_line/storage/mongo_facts.py` | `remember_fact`, `_vector_recall` (marked `TODO(5.4)`) | Implement memory upsert and semantic recall |
| `build/santa_line/storage/__init__.py` | `create_repository()` uses the automatically resolved cluster connection | Pre-built |
| `.secrets/ephemeral-cluster.json` | Private credentials returned by Atlas | Created automatically; never edit or share it |
| `build/santa_line/main.py` | Calls `repo.init()` at startup and `repo.close()` at shutdown | Nothing; a bad URI fails at boot |

The app creates these collections and indexes on startup:

| Collection | Key / indexes | Document |
|---|---|---|
| `people` | unique `(caller_phone, name_key)`; `created_at` | `{caller_phone, name, name_key, team, wishes: [{item, key, added_at}], good_deeds: [{deed, added_at}], created_at, updated_at}` |
| `calls` | unique `call_sid`; `started_at` desc | `{call_sid, caller_phone, started_at, ended_at, outcome, people: [name], review_flags: [{concern, added_at}], transcript?: [{role, text}]}` |
| `memories` (opt-in) | unique `(caller_phone, name_key, fact_key)`; recent facts; `memories_vector` | Text, subject, declared current/past period, optional year, source, creation/update timestamps |
| `gifts` (opt-in) | unique `(caller_phone, name_key, gift_key)` | Gift item, optional year, wished_for/ordered/received status, source, recorded timestamp |
| `demo_history` (workshop button only) | deterministic scoped batch `_id` | Generated fictional conversations, extraction checkpoint, progress and retry ID; separate from real call transcripts |

- People are keyed by the **calling phone number + normalized name**, so several coworkers can share a desk phone and a returning caller is recognized. Withheld numbers, and any listed in `SHARED_CALLER_IDS` (e.g. an office main line that every desk phone presents), get a per-call key (`anonymous:<CallSid>`).
- `name_key` / wish `key` are lowercase with punctuation stripped, so "Priya" and "priya." are the same person and duplicate wishes are skipped.
- All writes are single atomic updates (`$setOnInsert`, `$push` guarded by `$ne`, `$pull`), so concurrent calls are safe.
- `outcome` is `goodbye`, `transfer` or `caller_hung_up`.

For an alternative storage implementation, implement `SantaRepository` in
[`santa_line/storage/base.py`](santa_line/storage/base.py). Storage tests automatically
reuse ready ephemeral credentials and create unique throwaway databases.

## What Santa can do (LLM tools)

| Tool | Effect |
|---|---|
| `save_person` | Add the person speaking (name, optional team) to the list. Says whether they're a returning caller and what's already on their list |
| `add_wishes` / `remove_wish` / `read_wish_list` | Manage the wish list (max 30 per person) |
| `record_good_deed` | Nice-list credit |
| `flag_for_review` | Privately flag the call (harassment, threats, distress) for organizers |
| `end_call` | Speak a farewell, then hang up |
| `transfer_to_helper` | Only offered when `ELF_HELPLINE_NUMBER` is set: hand the call to a human |
| `set_memory_consent` | With memory enabled: record explicit permission or refusal for interests and gift history |
| `remember_fact` / `recall_facts` / `forget_fact` | With permission: save and retrieve interests; forget exact fact text or all versions of an exact subject on request |
| `record_gift` / `read_gift_history` | Record and inspect caller-reported gifts by year and status; no shopping integration |

The list tools only work for names introduced (`save_person`) on the current call. Santa never reads out the list of someone who isn't the one speaking, even on a shared phone. Someone who claims a coworker's name on the same phone number can still see that coworker's list; that residual risk is why `SHARED_CALLER_IDS` exists.

Persona rules live in [`santa_line/prompts.py`](santa_line/prompts.py): short spoken replies, office-appropriate humor, playful naughty-list jokes about the caller only (never about named colleagues), and no promises about specific gifts.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | (required) | Key for the selected Responses-compatible provider |
| `OPENAI_BASE_URL` | OpenAI default | Provider API base URL, including its API prefix (e.g. `/v1`); run `make check-llm` |
| `MODEL` | `gpt-5-mini` | Any Responses API model with function calling |
| `REASONING_EFFORT` | unset | `minimal` recommended with gpt-5-mini: first audio in about 0.6–2 s versus 2–8 s at `low` in testing |
| `AUTO_PROVISION_MONGODB` | `true` | Create/reuse an account-free cluster at startup; disable only for offline development |
| `MONGODB_DB` | `santa_line` | Optional database name |
| `MONGODB_EPHEMERAL_FILE` | `.secrets/ephemeral-cluster.json` | Private credentials shared by startup, provisioning and live tests |
| `ENABLE_MEMORY` | `false` | Enable memory/gift tools and Atlas auto-embedding index setup |
| `WORKSHOP_DEMO` | `false` | With memory enabled: guide the invented-history interview and label new facts/gifts `workshop_fiction` |
| `MEMORY_EMBED_MODEL` | `voyage-4` | Atlas auto-embedding model; existing indexes are never automatically rebuilt |
| `TWILIO_AUTH_TOKEN` | (required) | `X-Twilio-Signature` validation and per-call WebSocket tokens |
| `ALLOW_UNSIGNED_REQUESTS` | `false` | Local testing only: run without `TWILIO_AUTH_TOKEN` |
| `SHARED_CALLER_IDS` | unset | Comma-separated caller IDs shared by many people; not recognized across calls |
| `PUBLIC_BASE_URL` | unset | Public https base URL. Otherwise derived from `Host` / `X-Forwarded-*` |
| `TTS_PROVIDER`, `SANTA_VOICE`, `LANGUAGE` | `ElevenLabs`, provider default, `en-US` | ConversationRelay voice. Pick a warm, older ElevenLabs voice ID for Santa |
| `TRANSCRIPTION_PROVIDER`, `SPEECH_MODEL` | unset | Optional STT tuning |
| `ELF_HELPLINE_NUMBER` | unset | E.164 number for live transfer to a human |
| `ADMIN_TOKEN` | unset | Enables the read-only API below, the `/list` page and `/memories`. It is also their passphrase |
| `STORE_TRANSCRIPTS` | `false` | Save call transcripts on the `calls` document |
| `HOTLINE_NUMBER` | `+35312238851` | Number shown on the status page |
| `TWILIO_ACCOUNT_SID` | unset | Not read by the app; handy for REST/CLI calls. Starts with `AC` |
| `PORT`, `HOST`, `LOG_LEVEL` | `8000`, `0.0.0.0`, `INFO` | Server |

## Read-only API for the elves

With `ADMIN_TOKEN` set, send `Authorization: Bearer <token>`:

- `GET /api/people?limit=100&skip=0`: everyone on the list
- `POST /api/people/lookup` with `{"phone": "+1…"}`: a POST body, so numbers stay out of URLs and access logs
- `GET /api/calls/flagged`: calls Santa flagged for review
- `GET /api/list?name=Craig`: wishes, good deeds and recent calls for people whose name starts with that text (blank = everyone). Phone numbers are masked. Feeds the Santa's List page below
- `GET /api/list/calls?limit=25`: the most recent calls, newest first, with masked numbers
- Edits from the Santa's List page (same token). `{id}` is the opaque `id` from `GET /api/list`, never a phone number:
  - `DELETE /api/list/{id}`: delete the person and everything stored about them
  - `PATCH /api/list/{id}` with `{"team": "…"}`: change their team
  - `POST /api/list/{id}/wishes` or `/deeds` with `{"text": "…"}`: add one
  - `PUT /api/list/{id}/wishes` or `/deeds` with `{"old": "…", "new": "…"}`: edit one in place
  - `DELETE /api/list/{id}/wishes?text=…` or `/deeds?text=…`: remove one
- Names (for when speech-to-text mishears one):
  - `POST /api/list` with `{"name": "…", "team": "…"}`: add someone by hand
  - `POST /api/list/{id}/rename` with `{"name": "…"}`: fix a name; returns `{"id": …, "merged": true|false}`
  - `POST /api/list/{id}/people` with `{"name": "…"}`: add another name for the same caller
  - `POST /api/list/calls/{callId}/people` with `{"name": "…"}`: record who was on a call (and add them to the list). `callId` is the opaque `id` from `GET /api/list/calls`

## Santa's List page

`http://localhost:8000/list` is an elf-and-Santa themed page for looking people up by name while a demo is running.

1. Set `ADMIN_TOKEN` in `.env` (the page's passphrase, e.g. `ELF` for a local demo) and restart.
2. Open `/list`, enter the passphrase, type a name (or leave it blank for everyone) and press **Check the list**.
3. The page asks `/api/list` every 5 seconds, so a wish a caller gives Santa shows up without a reload.

Each person's card shows team, wishes, nice-list deeds and **their calls**: when, how long, the masked number, the outcome, and any ⚠ review flag. Under the people there is a **Recent calls** table of the latest calls across everyone (when, caller, who was on the call, length, outcome; flagged calls are highlighted).

**What is blocked out:**
- Phone numbers show only the last two digits (`••••••••01`), so repeat callers stay distinguishable but nobody can read a number. The full number never leaves the server.
- Only a 6-character call reference is shown, not the full Twilio CallSid.
- Transcripts are never shown, even with `STORE_TRANSCRIPTS=true`. Memory facts are not shown either.

**Editing the list.** Each card has controls to fix entries as they come in, for example a mis-heard name or wish:
- ✏️ next to a wish or good deed edits it in place (order is kept); 🗑 removes it.
- **+ wish** and **+ good deed** add one; **Edit team** changes the team.
- **Delete person** removes them and everything stored about them: their list, memory facts, gift history, generated history, and their name on call records. The call records themselves stay (so call counts and flags remain), but the name is taken off. Deleting asks for confirmation and cannot be undone.
- Editing is exact-text, and a wish that duplicates another on the same list is refused (HTTP 409). If someone else changed the entry first you'll see "already changed, refresh".
- **Names the phone line got wrong.** Speech-to-text will sometimes mishear a name ("Dara" becomes "Dara d a r r a d h", or no name is captured at all). Four ways to fix it:
  - **Rename** on a card corrects the name and keeps everything: wishes, good deeds, memory facts, gift history, and the name on the person's calls. If the corrected name *already exists for that caller*, the two are **merged**: wishes and deeds are combined without duplicates, the team is kept if either had one, and memory moves over (where both have the same record, the existing one is kept). The merge can't be undone. Generated demo history for the old spelling is discarded because it is keyed by name.
  - **+ name** on a call row in Recent calls records who was on a call where no name was captured (the row says "(unknown yet)") and adds them to the list under that caller's number.
  - **+ name** on a card adds another person for the same caller (a name Santa never caught on a call that did capture someone else).
  - **+ Add a name** next to the search box adds someone by hand with no call at all. They have no phone number, so no calls will attach to them unless you also use **+ name** on a call.
  - Names can't be blank or symbols only, and are limited to 80 characters; adding a name that already exists for that caller is refused (HTTP 409).
- Every edit needs the passphrase and is logged by opaque ID and action only (`list edit: wish edited for 4fb4…`), never the text.

**How calls attach to a person:** a call appears on a person's card when it came from their phone number *and* they gave that name during the call. Someone who later calls from a different number starts a fresh call history. The page itself holds no data; every lookup needs the passphrase. If `ADMIN_TOKEN` is unset the endpoints return 404.

> A short passphrase like `ELF` is fine on localhost. Before you put the app on a public ngrok URL, switch `ADMIN_TOKEN` to a long random string. It also protects `/api/people` (which includes phone numbers) and `/memories`.

The page lives in [santa_line/list_page.py](santa_line/list_page.py). The workshop scaffold in `build/` has the same page, but four of its key pieces are finished code that is **commented out** with explanations (the `LIVE CODE` blocks, RUNBOOK section 5.6): `list_calls`, the array edits, delete/rename, and phone masking. Enable them one at a time during the workshop; `make check-live-code` confirms they work.

### Demo data

Ten fictional IT colleagues (Manchester and gaming themed) are in [scripts/demo_people.json](scripts/demo_people.json): name, team, wishes, good deeds, plus memory `facts` and `past_gifts`. Phone numbers use Ofcom's reserved drama range (07700 900xxx), so they are never real.

```bash
uv run python scripts/seed_demo_data.py            # people, wishes, good deeds
uv run python scripts/seed_demo_data.py --memory   # also facts and past gifts (needs ENABLE_MEMORY=true)
```

The seed writes through the app's storage layer, so it uses whichever backend you have (the saved Atlas cluster, or in-memory if none). It is safe to re-run: existing wishes and deeds are skipped. Each person also gets one fictional finished call (Hannah's carries a demo review flag) so the calls dashboard has something to show; demo calls have `CAdemo…` call IDs. To add people, append entries to the JSON and run it again. Memory facts are labelled `workshop_fiction`.

## How the call flow works

- **Streaming:** OpenAI text deltas are forwarded as ConversationRelay `{"type":"text","token":…,"last":false}` messages as they arrive, then `last:true` closes the turn.
- **Barge-in:** every LLM turn runs in its own asyncio task, so the WebSocket keeps reading while Santa talks. An `interrupt` (or a new `prompt`) cancels the turn in flight, and the turn's assistant text (which can span several tool rounds) is trimmed to `utteranceUntilInterrupt`, so the model knows what the caller actually heard. Tool executions are shielded from cancellation, which means a database write is never abandoned halfway and every `function_call` keeps its output.
- **Ending:** `end_call` makes Santa speak the farewell (sent with `interruptible: false`). Santa then waits roughly as long as it takes to say everything still queued for TTS, because `end` does not wait for speech to finish, and then sends `{"type":"end","handoffData":"{\"reason\":\"goodbye\"}"}`. Twilio then POSTs `/call-ended`, which hangs up, or dials `ELF_HELPLINE_NUMBER` for `transfer`. If the model asks a question and calls `end_call` in the same breath, the hang-up (or transfer) is refused in code and Santa waits for the answer. Calls are wrapped up after 60 turns or 15 minutes.

## Privacy notes

- Caller speech goes to Twilio (speech-to-text and text-to-speech); text goes to the configured LLM provider. Requests use `store: false`; provider retention policies still apply. With Atlas automated embedding enabled, indexed facts and query text are also processed by the embedding service.
- The greeting says Santa is an AI and that the elves note wishes. If sincerely asked, Santa explains what is saved.
- Conversation content is logged only at `DEBUG`. Tool failures log the exception type only, because driver errors can embed names and numbers.

## Account-free Atlas and the memory demo

```bash
make provision-cluster
```

This optional warm-up command calls the same [Atlas Ephemeral Cluster API](https://www.mongodb.com/docs/atlas/tutorial/create-ephemeral-cluster/)
without an Atlas account or API key. It saves the create response (including secrets) to
`.secrets/ephemeral-cluster.json`, with owner-only permissions, and waits for the cluster
to become active. Startup does this automatically if needed, and repeated invocations
reuse a ready cluster or resume a saved provisioning attempt. Do not commit, screen-share, or paste the file
into a chat. It contains the connection string, claim URL, and cluster ID.

If readiness times out, resume without creating another cluster:

```bash
make provision-cluster ARGS="--resume"
```

Custom files: `ARGS="--name attendee-01 --output .secrets/attendee-01.json"`, then set
`MONGODB_EPHEMERAL_FILE=.secrets/attendee-01.json`. Existing credentials are preserved;
readiness metadata is refreshed atomically without replacing the original password.
An ambiguous network failure during creation is not automatically retried; inspect the
private file before trying again. Explicit 429 refusals honor `Retry-After` with jitter
and a bounded deadline. The script never claims a cluster for you.

Unclaimed clusters pause after **2 days** and are deleted after **7 days**. A human can
open the saved claim URL to retain the cluster. Creating it requires no MongoDB signup;
Twilio and LLM access remain separate requirements. Claim/secure a persistent cluster
before using real personal information for a long-running service.

Set locally:

```dotenv
ENABLE_MEMORY=true
WORKSHOP_DEMO=true
MEMORY_EMBED_MODEL=voyage-4
ADMIN_TOKEN=<your-own-random-token>
```

1. Run `make run` (or `make run-build` after completing the earlier exercises).
2. Open `http://localhost:8000/memories`, enter `ADMIN_TOKEN`, then call Santa.
3. Invent a name, **two past gifts with years**, an old interest and a current one.
   Santa asks permission, then asks one question at a time. An unknown year stays unknown.
4. Hang up and restart the app. Call from the same phone and use the same name.
5. Ask for a recommendation using different wording from the saved facts. Then ask about
   a gift previously received. Santa retrieves interests semantically and reads gift
   records normally; a past wish is never evidence of an order.
6. Ask Santa to forget an interest. Forgetting a subject removes its memory versions;
   it does not erase gift records or transcripts. Revoking permission stops memory use
   without deleting existing records.

Existing wish lists remain intact with their `added_at` dates. Historical gift records
are separate; the app does not infer past receipt or purchase from those wishes. Interest
records preserve dated statements; retrieval includes the newest caller-supplied statement
for each matched subject (within the latest 200 facts), falling back to generated history
when no caller-supplied statement exists. This is
a bounded workshop history viewer, not a complete lifelong identity/account system.

### Memory Explorer

The UI is pre-built in both versions and served by FastAPI—no separate Node server.
All memory data endpoints require the admin token. The public page is only an empty shell;
the token stays in tab memory, and phone filters use POST bodies rather than URLs.

- Caller-scoped facts, reported gift history, and current wishes; expandable document fields.
- Manual semantic queries and temporary phone/dashboard retrieval activity (50 entries,
  at most 10 minutes, no permanent transcript). Successful forgetting clears that caller's activity.
- Actual Atlas similarity scores, elapsed time and the vector aggregation pipeline.
- A **2D PCA projection of actual Atlas-generated embeddings**, with matching facts highlighted.
  Up to 200 vectors are read server-side; raw vectors are not sent to the browser. There
  is no artificial query dot. Screen distances are approximate, not Atlas's ranking metric.
- Index readiness, missing vectors, unavailable permissions, and keyword fallback are
  reported explicitly. Three readable embeddings are needed for the map. A few facts
  yield a sparse plot: attendees can share more fictional interests if they want.

#### Generate fictional past conversations

After a short introductory call and memory permission, select the caller in the UI and
click **Generate fictional history**. Choose *Surprise me*, *Outdoor adventures*,
*Creative hobbies* or *Technology & making*.

The right-hand panel displays Santa/caller chat bubbles grouped by the previous three
Christmas years. The left shows the map, saved memories and semantic search. On small
screens the panels stack. These are **LLM-generated fictional conversations**, not real
recordings; conversations appear after the first generation request finishes, not as
simulated token streaming.

The button makes two requests to the existing configured Responses-compatible provider:

1. Generate a coherent, randomized set of three fictional conversations.
2. Extract 3–12 durable interest facts and 1–6 explicitly stated gift reports from them.

Progress is streamed from the server: **Generating → Extracting → Saving → Waiting for
embeddings**. Embedding readiness comes from readable Atlas embeddings, not a timer.
Click **Show source message** on a saved fact or gift to highlight its caller bubble.
Then query semantically or call Santa again to use the generated history.

Extracted facts must quote exact caller-message text. Gifts must match an explicit item,
year and wished-for/ordered/received statement; a wish cannot be promoted to receipt.
All generated facts are historical (`period: past`), carry `source: workshop_fiction`,
`batch_id` and source-message IDs, and are recorded with today's timestamps. The LLM is
not sent the caller's phone number, name or real call history. Santa identifies these
records as fictional history rather than claiming the caller said them on a previous call.

**Retry this batch** resumes saved checkpoints after errors or disconnects. Completed
conversations/extractions are reused; stable batch-scoped record keys prevent duplicate
writes and collisions with existing caller records. Failed or ambiguous LLM requests
before a checkpoint may need another model call. Up to three active batches per caller
are allowed; **Clear generated history** removes only generated facts, gifts and dialogue,
preserving caller-supplied records (including stories dictated during the workshop).
Cleared request IDs remain as small tombstones so old retries cannot recreate them.

The routes require the admin token, memory permission and workshop mode. Clearing is
also allowed after permission is revoked. Jobs are serialized per caller in the default
single-worker app. This extraction is only for button-generated conversations—it does
not turn on real transcripts or add a post-call extraction job. Generation uses your
existing LLM key and incurs model usage; it needs no separate embedding API key.

Atlas documents [read access to generated embeddings](https://www.mongodb.com/docs/vector-search/crud-embeddings/automated-embedding/overview/)
in `__mdb_internal_search`. The viewer discovers the collection from the index ID and
reads only selected source-document IDs; it never modifies that internal namespace.
Float and scalar-quantized vectors are supported; packed binary vectors show an unavailable
message. Permissions and availability must be checked on the actual ephemeral cluster.

### Embedding and provider verification

The index is `vectorSearch` with an `autoEmbed` field on `text`, `modality: text`, model
`voyage-4`, and filter fields `caller_phone` and `name_key`. Retrieval starts with
`$vectorSearch` and uses `query: {text: ...}`. No application embedding field or Voyage
API key is needed. See the current [index definition](https://www.mongodb.com/docs/vector-search/indexes/vector-search-type/)
and [query syntax](https://www.mongodb.com/docs/atlas/atlas-vector-search/vector-search-stage/).

Auto-embedding is asynchronous. The plain-MongoDB/index-building fallback ranks token
overlap among the caller's latest 100 facts; it is **not semantic search**. The live test
bypasses this fallback and must observe a real vector result with a score.

```bash
make check-llm     # configured provider: live streaming, tool call and tool-output replay
make test-atlas    # provisions/reuses the cluster; creates and deletes a unique test DB
make check-storage-solutions  # instructor: run S=5 in scaffold with reference methods in memory
```

No MongoDB URI is needed for either storage tests or the live Atlas check. Ordinary tests
reuse a saved ready cluster but never create one; `make test-atlas` creates one if needed.
Both live checks can incur model/embedding usage.
Tests with mocked HTTP validate the protocol but cannot establish a provider's live support.
An OpenAI-compatible endpoint offering only **Chat Completions** cannot run this app.
Set `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `MODEL`, clear `REASONING_EFFORT` unless the
selected model supports it, and run the check. No provider/key is selected for the event yet.

**Corporate LLM gateway (LiteLLM):** if your key comes from a gateway rather than OpenAI, the key is rejected by `api.openai.com` and every call ends with "the North Pole phone line went a little jingly" (`LLM turn failed` in the log). Point the SDK at the gateway and use a model name the gateway serves:

```bash
OPENAI_BASE_URL=https://<gateway-host>/v1
MODEL=gpt-5                  # ask the gateway: curl -H "Authorization: Bearer $OPENAI_API_KEY" $OPENAI_BASE_URL/models
REASONING_EFFORT=minimal     # keeps replies quick on a phone line
```

The gateway must serve `/v1/responses`. `make check-llm` confirms it.

Browser smoke test with synthetic fixtures (no Atlas/LLM calls):
`uv run --with playwright python -m playwright install chromium`, then
`uv run --with playwright python scripts/smoke_explorer.py`.
Use `PYTHONPATH=build` for the scaffold dashboard. This checks access, records, search,
fallback states, a narrow mobile viewport, and clearing the tab on disconnect.
It also checks generated chat bubbles, an extraction failure/retry, source-message links,
and clearing generated data while preserving caller records, using a deterministic LLM fixture.

### Running this with 70+ attendees

Provision before the exercise in staggered batches; 429 is a shared service limit, not
something to bypass with parallel retries. Pre-provision within the 2-day active window,
or have an organizer claim/prepare persistent clusters. Distribute credentials individually.
A shared read-only, fictional dataset can demonstrate retrieval, but cannot support the
caller-write exercises or normal app startup index creation; it needs a separately
prepared presenter instance. Do not distribute one shared writable cluster credential.

Confirm embedding entitlement and **who pays for Voyage tokens** before enabling memory
across the event. Free tokens are shared at Atlas Organization level across indexing and
queries; query RPM/TPM limits are separate and shared per cluster/model, not per index.
Monitor the auto-embedding dashboard, back off on throttling, and request increases through
support. Changing the model/fields rebuilds and re-embeds; this app detects a mismatch and
falls back rather than automatically changing an existing index. Keep server defaults for
dimensions and quantization until the organizers explicitly agree on changes and costs.

## Known trade-offs

- With `store: false` the conversation is replayed statelessly each round, and reasoning items aren't carried between tool rounds. That costs a little latency on tool-heavy turns compared with replaying OpenAI's encrypted reasoning items, but it keeps history handling simple and robust to interruptions.
- The goodbye wait is an estimate (about 2.6 words per second). ConversationRelay's `events="speaker-events"` could signal the end of speech exactly; that would need a live session to confirm the payload.

## Development

The repo holds two copies of the app. `santa_line/` is the finished app. `build/santa_line/` is the workshop scaffold, where the parts to implement are marked `TODO(<section>)` (see [RUNBOOK.md](RUNBOOK.md)). The shared tests run against either copy:

```bash
make run          # finished app          make run-build    # workshop scaffold
make test         # test finished app     make test-build   # test scaffold (S=3 for one RUNBOOK section)
```

```bash
make test               # fake LLM; also tests MongoDB when saved cluster credentials are ready
make provision-cluster  # optional cluster warm-up; no signup or URI
make test-atlas         # real auto-embedding check using the same saved credentials
```

Advanced developer overrides `MONGODB_URI` and `MONGODB_TEST_URI` remain supported for
existing/local databases, but are not attendee setup steps. With automatic provisioning
disabled and no saved credentials or override, the app uses its in-process store.
