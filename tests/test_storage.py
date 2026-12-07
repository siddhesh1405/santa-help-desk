from __future__ import annotations

import asyncio

import pytest

from santa_line.storage import TranscriptLine
from santa_line.storage.models import normalize_key

PHONE = "+15555550100"


def test_normalize_key():
    assert normalize_key("  Emma. ") == "emma"
    assert normalize_key("A  LEGO set!") == "a lego set"


async def test_upsert_person_is_case_insensitive_and_keeps_first_spelling(repo):
    first = await repo.upsert_person(PHONE, "Emma", "Platform")
    again = await repo.upsert_person(PHONE, "emma")
    assert again.name == "Emma"
    assert again.team == "Platform"  # team not overwritten when omitted
    assert again.created_at == first.created_at
    assert len(await repo.find_people(PHONE)) == 1


async def test_upsert_updates_team(repo):
    await repo.upsert_person(PHONE, "Jack", "Sales")
    person = await repo.upsert_person(PHONE, "Jack", "Marketing")
    assert person.team == "Marketing"


async def test_people_are_scoped_by_phone(repo):
    await repo.upsert_person(PHONE, "Emma")
    await repo.upsert_person("+15555550199", "Emma")
    await repo.upsert_person(PHONE, "Jack")
    names = [c.name for c in await repo.find_people(PHONE)]
    assert names == ["Emma", "Jack"]
    assert await repo.get_person("+15555550199", "jack") is None


async def test_add_wishes_dedupes_and_creates_person(repo):
    person = await repo.add_wishes(PHONE, "Emma", ["a red bike", "A Red Bike!", "a puppy"])
    assert [w.item for w in person.wishes] == ["a red bike", "a puppy"]
    person = await repo.add_wishes(PHONE, "emma", ["a puppy", "a telescope"])
    assert [w.item for w in person.wishes] == ["a red bike", "a puppy", "a telescope"]


async def test_concurrent_add_wishes_does_not_duplicate(repo):
    await repo.upsert_person(PHONE, "Emma")
    await asyncio.gather(*(repo.add_wishes(PHONE, "Emma", ["a kite"]) for _ in range(5)))
    person = await repo.get_person(PHONE, "Emma")
    assert [w.item for w in person.wishes] == ["a kite"]


async def test_remove_wish_matches_loosely(repo):
    await repo.add_wishes(PHONE, "Emma", ["a red bike", "a puppy"])
    person, removed = await repo.remove_wish(PHONE, "Emma", "bike")
    assert removed == "a red bike"
    assert [w.item for w in person.wishes] == ["a puppy"]

    person, removed = await repo.remove_wish(PHONE, "Emma", "a dragon")
    assert removed is None
    assert [w.item for w in person.wishes] == ["a puppy"]

    assert await repo.remove_wish(PHONE, "Nobody", "x") == (None, None)


async def test_good_deeds(repo):
    await repo.add_good_deed(PHONE, "Jack", "covered the on-call shift")
    person = await repo.add_good_deed(PHONE, "Jack", "fixed the coffee machine")
    assert [d.deed for d in person.good_deeds] == ["covered the on-call shift", "fixed the coffee machine"]


async def test_list_people_paginates(repo):
    for name in ["A", "B", "C"]:
        await repo.upsert_person(PHONE, name)
    assert [c.name for c in await repo.list_people(limit=2)] == ["A", "B"]
    assert [c.name for c in await repo.list_people(limit=2, skip=2)] == ["C"]


async def test_call_lifecycle_and_flags(repo):
    await repo.start_call("CA1", PHONE)
    await repo.add_person_to_call("CA1", "Emma")
    await repo.add_person_to_call("CA1", "Emma")
    await repo.start_call("CA2", PHONE)
    assert await repo.list_flagged_calls() == []

    await repo.flag_call("CA1", "person said they were scared")
    await repo.end_call("CA1", "goodbye", [TranscriptLine(role="caller", text="hi")])
    await repo.end_call("CA2", "caller_hung_up")

    flagged = await repo.list_flagged_calls()
    assert len(flagged) == 1
    call = flagged[0]
    assert call.call_sid == "CA1"
    assert call.caller_phone == PHONE
    assert call.people == ["Emma"]
    assert call.outcome == "goodbye"
    assert call.ended_at is not None
    assert [f.concern for f in call.review_flags] == ["person said they were scared"]
    assert call.transcript[0].text == "hi"


async def test_flag_before_start_call(repo):
    await repo.flag_call("CA9", "worry")
    await repo.start_call("CA9", PHONE)
    flagged = await repo.list_flagged_calls()
    assert flagged[0].caller_phone == PHONE


async def test_concurrent_first_upserts_do_not_fail(repo):
    people = await asyncio.gather(*(repo.upsert_person(PHONE, "Newbie", "Ops") for _ in range(20)))
    assert {p.name for p in people} == {"Newbie"}
    assert len(await repo.find_people(PHONE)) == 1


async def test_mongo_uses_database_from_uri():
    from santa_line.storage.mongo import MongoRepository

    # Configuration parsing needs neither a live cluster nor caller credentials.
    uri = "mongodb://localhost:27017/santa_uri_db_test?appName=unit-test"
    r = MongoRepository(uri)
    explicit = MongoRepository(uri, "explicit")
    try:
        assert r._db.name == "santa_uri_db_test"
        assert explicit._db.name == "explicit"
    finally:
        await r.close()
        await explicit.close()


