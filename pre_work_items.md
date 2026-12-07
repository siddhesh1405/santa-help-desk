# Santa Line Workshop: Pre-Work

> [!IMPORTANT]
> **Everything below must be done before the workshop starts.** The session is 20–40 minutes, so there is no time for installs, account approvals or waiting on cloud setup. Items marked **[SLOW]** can take a long time or need someone else's approval, so start them first.

Back to the [RUNBOOK](./RUNBOOK.md).

## A. Accounts and keys

- [ ] **1. Twilio account, upgraded (not trial), with a Voice-enabled phone number** **[SLOW]**
  - A trial account is not recommended. It plays a trial message and can only call verified numbers.
  - Note the number in E.164 format (`+1...`).
- [ ] **2. Accept the AI Features Addendum (turns on ConversationRelay)** **[SLOW]**
  - Twilio Console → Voice → Settings → General → accept the "AI Features Addendum".
  - Do this once per Twilio account. If you skip it, calls connect but Santa never speaks.
- [ ] **3. Your Twilio Account SID and Auth Token**
  - Console → Account → API keys & tokens → reveal the Auth Token.
  - Use the Auth Token, **not** an API key or secret.
  - Use the SID and token of the **same** account that owns your phone number. A token from another account makes every request fail signature validation (403).
  - The Account SID starts with `AC`.
- [ ] **4. An ngrok account, with ngrok installed and logged in**
  - Install from <https://ngrok.com/download>.
  - Authenticate: `ngrok config add-authtoken <your token>`
  - Check it works: `ngrok http 8000` (then stop it).
  - The free plan gives you a new URL on every restart. That is fine for the workshop.
- [ ] **5. An LLM API key and endpoint** **[SLOW: organizers must confirm the provider]**
  - It must support the streaming Responses API **and** function tools. Chat-completions-only endpoints will not work.
  - You need `OPENAI_API_KEY`, `OPENAI_BASE_URL` (if not OpenAI) and `MODEL` (default `gpt-5-mini`).
  - Confirm it works once the project is installed (item 14).
- [ ] **6. MongoDB: nothing to sign up for**
  - The app creates a free Atlas ephemeral cluster automatically on first start. Do **not** enter a connection string.
  - It needs internet access to MongoDB Atlas. Check that your network or VPN does not block it.
  - Section 5.4 (memory) uses Voyage embeddings. Organizers must confirm who covers that usage. Ask them before the event.

## B. Software on your laptop

- [ ] **7. Python 3.11 or newer**: `python3 --version`
- [ ] **8. uv (Python package manager)**: install with `brew install uv`, check with `uv --version`
- [ ] **9. make** (preinstalled on macOS and most Linux): `make --version`
- [ ] **10. A phone that can make a normal voice call, with credit/minutes.** You will call your Twilio number to test Santa.
- [ ] **11. (Optional) Docker**, only if you want to run MongoDB locally. Not needed for the workshop path.

## C. Project setup

Do this at home, on the network you will use if possible.

- [ ] **12. Clone the repo and install dependencies**

  From the cloned repository root:

  ```bash
  uv sync
  ```

- [ ] **13. Create your `.env` file**

  ```bash
  cp .env.example .env
  ```

  Fill in at least:

  | Variable | What to put |
  |---|---|
  | `OPENAI_API_KEY` | Your LLM key |
  | `OPENAI_BASE_URL` | Only if not using OpenAI (include the `/v1` prefix) |
  | `MODEL` | e.g. `gpt-5-mini` |
  | `TWILIO_AUTH_TOKEN` | **Required.** The app will not start without it |
  | `TWILIO_ACCOUNT_SID` | Optional but handy |
  | `ADMIN_TOKEN` | Make up a long random passphrase. Never show it on a projector |

  Optional, for section 5.4:

  ```dotenv
  ENABLE_MEMORY=true
  WORKSHOP_DEMO=true
  ```

  > [!WARNING]
  > Do **not** commit `.env` or share it. It holds secrets. Do **not** set `ALLOW_UNSIGNED_REQUESTS=true` except for a quick local test.

