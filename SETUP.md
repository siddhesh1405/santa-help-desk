# Run your own Santa Help Desk

## Requirements

- Python 3.11+ and uv
- ngrok installed and authenticated
- A Twilio account and voice-enabled phone number
- A model API key for an endpoint supporting streaming Responses API and function tools

Use your own credentials and number. Calls incur provider usage charges.

## Install

From the cloned repository directory:

```bash
uv sync
cp .env.example .env
```

Edit `.env`: set `OPENAI_API_KEY`, `TWILIO_AUTH_TOKEN`, `MODEL`, and `HOTLINE_NUMBER` to your own values. For a compatible alternate model provider, also set `OPENAI_BASE_URL`.

Set `ADMIN_TOKEN` to a long random passphrase to enable the list dashboard. Generate one with:

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

## Start the tunnel and app

In one terminal:

```bash
ngrok http 8000
```

Set `PUBLIC_BASE_URL` in `.env` to the tunnel's HTTPS URL. In a second terminal:

```bash
uv run santa-line
```

By default, startup provisions or reuses a temporary MongoDB Atlas cluster. Allow several minutes on first startup. Private connection details are saved in `.secrets/`. For a local session without persistent storage, set `AUTO_PROVISION_MONGODB=false` (and leave any MongoDB URI unset).

## Connect Twilio

In your number's Voice Configuration, set the incoming-call webhook to `https://YOUR-TUNNEL/twiml`, using HTTP POST. Accept the AI Features Addendum under Voice → Settings → General if required for ConversationRelay.

Open `http://localhost:8000/` to check status. Call your Twilio number, introduce yourself, and give Santa a wish.

Open `http://localhost:8000/list`, enter your `ADMIN_TOKEN` as the elf passphrase, and leave the name blank to see saved people, wishes, good deeds and calls. Full transcripts are not shown on this page.

Keep both processes running during the demo. When your tunnel URL changes, update `.env` and the Twilio webhook, then restart the app.

## Checks and further instructions

```bash
uv run pytest -q
```

See [walkthrough.md](walkthrough.md) for troubleshooting and [README.md](README.md) for configuration. The unfinished attendee exercises in `build/` are separate from the finished app.

## Before publishing

Never commit `.env`, `.secrets/`, API keys, tokens, database credentials, or caller records. Use fictional data in screenshots. Preserve the original MIT licence and workshop credits.
