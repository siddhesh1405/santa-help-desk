# Workshop scaffold

This is **your** copy of Santa Line. It runs as-is, but Santa only says "the list isn't ready yet".
You make it work by finishing the `TODO(x.y)` markers. Each number is a section of
[../RUNBOOK.md](../RUNBOOK.md), which has the explanation and the code to write.

## Commands (run from the repo root)

```bash
make run-build            # start your build (needs .env; see ../.env.example)
make test-build           # all scaffold tests; failures show what is left to do
make test-build S=3       # only RUNBOOK section 3 (S=2..6)
make test-build L=2       # only live-code block 2 (L=1..4, section 5.6)
```

## Order of work

| Section | File | What you build |
|---|---|---|
| 2.3, 2.4 | `santa_line/main.py` | TwiML that starts ConversationRelay; what happens when it ends |
| 3.1-3.3 | `santa_line/relay.py` | Per-call context, non-blocking replies, interruptions |
| 4.1 | `santa_line/prompts.py` | Santa's system prompt |
| 4.2, 4.3 | `santa_line/tools.py` | List tool definitions and the "speaker" rule |
| 4.5 | `santa_line/relay.py` | Finish the goodbye before hanging up |
| 5.3 | `santa_line/storage/mongo.py` | Save and edit wishes in MongoDB |
| 5.4 | `santa_line/storage/mongo_facts.py` | Memory upsert and vector recall |
| 5.6 | `mongo.py`, `list_page.py` | Live code: uncomment the marked blocks |

Section 5 storage tests are skipped until MongoDB is connected, so a pass there is not proof yet.
Section 6 (security) builds on sections 2 and 3, so its WebSocket test fails until the relay works.

Find every open exercise with `grep -rn "TODO(" build/`.

## Stuck?

The finished app is in `../santa_line/` with the same file names. `make run` runs it. Do not
copy it wholesale; compare one function at a time.
