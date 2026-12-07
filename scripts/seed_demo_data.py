"""Load fictional demo people into whichever storage the app is configured to use.

    uv run python scripts/seed_demo_data.py            # people, wishes, good deeds
    uv run python scripts/seed_demo_data.py --memory   # also facts + past gifts (needs ENABLE_MEMORY)

Safe to re-run: existing wishes are skipped, and each person gets one fictional demo call. Add people by editing demo_people.json.
All phone numbers are Ofcom's reserved drama range (07700 900xxx), so they are never real.
"""

import argparse
import asyncio
import json
from dataclasses import replace
from pathlib import Path

from santa_line.config import Settings, _storage_uri
from santa_line.storage import create_repository

DATA = Path(__file__).with_name("demo_people.json")


async def main(memory: bool) -> None:
    settings = Settings.from_env()
    if not settings.mongodb_uri:
        settings = replace(
            settings, mongodb_uri=_storage_uri(auto_provision=settings.auto_provision_mongodb)
        )
    repo = create_repository(settings)
    await repo.init()
    try:
        people = json.loads(DATA.read_text())
        for p in people:
            phone, name = p["phone"], p["name"]
            await repo.upsert_person(phone, name, p.get("team"))
            await repo.add_wishes(phone, name, p.get("wishes", []))
            for deed in p.get("good_deeds", []):
                person = await repo.get_person(phone, name)
                if not any(d.deed == deed for d in person.good_deeds):
                    await repo.add_good_deed(phone, name, deed)
            # One fictional finished call per person so the /list dashboard has something to show.
            sid = f"CAdemo{phone[-3:]}{name.lower()}"
            await repo.start_call(sid, phone)
            await repo.add_person_to_call(sid, name)
            if p.get("flag"):
                await repo.flag_call(sid, p["flag"])
            await repo.end_call(sid, "goodbye")
            if memory:
                await repo.set_memory_consent(phone, name, True)
                for fact in p.get("facts", []):
                    await repo.remember_fact(phone, name, fact, source="workshop_fiction")
                for g in p.get("past_gifts", []):
                    await repo.record_gift(phone, name, g["item"], g.get("year"), g["status"],
                                           source="workshop_fiction")
            print(f"seeded {name} ({p.get('team')})")
        print(f"{len(people)} people loaded into {type(repo).__name__}")
    finally:
        await repo.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--memory", action="store_true", help="also seed memory facts and gift history")
    asyncio.run(main(parser.parse_args().memory))
