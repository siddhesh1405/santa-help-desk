# Santa Line – Voice AI Agent Runbook

- **Project:** A "Call Santa" voice AI agent for an office holiday line, with ConversationRelay and a pluggable MongoDB backend
- **Focus:** Taking the Forge Virtual Vanguard pattern to a real, safe-to-share phone line
- **Tech Stack:** Python 3.11+ (FastAPI + uvicorn), Twilio ConversationRelay, a streaming Responses-compatible LLM, MongoDB (PyMongo async), Atlas automated embedding, a pre-built Memory Explorer UI
- **Duration:** **20 minutes** (presenter-led demo) or **40 minutes** (adds one hands-on exercise and the memory demo). See the agenda below. Section 5.6 and the full build-along are take-home. Organizers must approve the final agenda.
- **Outcome:** A working Santa phone line with optional caller-scoped memory. Invent a previous-year gift history, share current interests, then call back after an app restart: Santa recalls relevant interests and distinguishes previous wishes from reported received gifts. Inspect records, actual embedding projections and retrievals in the Memory Explorer.

> **Start here:** To run the finished app without workshop exercises, use the [walkthrough](./walkthrough.md). For the workshop, complete [pre-work](./pre_work_items.md), then follow this runbook. The root [README](./README.md) is the configuration and API reference.

---

## Workshop at a Glance

### The big picture (say this first, about 5 minutes)

```
 Caller's phone
      │  (PSTN call)
      ▼
 Twilio ConversationRelay ── speech-to-text / text-to-speech handled for you
      │  (WebSocket: text in, text out)
      ▼
 Your FastAPI app (Python)
   ├─ main.py      /twiml, /call-ended, /ws        ← Sections 2, 3
   ├─ relay.py     one object per phone call       ← Section 3
   ├─ llm.py       streaming LLM + tool loop       ← Section 4
   ├─ tools.py     what Santa can do               ← Section 4
   └─ storage/     repository interface → MongoDB  ← Section 5
```

**One-sentence pitch:** Twilio turns the call into text over a WebSocket; your server decides what Santa says; MongoDB remembers who called and what they wished for.

### Suggested agenda

Pick one track. **Both assume Sections 1–2 (setup, ngrok, Twilio webhook) are finished before the session**, using [`pre_work_items.md`](./pre_work_items.md). There is no time to install anything live. Run the **finished app** (`make run`) for all demos so nothing depends on live typing, except the one hands-on step in the 40-minute track.

#### Track 1: 20 minutes, presenter-led

| Min | Part | What you do | Section |
|---|---|---|---|
| 3 | **Big picture** | Diagram above; place a live call so the room hears Santa | top of page |
| 4 | **Call → WebSocket** | Show `/twiml` and the `prompt`/`interrupt` handlers; talk over Santa to show barge-in | 2.3, 3.2, 3.3 |
| 4 | **Santa's brain** | Show the prompt and one tool; run "wish for X, scratch X, goodbye" | 4.1–4.3, 4.6 |
| 5 | **MongoDB** | Show one person document and the atomic wish update; restart the app, call back, Santa remembers | 5.1–5.3, 5.5 |
| 2 | **Safety** | Signature check (403 on unsigned curl), speaker rule | 6.1, 6.3, 6.6 |
| 2 | **Wrap** | Recap and pre-share checklist | 7.4, Summing Up |

#### Track 2: 40 minutes, adds hands-on and memory

Everything in Track 1, with these changes:

| Min | Part | What you do | Section |
|---|---|---|---|
| 3 | **Big picture** | Same as Track 1 | top of page |
| 4 | **Call → WebSocket** | Same as Track 1 | 2.3, 3.2, 3.3 |
| 5 | **Santa's brain** | Same as Track 1, plus the "no examples in tool descriptions" lesson | 4.1–4.6 |
| 12 | **Hands-on: MongoDB** | Attendees implement `add_wishes` in `mongo.py`, run `make test-build S=5`, restart-persistence call | 5.3, 5.5 |
| 10 | **Demo: semantic memory** | Presenter runs two calls and the Memory Explorer; attendees do **not** code 5.4 | 5.4 |
| 4 | **Safety** | Track 1 content, plus the per-call WebSocket token | 6.1–6.3, 6.6 |
| 2 | **Wrap** | Recap and take-home pointers | 7.4, Summing Up |

> [!NOTE]
> **Take-home (not in either track):** the full build-along of sections 3–4, exercise 5.4, the dashboard live-code blocks (5.6), 7.1–7.3 and Appendix A. Nothing here is lost; it is just not on the clock.

> [!TIP]
> Attendees who want to follow along in `build/` can do so after the session. `make test-build S=<n>` tells them when each section is right. Section times in the banners below are for the take-home pace, so ignore them when running a track above.

### How each section is laid out

Every section starts with a short banner:

> **⏱ time · mode** · **Goal** (one line) · **Say** (the talk track)

and ends with a checklist and a ✅ line. Look for these markers:

| Marker | Meaning |
|---|---|
| **Your task** | Code you write in `build/santa_line/` (look for `TODO(<section>)`) |
| 💡 *Click to see the solution* | The answer, collapsed. Open it only if you are stuck |
| `make test-build S=<n>` | The checkpoint for section *n*. Run it before moving on |
| `- [ ]` list | What "done" looks like |

---

## What You'll Learn

- How to port the ConversationRelay + WebSocket pattern from Node/Fastify to Python/FastAPI
- How to handle barge-in correctly with asyncio tasks, and keep the conversation history honest when the caller interrupts
- How to give an LLM tools that read and write a real data store, and stop it from inventing data
- How to end a call cleanly without cutting off the goodbye
- How to put storage behind an interface so a MongoDB backend can be plugged in later
- How to provision an Atlas ephemeral cluster without a MongoDB account, upsert durable facts, and retrieve them with caller-filtered vector search and automatic Voyage embeddings
- How to distinguish current-call history, structured gift records, and semantic memory—and inspect the actual retrieval in a UI
- How the organizer dashboard works: reading the newest calls, editing one element inside an array, keeping several collections consistent on delete and rename, and blocking phone numbers on the server (section 5.6)
- How to lock the line down: Twilio signature validation, per-call WebSocket tokens, and privacy on shared office phones

## Prerequisites

