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