async def test_list_calls_newest_first(repo):
    await repo.start_call("CA-old", PHONE)
    await asyncio.sleep(0.01)
    await repo.start_call("CA-new", PHONE)
    await repo.add_person_to_call("CA-new", "Emma")
    calls = await repo.list_calls()
    assert [c.call_sid for c in calls][:2] == ["CA-new", "CA-old"]
    assert calls[0].people == ["Emma"]
    assert [c.call_sid for c in await repo.list_calls(limit=1)] == ["CA-new"]


# --- organizer edits (Santa's List page) -------------------------------------------------------

async def test_edit_wish_in_place_and_reject_duplicates(repo):
    await repo.add_wishes(PHONE, "Emma", ["a sled", "a drum", "a kite"])
    person = await repo.edit_wish(PHONE, "emma", "A Drum!", "a snare drum")
    assert [w.item for w in person.wishes] == ["a sled", "a snare drum", "a kite"]
    assert person.wishes[1].key == "a snare drum"
    with pytest.raises(ValueError):
        await repo.edit_wish(PHONE, "Emma", "a sled", "A KITE")
    with pytest.raises(ValueError):
        await repo.edit_wish(PHONE, "Emma", "a sled", "  ")
    assert await repo.edit_wish(PHONE, "Emma", "never added", "x") is None
    assert await repo.edit_wish(PHONE, "Nobody", "a sled", "x") is None
    again = await repo.edit_wish(PHONE, "Emma", "a kite", "a Kite")  # same key, new spelling
    assert [w.item for w in again.wishes][-1] == "a Kite"


async def test_edit_and_remove_good_deed(repo):
    await repo.add_good_deed(PHONE, "Emma", "helped Sam")
    await repo.add_good_deed(PHONE, "Emma", "baked cookies")
    assert await repo.edit_good_deed(PHONE, "Emma", "helped Sam", "helped Sam move desks")
    assert not await repo.edit_good_deed(PHONE, "Emma", "not there", "x")
    with pytest.raises(ValueError):
        await repo.edit_good_deed(PHONE, "Emma", "baked cookies", " ")
    assert await repo.remove_good_deed(PHONE, "Emma", "baked cookies")
    assert not await repo.remove_good_deed(PHONE, "Emma", "baked cookies")
    deeds = [d.deed for d in (await repo.get_person(PHONE, "Emma")).good_deeds]
    assert deeds == ["helped Sam move desks"]


async def test_delete_person_clears_memory_gifts_and_call_names(repo):
    await repo.add_wishes(PHONE, "Emma", ["a sled"])
    await repo.add_wishes(PHONE, "Jack", ["a kite"])
    await repo.start_call("CA1", PHONE)
    await repo.add_person_to_call("CA1", "Emma")
    await repo.add_person_to_call("CA1", "Jack")
    assert await repo.delete_person(PHONE, "EMMA")
    assert await repo.get_person(PHONE, "Emma") is None
    assert (await repo.get_person(PHONE, "Jack")).wishes[0].item == "a kite"
    calls = await repo.list_calls()
    assert calls[0].people == ["Jack"]
    assert not await repo.delete_person(PHONE, "Emma")


async def test_rename_person_moves_everything_and_merges_on_a_clash(repo):
    await repo.add_wishes(PHONE, "Dara d a r r a d h", ["a sled", "a drum"])
    await repo.add_good_deed(PHONE, "Dara d a r r a d h", "helped Sam")
    await repo.remember_fact(PHONE, "Dara d a r r a d h", "Plays Factorio")
    await repo.record_gift(PHONE, "Dara d a r r a d h", "a kite", 2024, "received")
    await repo.start_call("CA9", PHONE)
    await repo.add_person_to_call("CA9", "Dara d a r r a d h")
    # plain rename
    renamed = await repo.rename_person(PHONE, "dara d a r r a d h", "Dara")
    assert renamed.name == "Dara" and renamed.name_key == "dara"
    assert await repo.get_person(PHONE, "Dara d a r r a d h") is None
    assert [f.text for f in await repo.list_memories(PHONE, "Dara")] == ["Plays Factorio"]
    assert [g.item for g in await repo.gift_history(PHONE, "Dara")] == ["a kite"]
    assert await repo.list_memories(PHONE, "Dara d a r r a d h") == []
    assert (await repo.list_calls())[0].people == ["Dara"]
    # a second mis-hearing gets merged into the right name
    await repo.add_wishes(PHONE, "Derek", ["a sled", "a lamp"])
    await repo.remember_fact(PHONE, "Derek", "Plays Factorio")  # same fact: kept once
    await repo.remember_fact(PHONE, "Derek", "Likes tea")
    merged = await repo.rename_person(PHONE, "Derek", "dara")
    assert [w.item for w in merged.wishes] == ["a sled", "a drum", "a lamp"]
    assert await repo.get_person(PHONE, "Derek") is None
    assert sorted(f.text for f in await repo.list_memories(PHONE, "Dara")) == ["Likes tea", "Plays Factorio"]
    # edge cases
    assert await repo.rename_person(PHONE, "Nobody", "Someone") is None
    with pytest.raises(ValueError):
        await repo.rename_person(PHONE, "Dara", "  ")
    assert (await repo.rename_person(PHONE, "Dara", "DARA")).name == "DARA"  # spelling-only change