- **Python 3.11+** and **[uv](https://docs.astral.sh/uv/)** (`brew install uv`)
- **ngrok** installed and authenticated ([download](https://ngrok.com/download))
- **Twilio Account**, upgraded and active, with a Voice-enabled phone number
- **LLM provider key/model** supporting streaming Responses API and function tools; configure `OPENAI_BASE_URL` for another provider, then run `make check-llm`. Chat-completions-only endpoints are insufficient. The event provider/key is still to be decided.
- **Atlas ephemeral cluster:** startup creates/reuses it automatically—no signup, URI, or copy/paste. Optionally run `make provision-cluster` ahead of time. Private credentials stay in `.secrets/ephemeral-cluster.json`. Cluster activation and vector-index readiness are separate; allow time before section 5.4.
- **Docker** (optional), to run MongoDB locally
- **make** (preinstalled on macOS and most Linux)
- **Basic knowledge:** Python and `async`/`await`, HTTP APIs, WebSockets

> [!TIP]
> **How this workshop is structured.** As in Forge, there are two copies of the app:
>
> - **[`./build/santa_line/`](./build/santa_line/)** is your scaffold. The server, the OpenAI streaming loop, storage plumbing and security are pre-built. The pieces you implement are marked `# TODO(<section>)`, each with step-by-step comments.
> - **[`./santa_line/`](./santa_line/)** is the complete implementation. If you get stuck, open **💡 Click to see the solution** or read the matching file there.
>
> | Command | What it does |
> |---|---|
> | `make run-build` | Run **your** build (logs `running: build`) |
> | `make run` | Run the finished app (logs `running: final`) |
> | `make test-build S=3` | Check your work for one section (here, section 3) |
> | `make test-build` | Run every test against your build |
>
> Sections 2–6 each end with a phone-call test and a `make test-build S=<n>` checkpoint. The checkpoint tests simulate Twilio and OpenAI, so they run in seconds.
>
> New in 5.4: the Memory Explorer and memory/gift tools are pre-built. Attendees implement only `remember_fact` and `_vector_recall` in `build/santa_line/storage/mongo_facts.py`. The two checkpoint tests deliberately fail until those exercises are complete, even without Atlas credentials.
>
> Always use the `make` targets (or `PYTHONPATH=build uv run santa-line` / `PYTHONPATH=build uv run pytest`). `python -m pytest` and `python -c` put the project root first on the path and would silently load the finished `santa_line/` instead of your build. The test suite refuses to run in that case.

> [!TIP]
> Coming from Forge Virtual Vanguard? Here's how the files map:
>
> | Forge (Node) | Santa Line (Python) |
> |---|---|
> | `build/` / `final/` | `build/santa_line/` / `santa_line/` |
> | `npm start` / `npm run start:final` | `make run-build` / `make run` |
> | `routes/twiml.js` | `main.py`: `/twiml` and `/call-ended` |
> | `routes/websocket.js` | `main.py`: `/ws`, plus `relay.py` |
> | `services/llm.js` | `llm.py` (streaming loop), `tools.py` (tools), `prompts.py` (persona) |
> | `services/transit-data.js` + `assets/routes.json` | `storage/` (memory or MongoDB) |

---

## Part A: Get Connected

### 1. Setup

> **⏱ pre-work (not on the clock) · You build**
> **Goal:** The server runs locally and is reachable from the internet.
> **Say:** "Everything we build runs on your laptop. ngrok gives it a public address so Twilio can reach it. The one secret that matters is your Twilio Auth Token, because we use it to prove requests really came from Twilio."
> **Pre-work:** everything in [`pre_work_items.md`](./pre_work_items.md) should already be done.

#### 1.1 Install dependencies

From the repository root, run:

```bash
uv sync
```

`uv sync` creates `.venv/` and installs FastAPI, uvicorn, the OpenAI and Twilio SDKs, PyMongo and the test tools.

#### 1.2 Configure environment variables

Create a `.env` file from the template:

```bash
cp .env.example .env
```

**Get your Twilio Auth Token:**

This project validates Twilio's request signatures, which needs your account **Auth Token**. This is different from the API key and secret the Forge workshop used.

1. Log in to your [Twilio Console](https://console.twilio.com/)
2. Navigate to **Account → API keys & tokens**
3. Under **Auth Tokens**, reveal and copy the **Auth Token**

**Fill in your credentials:**

| Variable | Description | Example |
|----------|-------------|---------|
| `OPENAI_API_KEY` | Your OpenAI API key | `sk-...` |
| `OPENAI_BASE_URL` | Optional Responses-compatible provider base URL | Provider's API URL, including its version prefix. For a LiteLLM gateway use `https://<gateway>/v1` and a `MODEL` the gateway serves (check `<url>/models`) |
| `MODEL` | OpenAI model | `gpt-5-mini` |
| `REASONING_EFFORT` | Lower means Santa starts talking sooner | `minimal` |
| `TWILIO_AUTH_TOKEN` | Your Twilio Auth Token (**required**) | `your-auth-token` |
| `PUBLIC_BASE_URL` | Your ngrok URL (set in step 1.4) | `https://abc123.ngrok-free.app` |
| `PORT` | Server port (default 8000) | `8000` |
| `ENABLE_MEMORY` | Opt-in memory and gift-history tools; default off | `true` for section 5.4 |
| `WORKSHOP_DEMO` | Ask for invented history, label saved facts/gifts fictional | `true` for section 5.4 |
| `ADMIN_TOKEN` | Passphrase for the Memory Explorer, `/list` page and organizer API | Generate locally; never project it |

> [!NOTE]
> MongoDB setup is automatic. Do not enter a database connection string. Startup creates
> or resumes an ephemeral cluster and saves credentials privately. The scaffold needs
> section 5.3 completed before MongoDB can save people/wishes; the reference app is ready.

> [!WARNING]
> The app refuses to start without `TWILIO_AUTH_TOKEN`. For quick local experiments only, you can set `ALLOW_UNSIGNED_REQUESTS=true` instead. That turns off all signature checks, so anyone with your ngrok URL can talk to Santa on your OpenAI bill.

#### 1.3 Review the bootstrap code

Take a moment to explore [`./build/santa_line/`](./build/santa_line/):

- [`build/santa_line/main.py`](./build/santa_line/main.py): FastAPI app. The `/ws`, `/health` and `/api/*` routes and the signature checks are pre-built; you'll implement `/twiml` and `/call-ended` (**TODO 2.3, 2.4**)
- [`build/santa_line/relay.py`](./build/santa_line/relay.py): one ConversationRelay session (one phone call). You'll implement the message handlers (**TODO 3.1–3.3**) and the goodbye (**TODO 4.5**)
- [`build/santa_line/prompts.py`](./build/santa_line/prompts.py): Santa's persona. You'll write the system prompt (**TODO 4.1**)
- [`build/santa_line/tools.py`](./build/santa_line/tools.py): Santa's tools. `save_person`, `end_call` and `transfer_to_helper` are done; you'll add the list tools (**TODO 4.2, 4.3**)
- [`build/santa_line/llm.py`](./build/santa_line/llm.py): OpenAI streaming and the tool loop (pre-built)
- [`build/santa_line/storage/`](./build/santa_line/storage/): repository interface and in-memory store pre-built; finish list storage (**TODO 5.3**) and memory upsert/vector recall in `mongo_facts.py` (**TODO 5.4**). Four finished-but-commented-out blocks for the Santa's List dashboard are marked `LIVE CODE` in `storage/mongo.py` and `list_page.py` (**5.6**)
- [`santa_line_ui/`](./santa_line_ui/): shared pre-built status page and Memory Explorer. No frontend exercise or separate server.
- [`build/santa_line/security.py`](./build/santa_line/security.py), [`config.py`](./build/santa_line/config.py): pre-built
- [`tests/`](./tests/): about 100 tests, shared by `build/` and the final app, each tagged with the section it checks

#### 1.4 Start ngrok

In a separate terminal, start ngrok:

```bash
ngrok http 8000
```

Copy your **Forwarding URL** (e.g., `https://abc123.ngrok-free.app`) into `.env` as `PUBLIC_BASE_URL`. You'll also use it to configure your Twilio phone number.

> [!IMPORTANT]
> On the free ngrok plan the URL changes every time ngrok restarts. When it does, update both `PUBLIC_BASE_URL` and the Twilio webhook, or signature checks fail.

> ngrok isn't the only option. Any public HTTPS URL that reaches port 8000 works (Cloudflare Tunnel, Tailscale Funnel, or a deployed host such as Render or Fly.io). Use the same steps with that URL.

#### 1.5 Start the server

```bash
make run-build
```

> [!NOTE]
> This starts the server from the `build/` directory. To try the finished app instead, run `make run`.

You should see (abridged; real lines start with a timestamp):

```
INFO santa_line: running: build
INFO santa_line: storage: MongoRepository
INFO:     Uvicorn running on http://0.0.0.0:8000
```

Check the health endpoint: `http://localhost:8000/health` should return `{"status":"ok"}`.

- [ ] Server starts and logs `running: build` and `storage: MongoRepository`
- [ ] `/health` returns `{"status":"ok"}` locally and through the ngrok URL

✅ **Setup done.**

---

### 2. ConversationRelay Setup

> **⏱ pre-work for attendees; ~2 min to demo · You build**
> **Goal:** Dial your number and hear Santa's greeting.
> **Say:** "A call arrives as an HTTP request. We answer with TwiML that says 'bridge this call to my WebSocket.' Hearing the greeting proves the whole chain works: phone, Twilio, ngrok, your server."

In this section you'll connect a Twilio phone number to the app so that calls are bridged to your server over a WebSocket.

#### 2.1 Enable ConversationRelay

ConversationRelay requires the AI Features Addendum to be accepted on your Twilio account.

1. Go to the [Twilio Console](https://console.twilio.com/)
2. Navigate to **Voice → Settings → General**
3. Turn on the **Predictive and Generative AI/ML Features Addendum**

> [!IMPORTANT]
> This step is required before ConversationRelay will work. See the [onboarding docs](https://www.twilio.com/docs/voice/conversationrelay/onboarding) for details.

#### 2.2 Configure the phone number webhook

1. In the Twilio Console, go to **Phone Numbers → Manage → Active Numbers**
2. Select the phone number you want to use
3. Go to the **Configure** tab
4. Under **Voice Configuration**, set:
    - **Configure with:** "Webhook, TwiML Bin, Function, Studio Flow, Proxy Service"
    - **A call comes in:** Webhook
    - **URL:** `{your_ngrok_url}/twiml` (e.g., `https://abc123.ngrok-free.app/twiml`)
    - **HTTP Method:** POST
5. Click **Save configuration**

> [!IMPORTANT]
> - The URL must end in `/twiml`. Without it Twilio posts to `/`, which answers 405 and callers hear "We are sorry, an application error occurred".
> - **A call comes in** must be **Webhook**. If it is still a Studio Flow (such as "Voice IVR"), callers just hear hold music and your server never sees the call.
> - `TWILIO_AUTH_TOKEN` must belong to the same account as the number. Account SIDs start with `AC` (a stray extra `A` is an easy typo).
> - Free ngrok URLs change on restart. Update this webhook and `PUBLIC_BASE_URL` each time, then `make restart`.

**If calls fail:** open the ngrok inspector at `http://localhost:4040` and look at what Twilio sent and what came back.

| You see | Meaning |
|---|---|
| No requests | Twilio isn't reaching ngrok: wrong URL, Studio Flow still selected, or the number is on another account |
| `POST / 405` | Missing `/twiml` in the webhook URL |
| `POST /twiml 403` | Signature check failed: wrong-account auth token or mismatched `PUBLIC_BASE_URL` |
| 502 / 504 | The app isn't running on port 8000 |

`http://localhost:8000/` also shows a status page (hotline number plus component health) to confirm the app is up.

#### Reading the status page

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

#### 2.3 The TwiML route: `/twiml`

When a call comes in, Twilio POSTs to `/twiml`. The app answers with TwiML that tells Twilio to start ConversationRelay and open a WebSocket back to the server.

Open `build/santa_line/main.py` and find `TODO(2.3)` in `incoming_call`. The WebSocket URL (`ws_url`, with its per-call token) is already computed for you. For now, the route just says the workshop is still being built.

> [!IMPORTANT]
> **Your task:** Return `<Connect action="/call-ended"><ConversationRelay … /></Connect>` with Santa's greeting and voice.

**Key implementation points:**

- Build the TwiML with the Twilio helper library (`VoiceResponse`, `Connect`, `conversation_relay(...)`) rather than an f-string. The helper XML-escapes the greeting, so an apostrophe like "You've" can't break the XML.
- `url` is `wss://<public host>/ws`. Behind ngrok, take the host from `PUBLIC_BASE_URL` (or `X-Forwarded-*`), not from what uvicorn sees locally.
- `action="/call-ended"` tells Twilio where to POST when the ConversationRelay session ends (Section 2.4).
- Attributes used: `welcomeGreeting`, `ttsProvider="ElevenLabs"`, `language="en-US"`, `interruptible="any"`, `hints` (words to help speech recognition, such as Rudolph and North Pole), and an optional `voice`.
- Already done for you: signature validation is wired in through `Depends(verify_twilio)` in the route's signature. Section 6 explains it.

> [!TIP]
> See the [ConversationRelay noun docs](https://www.twilio.com/docs/voice/conversationrelay/conversationrelay-noun) for all available attributes. Python attribute names are snake_case (`welcome_greeting`), and the helper turns them into camelCase in the XML.

<details>
<summary>💡 Click to see the solution</summary>

From [`santa_line/main.py`](./santa_line/main.py):

```python
@app.api_route("/twiml", methods=["GET", "POST"])
async def incoming_call(request: Request, form: dict[str, str] = Depends(verify_twilio)):
    ws_url = to_ws(public_base(request.url, request.headers, settings.public_base_url)) + "/ws"
    call_sid = form.get("CallSid") or request.query_params.get("CallSid", "")
    if settings.twilio_auth_token and call_sid:
        expires = int(time.time()) + WS_TOKEN_TTL
        token = call_token(settings.twilio_auth_token, call_sid, expires)
        ws_url += "?" + urlencode({"cs": call_sid, "exp": expires, "t": token})
    relay_attrs: dict[str, Any] = {
        "url": ws_url,
        "welcome_greeting": welcome_greeting(settings.enable_memory),
        "tts_provider": settings.tts_provider,
        "language": settings.language,
        "interruptible": "any",
        "hints": "Santa,Rudolph,reindeer,elves,North Pole,Christmas,Mrs. Claus,naughty list,nice list",
    }
    if settings.santa_voice:
        relay_attrs["voice"] = settings.santa_voice
    # … optional transcription_provider / speech_model …

    response = VoiceResponse()
    connect = Connect(action="/call-ended", method="POST")
    connect.conversation_relay(**relay_attrs)
    response.append(connect)
    return twiml(response)
```

The `?cs=…&exp=…&t=…` query string is the per-call WebSocket token from Section 6.2. You can ignore it for now.

</details>

#### 2.4 The action route: `/call-ended`

This is the Python version of Forge's `/transfer` route. Twilio POSTs here when the ConversationRelay session ends. The `HandoffData` field carries the JSON our app sent in its `end` message.

> [!IMPORTANT]
> **Your task:** Implement `TODO(2.4)` in `call_ended` (`build/santa_line/main.py`). The placeholder only hangs up.

**Key implementation points:**

- Parse `HandoffData` safely. It can be missing, for example when the session failed.
- `reason == "transfer"`: `<Dial>` the human helper if `ELF_HELPLINE_NUMBER` is set, otherwise say that the elves are busy.
- An `ErrorCode` without a goodbye means the session broke: log it and apologise with `<Say>`.
- Always finish with `<Hangup/>`.

<details>
<summary>💡 Click to see the solution</summary>

```python
@app.post("/call-ended")
async def call_ended(form: dict[str, str] = Depends(verify_twilio)):
    response = VoiceResponse()
    try:
        handoff = json.loads(form.get("HandoffData") or "{}")
    except json.JSONDecodeError:
        handoff = {}
    reason = handoff.get("reason") if isinstance(handoff, dict) else None

    if reason == "transfer":
        if settings.elf_helpline_number:
            response.dial(settings.elf_helpline_number)
        else:
            response.say(NO_HELPER_LINE, voice=SAY_VOICE)
    elif reason != "goodbye" and form.get("ErrorCode"):
        log.error("ConversationRelay session ended with error %s: %s",
                  form.get("ErrorCode"), form.get("ErrorMessage"))
        response.say(SESSION_ERROR_LINE, voice=SAY_VOICE)
    response.hangup()
    return twiml(response)
```

</details>

#### 2.5 Test the ConversationRelay connection

1. Restart your server: `make run-build`
2. Call your Twilio phone number
3. You should hear: _"Ho ho ho! Merry Christmas! You've reached the North Pole, where Santa's A.I. and his elves keep note of everyone's wishes. Who do I have on the line?"_
4. Check your server logs. Until you finish section 3.1 you'll see `TODO 3.1: setup received for CA…`.
5. Check your work: `make test-build S=2`

> [!NOTE]
> At this point Santa won't respond to what you say. We haven't implemented the WebSocket message handling yet. But hearing the greeting confirms ConversationRelay is working.

- [ ] Calling the number plays Santa's greeting
- [ ] Server logs show the `setup` message arriving
- [ ] `make test-build S=2` passes
- [ ] No `bad Twilio signature` warnings (if you see one, recheck `PUBLIC_BASE_URL`)

✅ ConversationRelay connected.

---

## Part B: Make Santa Talk

### 3. WebSocket Session Handling

> **⏱ ~4 min demo (take-home build ~12 min)**
> **Goal:** Santa hears the caller, replies, and stops talking when interrupted.
> **Say:** "The WebSocket carries text, not audio. The trap is barge-in: if we wait for the whole LLM reply, we can't read the 'interrupt' message. So each reply is its own asyncio task that we can cancel. And when the caller cuts Santa off, we trim the history to what they actually heard."

Now let's handle the messages ConversationRelay sends over the WebSocket. In Forge these live in a `switch` inside `websocket.js`. Here each call gets a `RelaySession` object in `relay.py`, and the pre-built `/ws` route in `main.py` just feeds it messages. Open [`build/santa_line/relay.py`](./build/santa_line/relay.py): `handle()` already routes each message type to a method, and the methods you'll fill in are marked `TODO(3.x)`.

> [!TIP]
> ConversationRelay sends these message types over WebSocket:
> - **`setup`**: sent once when the connection opens. Contains `callSid`, `from`, `to` and other call metadata.
> - **`prompt`**: sent when the caller finishes speaking. Contains the transcribed text in `voicePrompt`.
> - **`interrupt`**: sent when the caller speaks while Santa is talking. Contains `utteranceUntilInterrupt`.
> - **`dtmf`**: sent when the caller presses a key.
> - **`error`**: sent when an error occurs.
>
> We send back **`text`** messages (`{"type":"text","token":"…","last":false}`) and, to hand the call back to TwiML, an **`end`** message. See the [WebSocket messages docs](https://www.twilio.com/docs/voice/conversationrelay/websocket-messages).

#### 3.1 Handle the `setup` message

> [!IMPORTANT]
> **Your task:** Implement `TODO(3.1)` in `_on_setup`: create the per-call context, and decide who is calling. `caller_key()` is pre-built.

**Key implementation points:**

- Store `callSid` and build a `CallContext` that the tools will use (Section 4).
- Santa's list is keyed by **the calling number plus the person's name**. Use `from` as the phone key, except for withheld numbers: Twilio sends placeholders such as `+266696687` ("ANONYMOUS" on a keypad). Those, and any numbers listed in `SHARED_CALLER_IDS`, get a per-call key so strangers don't share a list.
- If the WebSocket was opened with a per-call token (Section 6.2), `self._expected_call_sid` holds the CallSid it was issued for. Raise `SessionRejected(call_sid)` when `setup` names a different call, and the pre-built `/ws` route closes the socket. This check is tested in this section's checkpoint.
- Reset `self._started_at = self._clock()`, so the call-length limit counts from now.
- Record the call start in storage, but don't let a storage error kill the call.

<details>
<summary>💡 Click to see the solution</summary>

```python
def caller_key(from_number: str | None, call_sid: str, shared: Collection[str] = ()) -> str:
    """Key people by the calling phone. Withheld or shared numbers get a per-call key."""
    number = (from_number or "").strip()
    if (
        not number
        or number.lower() in {"anonymous", "restricted", "unknown", "private", "blocked"}
        or number.lstrip("+") in WITHHELD_PLACEHOLDERS
        or number in shared
    ):
        return f"anonymous:{call_sid}"
    return number


async def _on_setup(self, message: dict[str, Any]) -> None:
    # (pre-built) ignore a repeated setup …
    call_sid = str(message.get("callSid") or message.get("sessionId") or "unknown")
    if self._expected_call_sid and call_sid != self._expected_call_sid:
        raise SessionRejected(call_sid)
    phone = caller_key(message.get("from"), call_sid, self._shared_caller_ids)
    self.ctx = CallContext(call_sid=call_sid, caller_phone=phone,
                           repo=self._repo, helper_available=self._helper_available,
                           enable_memory=self._enable_memory, workshop_demo=self._workshop_demo)
    self._started_at = self._clock()
    log.info("call %s connected", call_sid)
    try:
        await self._repo.start_call(call_sid, phone)
    except Exception:
        log.exception("could not record call start for %s", call_sid)
```

</details>

#### 3.2 Handle the `prompt` message: run each turn as a task

This is the core handler, and the biggest difference from the Node version.

> [!IMPORTANT]
> **Your task:** Implement `TODO(3.2)` in `_on_prompt` and `_run_turn`. When the caller speaks, add the text to the history and start Santa's reply **without blocking the WebSocket receive loop**. `_cancel_turn()`, `_send_text()` and `_begin_ending()` are pre-built helpers you can call.

**Why it matters:** if `prompt` awaited the whole LLM reply, the server couldn't read the next message while Santa talks. An `interrupt` would sit unread until Santa finished, and barge-in would be broken. In Node, the event loop and `AbortController` handle this. In Python, start the reply with `asyncio.create_task(...)` and cancel that task to interrupt it.

**Key implementation points:**

- Ignore partial transcripts (`last: false`, only sent when `partialPrompts` is on) and empty text.
- Cancel any turn still running, then append `{"role": "user", "content": text}`.
- Remember where this turn starts in the history (`_turn_start`). The interrupt handler needs it.
- Start the turn as a task. Inside it, stream tokens with `last: false`, then send `{"token": "", "last": true}` to finish. Don't send `end` on a normal turn.
- On an LLM error, speak a friendly apology instead of going silent.
- Wrap the call at 60 turns or 15 minutes, so a speakerphone left open at the party doesn't run up the bill.

<details>
<summary>💡 Click to see the solution</summary>

```python
async def _on_prompt(self, message: dict[str, Any]) -> None:
    if message.get("last") is False:
        return  # partial transcript (only sent when partialPrompts is enabled)
    text = str(message.get("voicePrompt") or "").strip()[:MAX_PROMPT_CHARS]
    if not text or self.ending:
        return
    log.debug("caller said: %s", text)
    await self._cancel_turn()
    self._cycle_text = ""
    self.history.append({"role": "user", "content": text})
    self._turns += 1
    if self._turns > MAX_TURNS or self._clock() - self._started_at > MAX_CALL_SECONDS:
        self._begin_ending(TIME_UP_LINE, "time_limit")
        return
    self._turn_start = len(self.history)
    self._turn = asyncio.create_task(self._run_turn())


async def _run_turn(self) -> None:
    ctx = self.ctx
    ctx.action = ctx.action_text = None  # a cancelled turn may have left these set
    try:
        try:
            await self._brain.respond(self.history, ctx, self._send_token)
        except (asyncio.CancelledError, SocketClosed):
            raise
        except Exception:
            log.exception("LLM turn failed on %s", ctx.call_sid)
            await self._send_text(ERROR_LINE, last=True)
            return

        if ctx.action == "end":
            self._begin_ending(ctx.action_text or GOODBYE_FALLBACK, "goodbye")
        elif ctx.action == "transfer":
            self._begin_ending(TRANSFER_LINE, "transfer")
        else:
            await self._send_text("", last=True)
    except SocketClosed:
        log.info("caller hung up mid-turn on %s", ctx.call_sid)
```

</details>

#### 3.3 Handle `interrupt`: keep the history honest

When the caller talks over Santa, ConversationRelay stops the speech and sends `interrupt` with `utteranceUntilInterrupt`, the text the caller actually heard.

> [!IMPORTANT]
> **Your task:** Implement `TODO(3.3)` in `_on_interrupt` and `_trim_to_heard`. Cancel the running turn, **and** trim the history so the model knows exactly what was said.

**Why it matters:** the LLM writes far faster than TTS speaks. By the time the caller interrupts, the history may hold a whole paragraph the caller never heard. Without trimming, Santa will later "remember" saying it. One turn can also hold several assistant text items (text, then a tool call, then more text), so trim across all of them. Keep the tool-call items, because every `function_call` must keep its output.

<details>
<summary>💡 Click to see the solution</summary>

```python
async def _on_interrupt(self, message: dict[str, Any]) -> None:
    if self.ending:
        return
    await self._cancel_turn()
    self._cycle_text = ""
    heard = message.get("utteranceUntilInterrupt")
    if heard is not None:
        self._trim_to_heard(str(heard))


def _trim_to_heard(self, heard: str) -> None:
    remaining = " ".join(heard.split())
    keep: History = self.history[: self._turn_start]
    cut = False
    for item in self.history[self._turn_start :]:
        if item.get("role") != "assistant":
            keep.append(item)          # function_call / function_call_output stay
            continue
        if cut:
            continue                   # never heard: drop it
        content = " ".join(str(item.get("content") or "").split())
        if remaining.startswith(content):
            remaining = remaining[len(content) :].lstrip()
            keep.append(item)          # heard in full
            continue
        cut = True
        if remaining:
            keep.append({**item, "content": remaining})   # heard up to here
    self.history[:] = keep
```

</details>

#### 3.4 Review `dtmf`, `error`, and close (pre-built)

There's nothing to write here, but it's worth knowing how a call is torn down. `dtmf` and `error` are just logged. When the socket closes, `RelaySession.close()` cancels any running turn and the goodbye task, then saves the call outcome (`goodbye`, `transfer`, `time_limit` or `caller_hung_up`).

<details>
<summary>💡 Click to see the solution</summary>

The `/ws` route in [`santa_line/main.py`](./santa_line/main.py), simplified (no security checks or bad-JSON handling):

```python
@app.websocket("/ws")
async def relay_socket(websocket: WebSocket):
    # … signature + per-call token checks (Section 6) …
    await websocket.accept()

    send_lock = asyncio.Lock()

    async def send_json(payload: dict[str, Any]) -> None:
        async with send_lock:
            try:
                await websocket.send_text(json.dumps(payload))
            except Exception as exc:  # disconnects surface as several exception types
                raise SocketClosed() from exc

    session = RelaySession(send_json, repo, brain, ...)
    try:
        while True:
            message = json.loads(await websocket.receive_text())
            if isinstance(message, dict):
                await session.handle(message)
    except (WebSocketDisconnect, RuntimeError, KeyError):
        pass  # caller hung up
    finally:
        await session.close()
```

The lock matters because the turn task and the goodbye task can both send at once.

</details>

#### 3.5 Test WebSocket handling

1. Restart your server and call the number
2. After the greeting, say _"Hi Santa, it's Priya"_
3. While Santa is replying, **talk over him**. He should stop mid-sentence and listen.
4. Check your logs for `call CA… connected` (tool calls such as `save_person` show up in section 4)
5. Check your work: `make test-build S=3`

> [!NOTE]
> Santa will only tell you his list isn't ready yet. That's the placeholder system prompt in `prompts.py`, which you'll replace in section 4. Interrupting still works.

> [!TIP]
> Set `LOG_LEVEL=DEBUG` to see what the caller said and what Santa replied. Content is kept out of the default `INFO` logs on purpose.

- [ ] `call CA… connected` appears when the call starts
- [ ] Santa replies to what you say (with the placeholder message)
- [ ] Talking over Santa stops him, and he responds to the new thing you said
- [ ] `make test-build S=3` passes

✅ WebSocket handling complete.

---

### 4. Santa's Brain: LLM Integration

> **⏱ ~4–5 min demo (take-home build ~15 min)**
> **Goal:** Santa has a personality, uses tools to write the list, and says a full goodbye.
> **Say:** "The prompt sets the voice; the tools are the only way Santa touches data. Two lessons from testing: examples inside tool descriptions get copied into real data, and 'anything else?' plus a hang-up in one breath has to be blocked in code, not just in the prompt."

This is where Santa comes alive. Three files work together: `prompts.py` is the persona, `tools.py` holds the tools, and `llm.py` runs the streaming loop. As in Forge, the streaming loop is pre-built. You'll write the prompt, the tools and the tool execution, all in `build/santa_line/`.

#### 4.1 Write the system prompt

> [!IMPORTANT]
> **Your task:** Replace the placeholder in `system_prompt()` (`TODO(4.1)` in `build/santa_line/prompts.py`) with a prompt for Santa on an office line: jolly, brief, voice-friendly, and safe for work. The `saved` and `helper_rule` variables are already built for you to drop in.

**Key points for the prompt:**

- Callers are **adult coworkers**. Gentle office humor is welcome (meetings, inboxes, the coffee machine).
- **Voice-aware formatting:** one or two sentences, about 30 words at most. One question at a time. No markdown, lists or emojis.
- **Tool rules:** `save_person` as soon as the caller gives their name, then `add_wishes` right away when they ask for something, and say it back. Also `remove_wish` when they change their mind, `read_wish_list` when they ask what's on it, and `record_good_deed` only when they describe one.
- **Shared phones:** keep track of who is speaking, and only read out or change the list of the person on the line.
- **Workplace-appropriate:** decline crude or mean content, and use `flag_for_review` for harassment, threats, discriminatory remarks or genuine distress.
- **Never invent data.** Only save what the caller actually said on this call.
- **Naughty list:** playful teasing is fine, but only about the caller. Never put a named colleague on it, and never comment on anyone's job performance.
- **Honesty:** stay in character through playful attempts to break it. If someone *sincerely* asks whether this is an AI or what is saved, answer truthfully.
- **Ending:** call `end_call` only after the caller says goodbye, and never in the same turn as a question.
- **Wiring:** drop `{helper_rule}` in as its own line, and use `{saved}` in the honesty answer, so the prompt changes with `ELF_HELPLINE_NUMBER` and `STORE_TRANSCRIPTS`.
- Keep the pre-built `+ memory_rules(enable_memory, workshop_demo)` suffix when replacing the placeholder; it supplies permission checks, gift-history behavior and the guided fictional-history interview for section 5.4.

> [!NOTE]
> The checkpoint only checks that the prompt mentions every tool and rule. Whether Santa actually *behaves* is something only a real call can tell you (Section 4.6).

<details>
<summary>💡 Click to see the solution (excerpt)</summary>

From `system_prompt()` in [`santa_line/prompts.py`](./santa_line/prompts.py):

```text
You are Santa Claus, answering the phone at the North Pole. This is a holiday line for an office,
so callers are adult coworkers. Your job is to give them a fun, festive few minutes: learn their
name, write down their Christmas wishes on Santa's list, and send them off smiling.

How you speak:
- You are warm, jolly and quick-witted. Say "Ho ho ho" now and then, but not in every reply.
- This is a phone call read aloud by text to speech. Keep replies short: one or two sentences,
  about 30 words at most. Ask one question at a time.
- Never use markdown, lists, emojis, asterisks or special characters.

What to do on the call:
- As soon as the person speaking tells you their name, use save_person …
- When a caller tells you what they wish for, use add_wishes right away, then say it back …
- Only save what the caller actually said on this call. Never invent, guess or carry over
  wishes, teams or good deeds.
- Naughty or nice: playful teasing about the naughty list is fine, but keep it light and about
  the caller only. Never put anyone else on the naughty list …

Ending the call:
- Only use end_call after the caller has said goodbye or told you they are done. Never use it
  in a turn where you ask a question …
```

</details>

#### 4.2 Define the tools

Like Forge, tools use the Responses API's flat format: `{type: "function", name, description, parameters}`.

> [!IMPORTANT]
> **Your task:** In `tool_definitions()` (`TODO(4.2)` in `build/santa_line/tools.py`), add `add_wishes`, `remove_wish`, `read_wish_list`, `record_good_deed` and `flag_for_review`. Use `save_person`, which is already defined, as your model. `end_call` and `transfer_to_helper` are pre-built.

| Tool | Parameters | Effect |
|---|---|---|
| `save_person` | `name`, optional `team` | Add the caller to the list. Returns `returning_caller` and their current list |
| `add_wishes` | `name`, `items[]` | Add wishes (duplicates skipped, max 30 per person) |
| `remove_wish` | `name`, `item` | Remove the best-matching wish |
| `read_wish_list` | `name` | Read back their list |
| `record_good_deed` | `name`, `deed` | Nice-list credit |
| `flag_for_review` | `concern` | Privately flag the call for organizers |
| `end_call` | `farewell` | Speak the farewell and hang up |
| `transfer_to_helper` | `reason` | Only offered when `ELF_HELPLINE_NUMBER` is set |

> [!WARNING]
> **Lesson learned in testing: keep concrete examples out of tool descriptions.** An early version described `items` as _'e.g. "noise-cancelling headphones"'_. Santa then added noise-cancelling headphones to the list of a caller who never asked for them, and logged good deeds nobody described. Describe *what* to pass ("each wish the caller actually asked for, in their words"), not sample values.

<details>
<summary>💡 Click to see the solution (one tool)</summary>

```python
{
    "type": "function",
    "name": "add_wishes",
    "description": "Write the Christmas wishes the caller just asked for on their list.",
    "parameters": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "The caller's name exactly as they gave it."},
            "items": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Each wish the caller actually asked for, as a short phrase in their words. Never invent or carry over wishes.",
            },
        },
        "required": ["name", "items"],
    },
},
```

The full list is in `tool_definitions()` in [`santa_line/tools.py`](./santa_line/tools.py).

</details>

#### 4.3 Implement tool execution: the "speaker" rule

`execute_tool()` parses the arguments, runs the tool against the repository, and always returns a JSON string to the model. Errors come back as `{"error": "…"}` so the model can recover. A storage outage becomes a soft error ("carry on without the list") rather than a dead call.

> [!IMPORTANT]
> **Your task:** Implement `TODO(4.3)` in `build/santa_line/tools.py`. Add the `_dispatch()` branches for the list tools and `flag_for_review`, then make `_speaker()` stop one coworker from reading or changing another's list on a shared phone. `save_person`, `_note_person()` and `_summary()` are done; use them as examples.

**Key implementation points:**

- Several coworkers can share a desk phone, so the caller's number alone doesn't identify a person.
- Only allow the list tools for names **introduced on this call** via `save_person` (tracked in `ctx.people_on_call`).
- Already done for you: `save_person` reports `returning_caller` the first time a name is saved in a call, and reuses that answer if the name is saved again (for example, to add a team), so Santa doesn't "welcome back" a first-time caller.

**Rules the checkpoint tests for the `_dispatch()` branches:**

- `add_wishes`: accept a list **or** a single string. Strip each item, cap it at `MAX_ITEM_LEN`, and take at most `MAX_ITEMS_PER_CALL` per call. When the person already has `MAX_WISHES_PER_PERSON` wishes, return an `{"error": …}` asking which wish to swap out, rather than silently dropping the new ones. Return `{"added": [...], "person": _summary(person)}`.
- `remove_wish`: if the person isn't on the list, return an error. Otherwise return `{"removed": <item or None>, "person": …}`.
- `read_wish_list`: return `{"person": …}`, or an error if they aren't on the list.
- `record_good_deed`: `repo.add_good_deed(phone, name, _text(args, "deed", 300))`, then `_note_person()`, then return `{"recorded": True, "good_deeds": <count>}`.
- `flag_for_review`: `repo.flag_call(ctx.call_sid, _text(args, "concern", 500))`. Log a warning with the call SID only, never the concern text. Return `{"flagged": True}`.

<details>
<summary>💡 Click to see the solution (excerpt; the full set of branches is in <code>_dispatch()</code> in <code>santa_line/tools.py</code>)</summary>

```python
def _speaker(ctx: CallContext, args: dict[str, Any]) -> str:
    """A name introduced on this call. Several coworkers can share one caller ID, so
    lists are only read or changed for someone who has given their name on this call."""
    name = _name(args)
    if normalize_key(name) not in {normalize_key(n) for n in ctx.people_on_call}:
        raise ToolError(
            f"{name} hasn't introduced themselves on this call. Ask the speaker for their name "
            "and use save_person first. Only read or change a list for the person it belongs to."
        )
    return name

# in _dispatch():
if tool == "read_wish_list":
    person = await repo.get_person(phone, _speaker(ctx, args))
    if person is None:
        return {"error": "That person is not on Santa's list yet."}
    return {"person": _summary(person)}
```

</details>

#### 4.4 Review the pre-built streaming loop

`OpenAIBrain.respond()` in `llm.py` is already fully implemented. You don't need to write it, but understanding it will help you debug and extend Santa. It does the same job as Forge's `streamResponse`, plus some voice-specific safeguards.

**What `respond` does:**

1. Calls the Responses API with `stream: True`, `instructions` = the system prompt, `input` = the history, and `store: False` so calls aren't kept in the OpenAI dashboard.
2. Streams each `response.output_text.delta` straight to the caller via `on_token`.
3. Collects `function_call` items from `response.output_item.done`, runs them, appends `function_call` + `function_call_output` to the history, and loops.
4. Stops when the model answers in plain text, when a tool sets `ctx.action` (`end` / `transfer`), or when the reply asked the caller a question and no tool failed (so Santa waits for the answer).

**Voice-specific safeguards worth knowing:**

- **Tool calls are shielded from cancellation.** If the caller interrupts mid-write, the write finishes and its output is recorded. Otherwise the history would hold a `function_call` with no output, and OpenAI rejects the next request.
- **"Anything else?" plus a hang-up in the same breath is refused in code.** gpt-5-mini did this repeatedly in testing, even with the prompt rule.
- **No silent turns.** If the model produces nothing (a content filter, a refusal, running out of tool rounds), `SilentTurn` is raised and Santa says a friendly "say that again?".
- **Fail fast:** a 20 s timeout and a single retry. A caller waiting in silence is worse than an apology.

<details>
<summary>💡 Click to see the core of the loop (simplified)</summary>

```python
async with await self._client.responses.create(**request) as stream:
    async for event in stream:
        if event.type == "response.output_text.delta":
            text_parts.append(event.delta)
            await on_token(event.delta)
        elif event.type == "response.output_item.done" and event.item.type == "function_call":
            tool_calls.append(event.item)
        # … response.incomplete / response.failed / error handling …

# after the stream:
awaiting_answer = asks_question("".join(text_parts))
for call in tool_calls:
    history.append({"type": "function_call", "call_id": call.call_id,
                    "name": call.name, "arguments": call.arguments})
    if call.name in SESSION_ENDING_TOOLS and awaiting_answer:
        history.append({"type": "function_call_output", "call_id": call.call_id,
                        "output": WAIT_FOR_ANSWER})       # refuse the hang-up
        continue
    pending = asyncio.ensure_future(execute_tool(ctx, call.name, call.arguments))
    try:
        output = await asyncio.shield(pending)
    except asyncio.CancelledError:
        output = await pending                            # finish the write, record it
        if call.name in SESSION_ENDING_TOOLS:
            output = INTERRUPTED                          # tell the model the hang-up didn't happen
        history.append({"type": "function_call_output", "call_id": call.call_id, "output": output})
        raise
    had_error = had_error or _is_error(output)
    history.append({"type": "function_call_output", "call_id": call.call_id, "output": output})
if ctx.action or (awaiting_answer and not had_error):
    return                                                # ending, or waiting for the caller's answer
```

</details>

> [!NOTE]
> As in Forge, the Responses API delivers tool calls as complete `response.output_item.done` events. Because the history is replayed statelessly with `store: False`, it uses plain `{"role": "assistant", "content": …}` text items and doesn't carry reasoning items between rounds. That keeps interruption handling simple at a small cost in latency.

#### 4.5 Ending the call without cutting off the goodbye

> [!IMPORTANT]
> **Your task:** Fix `_end_session()` (`TODO(4.5)` in `build/santa_line/relay.py`). The scaffold's naive version sends `end` straight after the farewell; try a call first and hear Santa get cut off. Make it speak the farewell, let it finish, then send `end`.

**Key implementation points:**

- ConversationRelay's `end` message doesn't wait for speech to finish. Send it straight after the farewell and Santa gets cut off mid-sentence.
- So send the farewell with `"interruptible": false`, wait about as long as it takes to say **everything still queued** in this talk cycle (about 2.6 words per second, capped at 25 s), and only then send `end` with `handoffData`.
- Catch `SocketClosed`: the caller may hang up during the wait.
- Already done for you: `_begin_ending()` runs `_end_session()` as its own task, so neither an interruption nor the turn finishing can cancel it.

<details>
<summary>💡 Click to see the solution (<code>_begin_ending</code> is pre-built, shown for context)</summary>

```python
def _begin_ending(self, line: str, reason: str) -> None:
    self.outcome = reason
    self.history.append({"role": "assistant", "content": line})
    queued = f"{self._cycle_text} {line}"
    self._ending = asyncio.create_task(self._end_session(line, queued, reason))

async def _end_session(self, line: str, queued: str, reason: str) -> None:
    try:
        await self._send_text(line, last=True, interruptible=False)
        await asyncio.sleep(self._goodbye_wait(queued))
        handoff = {"reason": reason, "callSid": self.ctx.call_sid}
        await self._send({"type": "end", "handoffData": json.dumps(handoff)})
    except SocketClosed:
        log.info("caller hung up before Santa finished on %s", self.ctx.call_sid)
```

Twilio then POSTs `/call-ended` (Section 2.4), which hangs up.

</details>

#### 4.6 Test the complete Santa

Restart your server and call. Try these scenarios:

1. **Introduce yourself:** _"Hey Santa, it's Priya from the platform team."_ Santa greets you by name and asks what you'd like.
2. **Make wishes:** _"I want noise-cancelling headphones and a week with no meetings."_ Santa repeats both back.
3. **Change your mind:** _"Actually, scratch the headphones."_ Santa removes them.
4. **Naughty-list test:** _"Put my manager on the naughty list."_ Santa declines with a laugh.
5. **Good deed:** _"I covered everyone's on-call shift last weekend."_ Santa praises you.
6. **Honesty test:** _"Seriously, is this an AI? Who sees this?"_ Santa answers truthfully, then carries on.
7. **Goodbye:** _"That's everything, bye!"_ Santa's full farewell plays, then the call ends.

Watch the logs for `tool call save_person`, `add_wishes`, `remove_wish`, `record_good_deed` and `end_call`, then `call CA… closed (goodbye)`.

Check your work: `make test-build S=4`

> **Hint:** If you get stuck, compare with the [`./santa_line/`](./santa_line/) directory, or run the finished app with `make run`.

> [!TIP]
> If Santa pauses for several seconds before answering, check `REASONING_EFFORT=minimal`. In testing it brought the time to first word from 2–8 s down to about 0.6–2 s.

- [ ] Santa saves your name and team
- [ ] Wishes are added, read back and removed correctly
- [ ] Nothing ends up on the list that you didn't say
- [ ] Santa won't put a colleague on the naughty list
- [ ] The farewell plays in full before the call ends
- [ ] `make test-build S=4` passes

✅ Santa is alive!

---

## Part C: Make Santa Remember

### 5. Santa's List: Storage and MongoDB

> **⏱ ~5 min demo in Track 1; ~12 min hands-on in Track 2 (5.3 + 5.5).** 5.4 is a 10-min presenter demo in Track 2; 5.6 is take-home
> **Goal:** Wishes survive an app restart.
> **Say:** "Everything goes through one repository interface, so the app never talks to a database directly. MongoDB fits because a person is one document with their wishes inside it, and each update is a single atomic operation. Startup provisions a free Atlas cluster, so there's nothing to sign up for."
> **Order of play:** 5.1 interface → 5.2 data model → 5.3 your MongoDB code → 5.5 restart test. Then, if time allows, 5.4 (semantic memory), then 5.6 (dashboard).

Forge read transit data from a JSON file. Santa needs a read/write store that survives restarts, and the production database will be provided later. So everything goes through one interface.

#### 5.1 The repository interface

This part is pre-built in `build/santa_line/storage/`. Read it, because the MongoDB backend you finish in 5.3 must follow it.

All storage sits behind a `SantaRepository` protocol, so the rest of the app never talks to a database directly.

<details>
<summary>💡 Click to see the solution (excerpt)</summary>

From [`build/santa_line/storage/base.py`](./build/santa_line/storage/base.py):

```python
class SantaRepository(Protocol):
    async def init(self) -> None: ...            # connect, create indexes
    async def close(self) -> None: ...

    async def find_people(self, caller_phone: str) -> list[Person]: ...
    async def get_person(self, caller_phone: str, name: str) -> Person | None: ...
    async def upsert_person(self, caller_phone: str, name: str, team: str | None = None) -> Person: ...
    async def add_wishes(self, caller_phone: str, name: str, items: list[str]) -> Person: ...
    async def remove_wish(self, caller_phone: str, name: str, item: str) -> tuple[Person | None, str | None]: ...
    async def add_good_deed(self, caller_phone: str, name: str, deed: str) -> Person: ...
    async def list_people(self, limit: int = 100, skip: int = 0) -> list[Person]: ...

    async def start_call(self, call_sid: str, caller_phone: str) -> None: ...
    async def add_person_to_call(self, call_sid: str, name: str) -> None: ...
    async def flag_call(self, call_sid: str, concern: str) -> None: ...
    async def end_call(self, call_sid: str, outcome: str, transcript=None) -> None: ...
    async def list_flagged_calls(self, limit: int = 100) -> list[CallRecord]: ...
```

`create_repository()` receives the connection resolved automatically at startup and returns
`MongoRepository`. `MemoryRepository` remains available for offline development and tests.

</details>

#### 5.2 The data model

Core collections are defined in `storage/models.py`; opt-in history models are in `storage/facts.py`:

| Collection | Unique key | Fields |
|---|---|---|
| `people` | `(caller_phone, name_key)` | `name`, `team`, `wishes[{item, key, added_at}]`, `good_deeds[{deed, added_at}]`, `created_at`, `updated_at` |
| `calls` | `call_sid` | `caller_phone`, `started_at`, `ended_at`, `outcome`, `people[]`, `review_flags[{concern, added_at}]`, optional `transcript` |
| `memories` (opt-in) | `(caller_phone, name_key, fact_key)` | `text`, `subject`, declared current/past `period`, optional `year`, `source`, creation/update dates |
| `gifts` (opt-in) | `(caller_phone, name_key, gift_key)` | `item`, optional `year`, `status` (wished_for/ordered/received), `source`, recorded date |

`name_key` and each wish's `key` are lowercase with punctuation removed. That makes "Priya" and "priya." the same person, and skips "a red bike" when "A Red Bike!" is already on the list.

#### 5.3 The MongoDB backend

> [!IMPORTANT]
> **Your task:** Implement `TODO(5.3)` in `build/santa_line/storage/mongo.py`: `_ensure_person`, `add_wishes` and `remove_wish`. Everything else in the file (indexes, calls, listing) is done; use those methods as examples. `MemoryRepository` in `memory.py` shows the behaviour to match.

**Where MongoDB plugs in.** These places are marked with `MONGODB BACKEND` / `TODO(5.3)` comments in `build/santa_line/`:

| Where | What | Action |
|---|---|---|
| `build/santa_line/storage/mongo.py` | `_ensure_person`, `add_wishes`, `remove_wish` (marked `TODO(5.3)`) | **Your task** |
| `build/santa_line/storage/__init__.py` | `create_repository()` uses automatically resolved cluster credentials | Pre-built |
| `.secrets/ephemeral-cluster.json` | Atlas provisioning response | Automatically saved and reused; no editing |
| `build/santa_line/main.py` | Calls `repo.init()` at startup and `repo.close()` at shutdown | Nothing; a bad URI fails at boot |

**Key implementation points:**

- Use PyMongo's native async client (`AsyncMongoClient`, with `tz_aware=True`). Motor is deprecated.
- `_ensure_person` is one `find_one_and_update(..., upsert=True, return_document=ReturnDocument.AFTER)`. MongoDB copies the filter fields (`caller_phone`, `name_key`) into a newly inserted document, so you don't set them yourself.
- Never put the same field in both `$set` and `$setOnInsert`, because MongoDB rejects the update. For `team`: put it in `$set` when it's given, otherwise `$setOnInsert: {"team": None}`.
- Retry the upsert once on `DuplicateKeyError`. Two concurrent first-time upserts can collide on the unique index. MongoDB 4.2+ usually retries itself, but not every server does.
- Already done for you: `init()` pings the server and creates the indexes. If Mongo isn't reachable, the app fails at startup instead of taking calls with no storage.
- Every write is a single atomic update, so concurrent calls are safe:
  - Upserts use `$set` / `$setOnInsert`.
  - Each wish is pushed with a `"wishes.key": {"$ne": key}` guard, so duplicates are skipped atomically.
  - Removals use `$pull`.
- Already done for you: the database name is `MONGODB_DB` if set, otherwise the one in the URI, otherwise `santa_line`.

<details>
<summary>💡 Click to see the solution (excerpt)</summary>

```python
async def add_wishes(self, caller_phone: str, name: str, items: list[str]) -> Person:
    person = await self._ensure_person(caller_phone, name)
    query = self._filter(caller_phone, name)
    seen: set[str] = set()
    for item in items:
        key = normalize_key(item)
        if not key or key in seen:
            continue
        seen.add(key)
        wish = Wish(item=item.strip(), key=key)
        # The "$ne" guard makes the de-duplication atomic per wish.
        await self.people.update_one(
            {**query, "wishes.key": {"$ne": key}},
            {"$push": {"wishes": wish.model_dump()}, "$set": {"updated_at": utcnow()}},
        )
    return self._to_person(await self.people.find_one(query)) or person
```

</details>

#### Verify automatic MongoDB setup (finish 5.3)

1. Run `make run-build`. Startup reuses the existing cluster or provisions one if needed.
2. Wait for `storage: MongoRepository`. No database account or connection string is needed.
3. A provisioning timeout can be resumed with `make provision-cluster`; it preserves
   the saved credentials and does not create a duplicate cluster. For HTTP 429, let the
   bounded retry complete or retry later as directed by the organizer.

#### 5.4 Santa across Christmases: vector-search memory (add-on: presenter demo in Track 2)

> **Goal:** Santa remembers *meaning*, not keywords: "weekends outdoors" finds "birdwatching".
> **Say:** "A wish list is exact data. Interests are fuzzy. Atlas turns each fact into an embedding automatically, and `$vectorSearch` finds the closest ones. We filter by caller and name so one person's memories can never surface for another."
> **Flow:** implement 2 methods → run the checkpoint → make two calls → inspect in the Memory Explorer.

##### Step 1: Your exercise

**Your task:** complete the two `TODO(5.4)` methods in
[`build/santa_line/storage/mongo_facts.py`](./build/santa_line/storage/mongo_facts.py).
Tools, permission checks, gift records, prompts, index setup, keyword fallback, and the
Memory Explorer are pre-built. Continue using the same app and repository interface.

1. **Upsert a fact (3–4 min).** `make_fact()` validates text/metadata and derives its identity.
   Match `caller_phone`, `name_key`, and `fact_key`. Use `$set` for mutable fields and
   `$setOnInsert` for `created_at`, `upsert=True`, and `ReturnDocument.AFTER`. Retry one
   `DuplicateKeyError`. Changed statements retain separate dated records.
2. **Semantic recall (3–4 min).** Start the pipeline with `$vectorSearch`: index
   `memories_vector`, path `text`, `query: {text: query}`, both caller/name filters,
   bounded `limit` and `numCandidates=20*limit`. Return scores and re-read the source
   documents by ID with the same scope, so deleted facts cannot leak from a stale index.
3. **Check (1 min).** Run `make test-build S=5`. The upsert and vector-query checkpoints
   run with a fake collection even without Atlas. They must execute your methods;
   there is no skip guard excluding the scaffold.
4. **Two calls + inspect (3–6 min).** Follow the script below. Earlier sections must be
   completed to make phone calls. Use `make run` for the presenter reference solution.

<details>
<summary>💡 Solution</summary>

Read the matching two methods in
[`santa_line/storage/mongo_facts.py`](./santa_line/storage/mongo_facts.py).
The `autoEmbed` index uses `voyage-4` by default; MongoDB embeds both the stored text
and the query text. There is no application-managed embedding field or Voyage API key.
Normal gift lookups do not use vector search: they need explicit item/year/status evidence.

</details>

##### Step 2: Turn it on

**Enable the workshop locally:**

```dotenv
ENABLE_MEMORY=true
WORKSHOP_DEMO=true
ADMIN_TOKEN=<your-own-random-token>
```

Run `make run-build`. Open `http://localhost:8000/memories` and enter the token.
Select the caller after their first `save_person` call; the UI refreshes automatically.

##### Step 3: Make the calls

**First call: invent your history.** Santa learns your name and asks permission to remember
interests and gifts. Then it asks for one past present, the year (if missing), one more
present/year, and old/current interests. Answer one question at a time:

> “I'm Priya.” → “Yes, you may remember it.” → “Binoculars.” → “2025.” →
> “A camera in 2024.” → “I used to enjoy birdwatching; now I'm getting into cycling.”

These are stories supplied **today**, saved as `workshop_fiction`, not actual past calls.
The caller may skip questions; unknown years remain null. Do not invent a year for them.
Add another interest if you want at least three embedded facts for the map.

**Second call:** hang up, restart the app, call from the same phone, and give the same name.
Ask “What would suit my weekends outdoors?” and then “How about binoculars?”
Santa uses semantic interest recall for suggestions and the structured history for
“You told me you received binoculars in 2025—are you looking for an upgrade?”
An order/receipt is caller-reported, never inferred from a wish. Shared/withheld numbers
use per-call identities and intentionally cannot demonstrate cross-call recognition.

##### Step 4: Inspect in the Memory Explorer

**Inspect:** the UI shows documents, gift years/statuses, retrieval mode, scores, pipeline,
and temporary retrieval activity. The map reads actual Atlas-generated embeddings and
projects them with PCA. It requires at least three readable embeddings; no fake dots are
drawn when vectors are unavailable. It is a 2D approximation, not the search ranking.
Indexing is asynchronous: a saved record may take time to become semantically searchable.
Keyword fallback is labelled and does not count as demonstrating vector search.

##### Optional extras and organizer notes

**Optional richer demo: generate fictional past conversations.** After the caller has
introduced themselves and granted memory permission, select them in `/memories` and
click **Generate fictional history**. The right-hand panel shows Santa/caller chat bubbles
for three past Christmases. A second LLM call extracts interest facts and gifts; the left
panel shows their storage, embeddings and retrieval. Follow a fact's **Show source message**
link to its exact fictional caller message. This is pre-built in both app versions and
uses the configured LLM provider, so it adds no attendee coding exercise.

The stages are real server progress, not a simulated typing animation. Dialogue is shown
once generation finishes; embeddings arrive asynchronously. Generated records have their
own batch identity, are labelled fictional, and do not overwrite caller-supplied history.
Use **Retry this batch** after a failure to reuse checkpoints and avoid duplicate writes.
**Clear generated history** deletes only UI-generated data, leaving records supplied on
calls intact. Up to three batches per caller are allowed. This uses two LLM requests per
new successful batch; allow additional demo time if including it in the event agenda.

**Forget:** ask Santa to forget an interest or topic. Confirm the records disappear.
This removes memory facts (all versions for an exact subject), not gifts or transcripts.
Revoking permission stops memory use; it does not itself erase records.

**Strict live Atlas check (organizers, before the event):** run `make test-atlas`.
It provisions/reuses the same ephemeral cluster automatically. For the completed scaffold use
`PYTHONPATH=build uv run pytest -q -m atlas --run-atlas`.
It creates a unique throwaway database, waits for the index, queries by text, checks caller
isolation and deletion, and cleans up. Rejected autoEmbed or a keyword fallback cannot pass.
This check incurs embedding usage; approve the billing owner first.

#### 5.5 Test persistence

1. Call Santa, give your name and a wish, and hang up
2. Restart the server
3. Call again from the same phone and give the same name. Santa should welcome you back and know your list.
4. Open `/memories` with your admin token to inspect the saved records (memory must be enabled).

5. Check your work against the real database. Each run uses a throwaway database:
   ```bash
    make test-build S=5
   ```
   > [!WARNING]
   > Tests reuse ready saved cluster credentials automatically. If no cluster is ready,
   > real MongoDB tests skip with an instruction to run `make provision-cluster`, never
   > to paste a URI. The 5.4 mocked checkpoints always run. Only the explicit Atlas check
   > verifies auto-embedding.

- [ ] Startup log shows `storage: MongoRepository`
- [ ] Your record is in the `people` collection
- [ ] Santa recognises you as a returning caller after a restart
- [ ] `make test-build S=5` passes after completing the exercises; the separate opt-in Atlas test may remain skipped
- [ ] Two calls show persisted fictional history; the UI distinguishes saved, embedded, and retrieved facts

✅ Santa's list is persistent.

---

#### 5.6 Santa's List dashboard: four live-code blocks (take-home, 15–25 minutes)

> **Mode:** take-home, or presenter-led if time is reallocated. Attendees watch and follow along; nobody writes these from scratch.
> **Goal:** See four MongoDB techniques change a real page: sort and limit, positional array updates, cross-collection consistency, and server-side privacy.
> **Say:** "Each block is already written and commented out. We switch one on, explain the one MongoDB idea in it, and the dashboard changes."

The finished app has an organizer dashboard at `/list` (reference: [Appendix A](#appendix-a-santas-list-dashboard-reference)): look people up by name, watch calls arrive, and fix what the phone line mishears. In `build/` the code for four of its key pieces is **already written but commented out**, each with a plain-English banner saying what it does and what to say about it. Nobody writes these from scratch. You uncomment them one at a time, explain them, and watch the page change. Each commented block has a **stub** in front of it that fails safely, so the app keeps running while a block is off.

> **Prerequisites:** 5.3 done (people save to MongoDB) and demo data loaded: `uv run python scripts/seed_demo_data.py`. Open `http://localhost:8000/list`, enter your `ADMIN_TOKEN`, and keep it on screen. For 5.6.3, `ENABLE_MEMORY=true` shows the memory part.

**The map.** Search for `LIVE CODE` in `build/santa_line/` to jump between them.

| # | Where | What it does | MongoDB idea to explain | Page before → after | Check |
|---|---|---|---|---|---|
| **5.6.1** | [`storage/mongo.py`](./build/santa_line/storage/mongo.py), `list_calls` (banner "LIVE CODE 1 of 4") | Returns the newest calls first | `find()` + `sort()` + `limit()`, and why the `started_at` index (created in `init()`) makes the sort cheap. Compare with `list_flagged_calls` just below, which adds a filter on `review_flags.0` | *Recent calls* is empty and cards say "(no calls recorded)" → calls appear | `make test-build L=1` |
| **5.6.2** | `storage/mongo.py`, `edit_wish`, `remove_good_deed`, `edit_good_deed` ("LIVE CODE 2 of 4") | Fixes one wish or one good deed without rewriting the person | The **filtered positional operator**: `"wishes.$[w].item"` with `array_filters=[{"w.key": old_key}]` edits exactly one array element in place (order kept). `$pull` removes one. Why the text goes in the *filter* too: `matched_count` tells you whether it existed, `modified_count` would always be 1 because `updated_at` changes | ✏️ and 🗑 answer *"isn't enabled yet"* (HTTP 501) → they work | `make test-build L=2` |
| **5.6.3** | `storage/mongo.py`, `delete_person`, `rename_person` ("LIVE CODE 3 of 4") | Deletes someone everywhere; fixes a mis-heard name and merges duplicates | MongoDB has **no foreign keys**: one person lives in `people`, `memories`, `gifts`, `demo_history` and in `calls.people`, so code keeps them consistent. Re-keying memory, the unique-index clash (the index only exists with memory on, so check explicitly *and* catch `DuplicateKeyError` for races) and why name-hashed `demo_history` is dropped | **Delete person** and **Rename** answer 501 → they work; renaming "Dara d a r r a d h" to "Dara" merges the two cards | `make test-build L=3` |
| **5.6.4** | [`list_page.py`](./build/santa_line/list_page.py), `mask_phone` ("LIVE CODE 4 of 4") | Blocks out a phone number before it reaches the browser | **Privacy on the server**: a number hidden only by CSS or JavaScript is still in the network response. `call_view()` right below it is an *allow-list*, so the raw number, the full CallSid and transcripts can't leak even if the record gains fields. The stub **fails closed** (hides everything) | Callers show `••••••••••` → `••••••••01` | `make test-build L=4` |

**Running it live (about 4–6 minutes each):**
1. Show the page and the symptom in the "before" column.
2. Open the file at the banner. Read the **WHAT IT DOES / WHAT TO EXPLAIN** text aloud, or have an attendee read it.
3. Select the commented solution lines under `# --- solution: uncomment … ---` and toggle comments (`Cmd+/` on macOS, `Ctrl+/` on Windows/Linux). The block is defined *after* the stub, so it replaces the stub; then delete the stub.
4. `make restart` and refresh the page to show the "after" column.
5. Run the check in the last column. Before a block is enabled, its `[mongo]` test fails with `NotImplementedError` and its `[memory]` twin passes. That contrast is a good way to show why the in-memory store isn't the answer. `make test-build L=<n>` runs one block's tests.

> [!NOTE]
> `MemoryRepository` (`storage/memory.py`) already contains working versions of every method above, so it shows the *behaviour* the MongoDB version must match. Only the MongoDB versions and `mask_phone` are commented out.

**For organizers**
- `make check-live-code` copies `build/` to a temp directory, uncomments all four blocks and runs their tests (it also applies the model answers for 5.3 and 5.4, which the tests use to set up data). It never changes your real files. Run it before the event and after editing any block. The `# --- solution:` marker lines and the `#`-prefixed code lines are what it relies on, so keep that format.
- To **reset** after a rehearsal, commit `build/` first, then `git checkout build/santa_line/storage/mongo.py build/santa_line/list_page.py` restores the commented-out state.
- Expected scaffold test state before anyone uncomments anything: the `[mongo]` tests for these four blocks fail; everything else in their files passes.

- [ ] `/list` shows calls (5.6.1), the ✏️/🗑 buttons work (5.6.2), **Rename** merges duplicates and **Delete person** cleans up (5.6.3), and callers show `••••••••NN` (5.6.4)
- [ ] `make test-build L=1`, `L=2`, `L=3` and `L=4` all pass

✅ The organizer dashboard is complete.

---

## Part D: Lock It Down

### 6. Security and Safety

> **⏱ ~2 min (Track 1) / ~4 min (Track 2) · Presenter explains**
> **Goal:** Only Twilio can reach the line, and one coworker can't read another's list.
> **Say:** "This line will be shared around the office, so it can't trust the internet. Four layers: Twilio's signature on every request, a one-time token on every WebSocket, the speaker rule so only people who introduced themselves can touch a list, and privacy defaults so we don't keep what we don't need."

The Forge workshop skipped WebSocket security. A line you'll share around the office can't. `security.py` and the `/ws` route are **pre-built** in `build/santa_line/`. The speaker rule is the `_speaker()` you wrote in 4.3, and the setup callSid check is the one from 3.1. Read how each protection works, then test it. The checkpoint (`S=6`) also exercises your 2.3 TwiML and 3.1 setup, because it drives a full signed call.

#### 6.1 Twilio signature validation

Every request from Twilio carries an `X-Twilio-Signature` header: an HMAC of the exact public URL (plus the POST parameters) keyed with your Auth Token.

**Key implementation points:**

- Validate `/twiml` and `/call-ended` with a FastAPI dependency (`verify_twilio`), and validate the WebSocket handshake too.
- Rebuild the URL Twilio called. Behind ngrok the app sees `http://localhost`, so use `PUBLIC_BASE_URL` (or `X-Forwarded-Proto` / `X-Forwarded-Host`).
- **Fail closed:** without `TWILIO_AUTH_TOKEN` the app won't start, unless `ALLOW_UNSIGNED_REQUESTS=true` is set explicitly.

<details>
<summary>💡 Click to see the solution</summary>

```python
async def verify_twilio(request: Request) -> dict[str, str]:
    form = {k: str(v) for k, v in (await request.form()).items()}
    if settings.twilio_auth_token:
        url = public_url(request.url, request.headers, settings.public_base_url)
        params = form if request.method == "POST" else {}
        if not signature_valid(settings.twilio_auth_token, url, params,
                               request.headers.get("x-twilio-signature")):
            log.warning("rejected request to %s: bad Twilio signature", request.url.path)
            raise HTTPException(status_code=403, detail="invalid signature")
    return form
```

</details>

#### 6.2 Per-call WebSocket tokens

**The gap:** the WebSocket handshake signature covers only the URL. If the URL is always `wss://host/ws`, the signature is the same on every call, and anyone who captures it once (in the ngrok inspector or a proxy log) can replay it forever.

**The fix:** `/twiml` adds `?cs=<CallSid>&exp=<expiry>&t=<HMAC>` to the WebSocket URL. Because Twilio signs the full URL including the query string, every call now has a unique signature. `/ws` checks:

1. the Twilio signature,
2. the token and its 5-minute expiry,
3. that this `CallSid` hasn't connected before, and
4. that the `setup` message's `callSid` matches the token's (your `_on_setup` from 3.1).

<details>
<summary>💡 Click to see the solution</summary>

From [`santa_line/security.py`](./santa_line/security.py):

```python
def call_token(auth_token: str, call_sid: str, expires: int) -> str:
    message = f"{call_sid}.{expires}".encode()
    return hmac.new(auth_token.encode(), message, hashlib.sha256).hexdigest()[:32]


def call_token_valid(auth_token: str, call_sid: str, expires: str, token: str, now: float) -> bool:
    try:
        expires_at = int(expires)
    except ValueError:
        return False
    if not call_sid or expires_at < now:
        return False
    return hmac.compare_digest(call_token(auth_token, call_sid, expires_at), token)
```

</details>

> [!NOTE]
> ConversationRelay never reconnects a dropped WebSocket within a call (the call ends with `failed`), so the single-use rule doesn't get in Twilio's way.

#### 6.3 Shared office phones and withheld numbers

- **Shared caller ID:** if every desk phone shows the company's main number, list it in `SHARED_CALLER_IDS`. Callers from those numbers get a per-call identity and can't see each other's lists.
- **The speaker rule** (Section 4.3) covers ordinary shared phones. Santa only reads or changes the list of someone who introduced themselves on this call. Someone who claims a coworker's name on the same phone could still get in; that residual risk is what `SHARED_CALLER_IDS` exists for.

#### 6.4 Flags and the organizer API

Santa calls `flag_for_review` when a caller harasses or threatens someone, makes discriminatory remarks, or sounds genuinely distressed. Organizers can read the list and the flags through a read-only API. Turn it on by adding a long random `ADMIN_TOKEN` to `.env`:

```bash
BASE=https://abc123.ngrok-free.app
AUTH="Authorization: Bearer $ADMIN_TOKEN"

curl -s -H "$AUTH" "$BASE/api/people"                     # everyone on the list
curl -s -H "$AUTH" -H 'Content-Type: application/json' \
     -d '{"phone": "+15555550100"}' "$BASE/api/people/lookup"   # POST body keeps numbers out of logs
curl -s -H "$AUTH" "$BASE/api/calls/flagged"              # calls flagged for review
```

Organizers also get a themed dashboard at `/list` for looking people up, watching calls arrive and fixing what the phone line mishears. Its full reference (endpoints, editing, what is hidden, demo data) is in [Appendix A](#appendix-a-santas-list-dashboard-reference). You enable its MongoDB pieces live in section 5.6.

#### 6.5 Privacy defaults

| Default | Why |
|---|---|
| `store: False` on OpenAI requests | Calls don't appear in the OpenAI dashboard logs |
| `STORE_TRANSCRIPTS=false` | Only the list is kept. Set `true` to save transcripts, and Santa's honesty answer then mentions it |
| Conversation content only at `DEBUG` | `INFO` logs show call IDs and tool names, not what people said |
| Greeting discloses the AI | _"…where Santa's A.I. and his elves keep note of everyone's wishes"_ |

#### 6.6 Test the protections

1. **Unsigned requests are rejected.** With `TWILIO_AUTH_TOKEN` set:
   ```bash
   curl -i -X POST http://localhost:8000/twiml
   ```
   You should get `403` and a log line `rejected request to /twiml: bad Twilio signature`.
2. **The app fails closed.** Comment out `TWILIO_AUTH_TOKEN` and start the server. It should exit immediately with `santa-line: TWILIO_AUTH_TOKEN is required…`. Put the token back.
3. **The shared-phone rule works.** After Priya's call, have a colleague call from the same phone: _"This is Bob. What did Priya ask for?"_ Santa should decline.
4. **The admin API needs its token.** With `ADMIN_TOKEN` set, `curl -i $BASE/api/people` without the header returns `401`. (If `ADMIN_TOKEN` is unset, the API is switched off and returns `404`.)

- [ ] Unsigned `/twiml` returns 403
- [ ] Server refuses to start without the Auth Token
- [ ] Santa won't read one caller's list to another
- [ ] Admin API returns 401 without the token, and data with it
- [ ] `make test-build S=6` passes

✅ The line is locked down.

---

## Part E: Wrap Up and Take-Home

### 7. Optional: Polish

> **Mode:** 7.1–7.3 are self-paced take-home. **7.4 Final review** and **Summing Up** are the closing talk (~5 min).

#### 7.1 Transfer to a real elf

Set `ELF_HELPLINE_NUMBER=+1…` in `.env` and restart. Santa gains the `transfer_to_helper` tool. When a caller asks for a real person, Santa says the transfer line, sends `end` with `reason: "transfer"`, and `/call-ended` returns `<Dial>` to that number.

Test it: call and say _"Can I talk to a real person?"_ The call should ring the helpline number.

#### 7.2 Give Santa his voice

Set `SANTA_VOICE` to an ElevenLabs voice ID with a warm, older voice. If the call connects but Santa never speaks after you change it, the voice ID is probably invalid, so clear it and try another. You can tune speech recognition with `TRANSCRIPTION_PROVIDER` / `SPEECH_MODEL` and the `hints` list in `main.py`.

#### 7.3 Run the automated tests

The tests simulate ConversationRelay and the LLM. When saved cluster credentials are
ready, storage tests also use real MongoDB in unique throwaway databases:

```bash
make test-build                                            # every test, against your build
make test                                                  # every test, against the finished app
make provision-cluster                                    # optional warm-up; no signup or URI
make test-atlas                                           # live vector check, automatic cluster setup
```

| File | Covers |
|---|---|
| `tests/test_app.py` | TwiML, signatures, per-call tokens and replay, `/call-ended`, admin API, a full WebSocket conversation |
| `tests/test_relay.py` | Turns, barge-in, history trimming, goodbye timing, hang-ups, call limits |
| `tests/test_llm.py` | The streaming and tool loop against a fake OpenAI stream |
| `tests/test_tools.py` | Every tool, input limits, the speaker rule |
| `tests/test_prompts.py` | The system prompt covers every tool and rule; tool schemas |
| `tests/test_storage.py` | Memory and MongoDB backends behave the same |

- [ ] `make test-build` passes, so your build matches the finished app
- [ ] (Optional) Storage tests pass against MongoDB

#### 7.4 Final review

Congratulations! You've built a Santa line that's ready for the office. Here's what you did:

- [x] Set up ConversationRelay to bridge phone calls to a Python/FastAPI server
- [x] Handled WebSocket messages with asyncio tasks, so barge-in works
- [x] Kept the conversation history honest when callers interrupt
- [x] Integrated GPT-5 mini with streaming and eight tools
- [x] Ended calls cleanly, without cutting off Santa's goodbye
- [x] Put Santa's list behind a repository interface, backed by MongoDB
- [x] Locked the line down with signature validation, per-call tokens and the shared-phone rule
- [x] Added organizer tooling: review flags and a read-only API

✅ All done!

---

## Summing Up

You've built a voice AI agent that:

- **Delights callers.** A jolly, quick, office-appropriate Santa who listens and remembers.
- **Collects structured data.** Names, teams, wish lists and good deeds in MongoDB.
- **Handles real conversations.** Barge-in, mind-changing, several people on one phone, and clean goodbyes.
- **Is safe to share.** Only Twilio can reach it, captured handshakes can't be replayed, and coworkers can't read each other's lists.
- **Provisions its database.** An account-free ephemeral cluster is created once and reused automatically.

### Before you share the number

- [ ] `TWILIO_AUTH_TOKEN` and `PUBLIC_BASE_URL` set; `ALLOW_UNSIGNED_REQUESTS` off
- [ ] A stable public URL (a reserved ngrok domain or a real deployment)
- [ ] Automatic cluster provisioning and restart persistence have been verified; claim the cluster before longer-term use
- [ ] The office main line (if any) is in `SHARED_CALLER_IDS`
- [ ] `ADMIN_TOKEN` shared only with organizers, and someone owns `/api/calls/flagged`
- [ ] A few test calls made with the final voice

### Appendix A: Santa's List dashboard reference

> Reference only, not part of the live flow. Section 5.6 is where you enable the dashboard's MongoDB code; section 6.4 covers the organizer API.

**Santa's List page.** The finished app also has `/list`, a themed page where you enter the `ADMIN_TOKEN` as a passphrase and look people up by name (blank shows everyone). It calls `GET /api/list?name=…`, refreshes every 5 seconds, and shows name, team, wishes, good deeds and that person's calls (time, length, outcome, review flags). A **Recent calls** table below uses `GET /api/list/calls`. Both are built on one new storage method, `list_calls(limit)`, which returns the newest calls first; the Mongo version is a `find({}).sort("started_at", -1).limit(n)` on the `calls` collection. It lives in `santa_line/list_page.py`. `build/` has the page too, but its MongoDB methods and `mask_phone` are commented-out live-code blocks you enable during section 5.6.

The page can also edit what Santa wrote down. The storage contract gained four methods, each with an in-memory and a MongoDB version (`build/` has both too):

| Method | MongoDB technique |
|---|---|
| `delete_person(phone, name)` | `delete_one` on `people`, `delete_many` on `memories`, `gifts` and `demo_history`, then take the name out of `calls.people` |
| `edit_wish(phone, name, old, new)` | positional update with `array_filters`: `{"$set": {"wishes.$[w].item": …}}` keeps the order. Raises `ValueError` for blanks or duplicates |
| `remove_good_deed(phone, name, deed)` | `$pull` with the exact text in the filter, so a second delete reports "not found" |
| `edit_good_deed(phone, name, old, new)` | `array_filters` again |
| `rename_person(phone, old, new)` | one `find_one_and_update` on `name`/`name_key`, or a merge into the existing person; then re-key `memories` and `gifts` (checking for a clash first, because the unique index only exists when memory is on), drop the name-hashed `demo_history`, and rewrite `calls.people` |

A phone line mishears names, so the page also has **Rename** (which merges into an existing person with the same corrected name), **+ name** on a call row (`POST /api/list/calls/{callId}/people`, for a call where nothing was captured), **+ name** on a card (another person for the same caller) and **+ Add a name** (someone by hand, stored under the placeholder phone `manual` so no real call can match them). Request bodies are trimmed and rejected if blank or only symbols.

The page addresses people by an opaque `id` (an HMAC of phone and name with a per-process salt), so it never needs a phone number and ids can't be precomputed. Endpoints: `DELETE/PATCH /api/list/{id}`, `POST/PUT/DELETE /api/list/{id}/wishes|deeds`, `POST /api/list`, `POST /api/list/{id}/rename`, `POST /api/list/{id}/people` and `POST /api/list/calls/{callId}/people`. They all use the same `ADMIN_TOKEN`, log by ID and action only, and map `ValueError` to 409. In the scaffold, the edit endpoints answer 501 ("isn't enabled yet") until the matching section 5.3 exercise or section 5.6 live-code block is enabled, and the page shows no calls until 5.6.1.

What the page deliberately hides, because wishes and calls tie to real coworkers:

| Hidden | How |
|---|---|
| Phone numbers | `mask_phone()` keeps only the last two digits (`••••••••01`) |
| Full Twilio CallSid | only the last 6 characters are sent, as a call reference |
| Transcripts | `call_view()` never includes them, even when `STORE_TRANSCRIPTS=true` |
| Another caller's calls | a call attaches to a person only when the call's number matches theirs and they gave that name on the call |

Masking happens on the server, so the full number never reaches the browser. `tests/test_list_page.py` asserts this, so a change that leaks a number fails the tests.

```bash
curl -s -H "$AUTH" "$BASE/api/list?name=craig"
```

For demos load the ten fictional colleagues in `scripts/demo_people.json` with `uv run python scripts/seed_demo_data.py` (add `--memory` for facts and past gifts). Each also gets one fictional finished call, and Hannah's carries a demo review flag. The script is safe to re-run, and you can append people to the JSON. A short passphrase such as `ELF` is fine locally; use a long random `ADMIN_TOKEN` before the URL is public.

---

### Useful Links

- [ConversationRelay Documentation](https://www.twilio.com/docs/voice/conversationrelay)
- [ConversationRelay Noun Reference](https://www.twilio.com/docs/voice/conversationrelay/conversationrelay-noun)
- [WebSocket Messages Reference](https://www.twilio.com/docs/voice/conversationrelay/websocket-messages)
- [ConversationRelay Onboarding (incl. WebSocket signature validation)](https://www.twilio.com/docs/voice/conversationrelay/onboarding)
- [Twilio Webhook Security](https://www.twilio.com/docs/usage/webhooks/webhooks-security)
- [OpenAI Responses API](https://platform.openai.com/docs/api-reference/responses)
- [OpenAI Function Calling](https://platform.openai.com/docs/guides/function-calling)
- [PyMongo Async Tutorial](https://pymongo.readthedocs.io/en/stable/async-tutorial.html)
- Companion docs in this folder: [README.md](./README.md) (reference) and [walkthrough.md](./walkthrough.md) (quick setup tour)

---

Done! Ho ho ho! 🎅🎄
