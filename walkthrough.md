# Santa Line walkthrough

This walks you from a fresh checkout to a working Santa phone line: configure it, run it, make a call, read the list, and understand the storage and code. Expect about 20 minutes for the first call; first-time Atlas provisioning may add a few minutes.

**Use this guide to run the finished app.** For the attendee coding exercises, start with [pre-work](pre_work_items.md) and follow [RUNBOOK.md](RUNBOOK.md). For configuration, API, and data-model reference, see [README.md](README.md).

## What you're building

A coworker dials a phone number and talks to Santa. Santa asks who's calling, writes their Christmas wishes on Santa's list, notes any good deeds for the nice list, and says goodbye. Organizers can read the list afterwards.

```
 Phone ──► Twilio Voice ──POST /twiml──► santa-line (FastAPI)
                │                            │ returns <Connect><ConversationRelay url="wss://…/ws?…">
                ▼                            │
       ConversationRelay ◄──── WebSocket /ws ──► RelaySession ──► OpenAI (streaming + tools)
       (speech-to-text,                               │
        text-to-speech)                               └──► SantaRepository ──► memory | MongoDB
                │
                └── when Santa ends the session ──POST /call-ended──► hang up, or dial a human elf
```

Twilio handles the audio: ConversationRelay turns the caller's speech into text and Santa's text back into speech. This app only exchanges text with it over a WebSocket, and in between it asks the LLM what Santa says next.

## 1. Prerequisites