- [ ] **14. Check your LLM endpoint works** (uses a little model credit)

  ```bash
  make check-llm
  ```

- [ ] **15. Warm up the MongoDB Atlas cluster** **[SLOW: can take minutes]**

  ```bash
  make provision-cluster
  ```

  - This moves the cluster creation wait out of the workshop.
  - Credentials are saved to `.secrets/ephemeral-cluster.json`. Never edit, share or commit that file.
  - The cluster expires after about 2 days, so do this no more than a day or two before the event. Re-run it if it has expired.
  - The vector index is ready some time after the cluster. Allow time before section 5.4.

- [ ] **16. Run the finished app and confirm it starts**

  ```bash
  make run
  ```

  Open <http://localhost:8000/>. You should see the status page with the server, webhook security and OpenAI rows green. Stop it with `Ctrl+C`.

- [ ] **17. Run the tests on the finished app**

  ```bash
  make test
  ```

  They should pass.

## D. End-to-end call test (strongly recommended)

- [ ] **18. Start the tunnel in a second terminal**

  ```bash
  ngrok http 8000
  ```

  Copy the `https://....ngrok-free.app` URL.

- [ ] **19. Put that URL in `.env` as `PUBLIC_BASE_URL`, then restart**

  ```bash
  make restart
  ```

- [ ] **20. Point your Twilio number at the app**

  Console → Phone Numbers → Manage → Active numbers → your number → Configure → Voice Configuration:

  | Setting | Value |
  |---|---|
  | A call comes in | **Webhook** (not Studio Flow) |
  | URL | `https://<your-ngrok-host>/twiml` (`/twiml` is required) |
  | HTTP | POST |

- [ ] **21. Call your number and talk to Santa**
  - If it fails, check the ngrok inspector at <http://localhost:4040> and the Troubleshooting table in [README.md](./README.md).
  - On the free ngrok plan, every ngrok restart means updating `PUBLIC_BASE_URL` and the Twilio webhook again.

## E. Read before the workshop (about 15 minutes)

- [ ] **22. Skim [walkthrough.md](./walkthrough.md) and the first part of [RUNBOOK.md](./RUNBOOK.md)**
  - Know the two copies of the app:
    - `build/santa_line/` is **your** scaffold (you fill in the `TODO` items).
    - `santa_line/` is the finished reference solution.
  - Always use the make targets: `make run-build`, `make test-build S=<n>`. Do not use `python -m pytest`: it loads the wrong copy of the code.
  - Basic Python `async`/`await`, HTTP APIs and WebSockets knowledge helps.

## F. For organizers

Open decisions from [docs/workshop-decisions.md](./docs/workshop-decisions.md):

- [ ] LLM provider, model and per-attendee keys decided and tested
- [ ] Voyage embedding billing/entitlement on ephemeral clusters confirmed
- [ ] Instruqt, Codespaces or laptops chosen (this decides credentials and tunnels)
- [ ] Twilio numbers and ConversationRelay access distributed to attendees
- [ ] Final agenda approved (20-minute or 40-minute track, see the RUNBOOK agenda)
- [ ] Cluster creation staggered across attendees (rate limits), with reserve clusters prepared inside the 2-day window
- [ ] Presenter-only backup instance ready in case attendee setup fails
- [ ] Per-attendee keys used. Do not share one organizer master key

## Quick ready check

All of these should be true:

| Command | Expected |
|---|---|
| `uv --version` | works |
| `ngrok config check` | works / logged in |
| `make check-llm` | passes |
| `make provision-cluster` | finishes; `.secrets/ephemeral-cluster.json` exists |
| `make run` | <http://localhost:8000/> shows green rows |
| Calling your number | Santa answers and speaks |