| You need | Notes |
|---|---|
| Python 3.11+ and [uv](https://docs.astral.sh/uv/) | `brew install uv` |
| [ngrok](https://ngrok.com/download), logged in | Gives your laptop a public https URL Twilio can reach |
| A Twilio account with a voice-capable phone number | An upgraded (non-trial) account is simplest |
| Your Twilio **Auth Token** | Console → Account → API keys & tokens. This is different from an API key and secret |
| An API key for a model endpoint that supports the streaming Responses API and function tools | Chat Completions-only endpoints will not work; use `OPENAI_BASE_URL` for a compatible alternate provider |
| Optionally, Docker | Only for running MongoDB locally |

Turn on ConversationRelay once per Twilio account: in the Console, go to **Voice → Settings → General** and accept the **AI Features Addendum**. Without it, calls connect but Santa never speaks.

## 2. Install and configure

Run the following commands from the repository root:

```bash
uv sync
cp .env.example .env
```

Open `.env` and set at least these values:

```bash
OPENAI_API_KEY=sk-...
MODEL=gpt-5-mini
TWILIO_AUTH_TOKEN=...           # required: use the token from the account that owns the number
```

If you use a compatible provider other than OpenAI, also set `OPENAI_BASE_URL` and its `MODEL`.
`REASONING_EFFORT=minimal` is optional and can reduce pauses before Santa speaks.

You do not need a MongoDB account or connection string. By default, startup creates or
resumes an Atlas ephemeral cluster, waits for readiness, and saves its credentials privately
in `.secrets/ephemeral-cluster.json` for the next restart. This can take a few minutes;
run `make provision-cluster` ahead of time if you want to move that wait out of startup.
To work offline without MongoDB, set `AUTO_PROVISION_MONGODB=false`; the app then uses
in-memory storage and data will not survive a restart.

> **No Auth Token handy?** For poking around locally you can set `ALLOW_UNSIGNED_REQUESTS=true` instead. That switches off all Twilio signature checks, so anyone who finds your ngrok URL can talk to Santa on your OpenAI bill. Don't leave it on.

## 3. Run it and expose it

Terminal 1, start ngrok:

```bash
ngrok http 8000
```

Copy the `Forwarding` URL (for example `https://abc123.ngrok-free.app`) and put it in `.env`:

```bash
PUBLIC_BASE_URL=https://abc123.ngrok-free.app
```

`PUBLIC_BASE_URL` makes signature validation exact behind ngrok. The free ngrok plan gives you a new URL on every restart, and when that happens you need to update this value and the Twilio webhook in step 4.

Terminal 2, start the app:

```bash
uv run santa-line
```

The first start may take a few minutes while MongoDB is provisioned. Once it is ready, you
should see:

```
INFO santa_line: storage: MongoRepository
INFO:     Uvicorn running on http://0.0.0.0:8000
```

Check it from another terminal:

```bash
curl https://abc123.ngrok-free.app/health      # {"status":"ok"}
```

## 4. Point your Twilio number at it

1. In the Twilio Console, open **Phone Numbers → Manage → Active numbers** and click your number.
2. Under **Voice Configuration**, set **A call comes in** to **Webhook**, URL `https://abc123.ngrok-free.app/twiml`, method **HTTP POST**.
3. Save.

## 5. Make your first call

Call the number. Santa greets you:

> "Ho ho ho! Merry Christmas! You've reached the North Pole, where Santa's A.I. and his elves keep note of everyone's wishes. Who do I have on the line?"

Here's a call you can try (this is from a real test run):

| You say | Santa does |
|---|---|
| "Hey Santa, it's Priya from the platform team." | Saves Priya on team Platform and asks what she'd like |
| "I want noise-cancelling headphones and a week with no meetings." | Adds both, reads them back, asks if there's anything else |
| "Actually, scratch the headphones." | Removes them |
| "Put my manager on the naughty list." | Declines with a laugh: he never puts named colleagues on the naughty list |
| "I covered everyone's on-call shift last weekend." | Praises you and logs a good deed |
| "That's everything, bye!" | Says a farewell and hangs up |

Things worth trying:

- **Talk over Santa.** He stops mid-sentence and listens. That's barge-in.
- **Call back from the same phone** and give the same name. Santa welcomes you back and can remind you of your list.
- **Have a colleague call from that phone** and ask for your list. Santa refuses: lists are only read to the person who introduced themselves on this call.
- **Ask, sincerely, "Is this an AI? Who sees this?"** Santa answers honestly, then carries on.

In terminal 2 you'll see the call in the logs:

```
INFO santa_line.relay: call CAxxxxxxxx connected
INFO santa_line.llm: tool call save_person
INFO santa_line.llm: tool call add_wishes
INFO santa_line.relay: call CAxxxxxxxx closed (goodbye)
```

What callers and Santa actually say is logged only at `LOG_LEVEL=DEBUG`.

## 6. Read Santa's list

The read-only API is off until you give it a token. Add one to `.env` and restart:

```bash
ADMIN_TOKEN=pick-a-long-random-string
```

Then:

```bash
BASE=https://abc123.ngrok-free.app
AUTH="Authorization: Bearer pick-a-long-random-string"

# Everyone on the list
curl -s -H "$AUTH" "$BASE/api/people" | python3 -m json.tool

# Everyone who has called from one number (POST, so the number stays out of URLs and logs)
curl -s -H "$AUTH" -H 'Content-Type: application/json' \
     -d '{"phone": "+15555550100"}' "$BASE/api/people/lookup"

# Calls Santa flagged for organizer review
curl -s -H "$AUTH" "$BASE/api/calls/flagged"
```

A person record looks like this:

```json
{
  "caller_phone": "+15555550100",
  "name": "Priya",
  "name_key": "priya",
  "team": "platform",
  "wishes": [{"item": "a week with no meetings", "key": "a week with no meetings", "added_at": "2026-10-28T16:02:11Z"}],
  "good_deeds": [{"deed": "covered everyone's on-call shift last weekend", "added_at": "2026-10-28T16:02:40Z"}],
  "created_at": "2026-10-28T16:01:58Z",
  "updated_at": "2026-10-28T16:02:40Z"
}
```

### Santa's List page and demo data

For a friendlier view than curl, open `http://localhost:8000/list` (or `$BASE/list`), enter your `ADMIN_TOKEN` as the passphrase and search by name. Leave the name blank to see everyone. It refreshes every 5 seconds, so you can call Santa, give a wish, and watch it appear.

Each person's card also lists **their calls** (time, length, outcome, any ⚠ review flag), and a **Recent calls** table underneath shows the latest calls from everyone. Phone numbers are blocked out except the last two digits (`••••••••01`), and transcripts are never shown. A call is attached to a person when it came from their number *and* they gave that name on the call, so ring in, introduce yourself, hang up, and your call appears on your card within a few seconds. The raw feed is `GET /api/list/calls` if you want it with curl.

> For a local demo the passphrase can be short (e.g. `ELF`). Use a long random token before exposing the app on a public URL, because the same token opens `/api/people` and `/memories`.

You can also fix the list as entries come in. ✏️ edits a wish or good deed in place, 🗑 removes it, **+ wish** / **+ good deed** add one, **Edit team** changes the team, and **Delete person** removes someone and everything stored about them (list, memory facts, gift history, and their name on call records; the calls themselves stay). Handy when Santa mis-hears something on the phone.

Phone lines mishear names, so there are four ways to fix them:
- **Rename** corrects a name and keeps everything attached to it. If the right name already exists for that caller (say "Dara d a r r a d h" and "Dara"), the two are merged into one.
- **+ name** on a row in *Recent calls* records who was on a call where no name was caught, and adds them to the list.
- **+ name** on a card adds another person for the same caller.
- **+ Add a name** (beside the search box) adds someone by hand, with no call needed. Each change asks for the passphrase (you already entered it) and deletes ask you to confirm.

To have something to show before anyone calls, load the ten fictional demo people:

```bash
uv run python scripts/seed_demo_data.py            # people, wishes, good deeds
uv run python scripts/seed_demo_data.py --memory   # also facts and past gifts (needs ENABLE_MEMORY=true)
```

Each seeded person also gets one fictional finished call, and Hannah's carries a demo review flag, so the calls dashboard isn't empty. Edit [scripts/demo_people.json](scripts/demo_people.json) to add more people and re-run; it skips anything already there.

## 7. Understand and test storage

The finished app already uses MongoDB by default; startup provisions or reuses its Atlas
ephemeral cluster, so there is no connection string to add. The backend is in
[santa_line/storage/mongo.py](santa_line/storage/mongo.py). If you are doing the workshop
exercises in `build/santa_line/`, search for `MONGODB BACKEND` and `TODO(5.3)` instead.
Those comments mark the list-storage code you implement:

| Where | What | Action |
|---|---|---|
| `build/santa_line/storage/mongo.py` | `_ensure_person`, `add_wishes`, `remove_wish` (marked `TODO(5.3)`) | Implement these (see RUNBOOK.md 5.3) |
| `build/santa_line/storage/__init__.py` | `create_repository()` receives automatically resolved cluster credentials | Pre-built |
| `.secrets/ephemeral-cluster.json` | Private Atlas provisioning response | Automatically created and reused; no editing |
| `build/santa_line/main.py` | Calls `repo.init()` at startup and `repo.close()` at shutdown | Nothing; a bad URI fails at boot |

### Automatic account-free setup

```bash
make run
```

Startup handles the ephemeral-cluster API call, readiness and connection automatically.
Allow a few minutes on first use; `make provision-cluster` can do this before you start
the app.
The log shows `storage: MongoRepository`; people and call records persist across restarts.
An optional `make provision-cluster` warm-up uses the same path. Repeating it reuses a ready
cluster or resumes a pending one—there is no URI to copy, paste, or add to `.env`.

With `ENABLE_MEMORY=true` and an `ADMIN_TOKEN`, inspect records through `/memories`.
Unclaimed clusters pause after two days and are deleted after seven. The saved private
file contains the claim link for longer-term retention; never share that file.

### If the provided database has a different shape

All storage goes through one interface, `SantaRepository`, in [santa_line/storage/base.py](santa_line/storage/base.py). To adapt to an existing schema:

1. Copy [santa_line/storage/mongo.py](santa_line/storage/mongo.py) and change the queries to fit the schema you were given.
2. Return your class from `create_repository()` in [santa_line/storage/__init__.py](santa_line/storage/__init__.py).
3. Run the storage tests against it (see step 9).

Nothing outside `santa_line/storage/` talks to the database.

## 8. How a call flows through the code

Follow one call through the code, in order:

**1. The call comes in → `POST /twiml`** ([main.py](santa_line/main.py))
Twilio calls the webhook. The app checks the `X-Twilio-Signature` header, then returns TwiML that tells Twilio to start ConversationRelay with Santa's greeting and voice. The WebSocket URL in that TwiML carries a per-call token that expires and works only once, so a recorded handshake can't be used to open more sessions.

**2. ConversationRelay connects → `WS /ws`** ([main.py](santa_line/main.py), [relay.py](santa_line/relay.py))
The signature and the per-call token are checked, then a `RelaySession` is created for the call. The first message is `setup`, which carries the `callSid` and the caller's number (`from`). People are keyed by that number plus their normalized name. Withheld numbers, and any listed in `SHARED_CALLER_IDS`, get a per-call key instead.

**3. The caller speaks → `prompt` message**
`RelaySession` adds the text to the conversation history and starts the LLM turn as a **separate asyncio task**. That's what lets the WebSocket keep reading while Santa talks.

**4. Santa thinks and talks** ([llm.py](santa_line/llm.py))
`OpenAIBrain.respond()` streams the reply from OpenAI's Responses API. Each text fragment goes straight to Twilio as `{"type":"text","token":…,"last":false}`, so Santa starts speaking before the whole sentence exists. When the model calls a tool, the code runs it and feeds the result back. That repeats until the model answers in plain text, and then `last:true` closes the turn.

**5. Tools touch the list** ([tools.py](santa_line/tools.py))
These are `save_person`, `add_wishes`, `remove_wish`, `read_wish_list`, `record_good_deed`, `flag_for_review`, `end_call`, and `transfer_to_helper`, which is offered only when `ELF_HELPLINE_NUMBER` is set. Every list tool checks the name against the people introduced on *this* call, which is what keeps one coworker from reading another's list on a shared phone.

**6. The caller talks over Santa → `interrupt` message**
The running turn is cancelled. The history is trimmed to exactly what the caller heard (`utteranceUntilInterrupt`), so the model doesn't think it said things that were cut off. Tool calls are shielded from cancellation, so a database write is never left half done.

**7. Goodbye → `end_call`**
Santa speaks the farewell, which can't be interrupted. The app waits about as long as it takes to say what's still queued, then sends `{"type":"end"}`. If the model asked a question in the same breath ("anything else?"), the code refuses the hang-up and waits for the answer.

**8. The session ends → `POST /call-ended`**
Twilio reports the end of the session. The app hangs up, or dials `ELF_HELPLINE_NUMBER` for a transfer. The call record (outcome, people on the call, any review flags) is saved when the WebSocket closes.

## 9. Make Santa yours

| Change | Where |
|---|---|
| Santa's voice | `SANTA_VOICE` in `.env`: an ElevenLabs voice ID (pick a warm, older voice). Leave blank for the default |
| Greeting and fixed lines (goodbye, error, transfer) | [santa_line/prompts.py](santa_line/prompts.py) |
| Personality and rules (humor, naughty-list policy, what to save) | `system_prompt()` in [santa_line/prompts.py](santa_line/prompts.py) |
| Transfers to a real person | `ELF_HELPLINE_NUMBER=+1…` in `.env` turns on the `transfer_to_helper` tool |
| Keep call transcripts | `STORE_TRANSCRIPTS=true` saves them on the `calls` document; Santa's privacy answer mentions it automatically |
| Speech recognition tuning | `TRANSCRIPTION_PROVIDER`, `SPEECH_MODEL`, plus the `hints` list in [santa_line/main.py](santa_line/main.py) |
| Limits (wishes per person, call length) | Constants at the top of [santa_line/tools.py](santa_line/tools.py) and [santa_line/relay.py](santa_line/relay.py) |

If you change the persona, make a test call and listen for two things: replies short enough for a phone (one or two sentences), and nothing invented. An early version saved wishes nobody asked for, because the model copied the example text in a tool description.

## 10. Run the tests

```bash
make test                         # fake LLM; uses ready saved cluster credentials for MongoDB tests
```

To run the storage tests against a real MongoDB (each run uses a throwaway database):

```bash
make provision-cluster            # optional warm-up, automatically retains credentials
make test                         # unique throwaway test databases; no URI required
make test-atlas                   # strict auto-embedding check, also provisions if needed
```

| Test file | Covers |
|---|---|
| `tests/test_app.py` | TwiML, signatures, per-call WebSocket tokens, `/call-ended`, admin API, full WebSocket conversation |
| `tests/test_relay.py` | Turns, interrupts, history trimming, goodbye timing, hang-ups, call limits |
| `tests/test_llm.py` | OpenAI streaming and tool loop, using a fake stream |
| `tests/test_tools.py` | Each tool, input limits, the "introduced on this call" rule |
| `tests/test_prompts.py` | The system prompt covers every tool and rule; tool schemas |
| `tests/test_storage.py` | Both storage backends behave the same |

## 11. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| App exits with `TWILIO_AUTH_TOKEN is required` | Set `TWILIO_AUTH_TOKEN` in `.env` (or `ALLOW_UNSIGNED_REQUESTS=true` for local testing only) |
| Call plays "an application error has occurred" | Twilio couldn't fetch `/twiml`. Check that the webhook URL matches your current ngrok URL, and that the app and ngrok are both running |
| Log shows `rejected request to /twiml: bad Twilio signature` | `PUBLIC_BASE_URL` doesn't match the URL Twilio called (often a stale ngrok URL), or the Auth Token is wrong. Use the Auth Token, not an API secret |
| Log shows `rejected WebSocket: bad signature, token or replay` | Same `PUBLIC_BASE_URL` mismatch, or a WebSocket opened outside a real Twilio call |
| The call connects but Santa never speaks | The AI Features Addendum isn't accepted (step 1), or `SANTA_VOICE` isn't a valid ElevenLabs voice ID. Try leaving it blank |
| Santa says "the North Pole phone line went a little jingly" | An OpenAI error or timeout. Check the logs for `LLM turn failed`. If your key comes from a gateway such as LiteLLM, set `OPENAI_BASE_URL` (e.g. `https://<gateway>/v1`) and a `MODEL` the gateway serves (`gpt-5`), then run `make check-llm` |
| `/list` says "That's not the elf passphrase." | Use the value of `ADMIN_TOKEN` from `.env`, and restart the app after changing it |
| Long pauses before Santa answers | Set `REASONING_EFFORT=minimal`. Pauses are longest on turns where Santa uses a tool before speaking |
| Cluster provisioning is rate-limited or interrupted | Retry `make provision-cluster` as directed; saved pending clusters resume automatically. A paused cluster needs the saved claim link, not a pasted URI |
| Santa's goodbye sounds clipped, or there's a pause before the hang-up | The wait is an estimate at 2.6 words per second. Tune `WORDS_PER_SECOND` in [santa_line/relay.py](santa_line/relay.py) |
| Twilio-side details | Twilio Console → **Monitor → Logs → Errors** lists ConversationRelay errors per call |

## 12. Before you share the number around the office

- [ ] `TWILIO_AUTH_TOKEN` and `PUBLIC_BASE_URL` set; `ALLOW_UNSIGNED_REQUESTS` off
- [ ] `ADMIN_TOKEN` is long and random, and only shared with organizers
- [ ] If desk phones show the company's main number as caller ID, it's listed in `SHARED_CALLER_IDS`
- [ ] Automatic cluster creation/reuse works and lists survive restarts; claim the cluster before longer-term use
- [ ] A stable public URL (a reserved ngrok domain or a real deployment) instead of a URL that changes on every restart
- [ ] Someone knows how to read `/api/calls/flagged` and what to do with a flag
- [ ] A few test calls made with the final voice and persona
