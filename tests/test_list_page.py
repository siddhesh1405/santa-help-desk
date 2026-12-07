from __future__ import annotations

from test_app import client_for, make_settings

AUTH = {"authorization": "Bearer ELF"}
PHONE = "+447700900101"


def seeded_client():
    client, repo = client_for(make_settings(admin_token="ELF"))
    return client, repo


def seed(client, repo):
    portal = client.portal
    portal.call(repo.add_wishes, PHONE, "Craig", ["a Steam Deck"])
    portal.call(repo.add_good_deed, PHONE, "Craig", "fixed the build")
    portal.call(repo.start_call, "CA1234567890abcdef", PHONE)
    portal.call(repo.add_person_to_call, "CA1234567890abcdef", "Craig")
    portal.call(repo.flag_call, "CA1234567890abcdef", "sounded stressed")
    portal.call(repo.end_call, "CA1234567890abcdef", "goodbye")


def test_list_requires_passphrase():
    client, _ = seeded_client()
    with client:
        assert client.get("/api/list").status_code == 401
        assert client.get("/api/list/calls", headers={"authorization": "Bearer nope"}).status_code == 401
        assert client.get("/list").status_code == 200  # the page carries no data


def test_list_returns_person_with_masked_calls():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        person = client.get("/api/list?name=cra", headers=AUTH).json()[0]
        assert person["name"] == "Craig" and person["wishes"] == ["a Steam Deck"]
        call = person["calls"][0]
        assert call["outcome"] == "goodbye" and call["flags"] == ["sounded stressed"]
        assert call["caller"].endswith("01") and "7700900" not in call["caller"]
        assert client.get("/api/list?name=zzz", headers=AUTH).json() == []


def test_masking_keeps_only_the_last_two_digits():
    from santa_line.list_page import mask_phone

    assert mask_phone("+447700900101") == "\u2022" * 8 + "01"
    assert mask_phone("+15555550177").endswith("77") and "555555" not in mask_phone("+15555550177")
    assert "1" not in mask_phone("12") and mask_phone("") == "\u2022\u2022\u2022\u2022"


def test_no_full_number_or_call_sid_or_transcript_leaks():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        for url in ("/api/list", "/api/list/calls"):
            body = client.get(url, headers=AUTH).text
            assert "447700900101" not in body and "7700900101" not in body
            assert "CA1234567890abcdef" not in body and "transcript" not in body


def test_calls_only_attach_to_the_person_who_was_on_them():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        client.portal.call(repo.add_wishes, PHONE, "Priya", ["a YubiKey"])
        people = {p["name"]: p for p in client.get("/api/list", headers=AUTH).json()}
        assert len(people["Craig"]["calls"]) == 1 and people["Priya"]["calls"] == []


# --- editing and deleting -------------------------------------------------------------------

def person_id(client, name="Craig"):
    people = client.get("/api/list", headers=AUTH).json()
    return next(p["id"] for p in people if p["name"] == name)


def test_writes_require_passphrase_and_ids_hide_the_phone():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        pid = person_id(client)
        assert PHONE not in pid and len(pid) == 16
        assert client.delete(f"/api/list/{pid}").status_code == 401
        assert client.put(f"/api/list/{pid}/wishes", json={"old": "a", "new": "b"}).status_code == 401
        assert client.post(f"/api/list/{pid}/wishes", json={"text": "x"}, headers={"authorization": "Bearer nope"}).status_code == 401
        assert client.delete("/api/list/not-a-real-id", headers=AUTH).status_code == 404


def test_add_edit_and_remove_a_wish():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        pid = person_id(client)
        assert client.post(f"/api/list/{pid}/wishes", json={"text": "Hades II"}, headers=AUTH).status_code == 200
        assert client.put(f"/api/list/{pid}/wishes", json={"old": "a Steam Deck", "new": "a Steam Deck OLED"}, headers=AUTH).status_code == 200
        wishes = client.get("/api/list?name=craig", headers=AUTH).json()[0]["wishes"]
        assert wishes == ["a Steam Deck OLED", "Hades II"]  # edited in place, order kept
        assert client.delete(f"/api/list/{pid}/wishes", params={"text": "Hades II"}, headers=AUTH).status_code == 200
        assert client.get("/api/list?name=craig", headers=AUTH).json()[0]["wishes"] == ["a Steam Deck OLED"]
        assert client.delete(f"/api/list/{pid}/wishes", params={"text": "gone"}, headers=AUTH).status_code == 404


def test_edit_rejects_duplicates_and_blanks():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        pid = person_id(client)
        client.post(f"/api/list/{pid}/wishes", json={"text": "Hades II"}, headers=AUTH)
        dup = client.put(f"/api/list/{pid}/wishes", json={"old": "Hades II", "new": "a steam deck!"}, headers=AUTH)
        assert dup.status_code == 409
        assert client.put(f"/api/list/{pid}/wishes", json={"old": "Hades II", "new": "  "}, headers=AUTH).status_code in (409, 422)
        assert client.post(f"/api/list/{pid}/wishes", json={"text": "x" * 201}, headers=AUTH).status_code == 422


def test_add_edit_and_remove_a_good_deed():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        pid = person_id(client)
        assert client.put(f"/api/list/{pid}/deeds", json={"old": "fixed the build", "new": "fixed the build at 3am"}, headers=AUTH).status_code == 200
        assert client.get("/api/list?name=craig", headers=AUTH).json()[0]["good_deeds"] == ["fixed the build at 3am"]
        assert client.delete(f"/api/list/{pid}/deeds", params={"text": "fixed the build at 3am"}, headers=AUTH).status_code == 200
        assert client.get("/api/list?name=craig", headers=AUTH).json()[0]["good_deeds"] == []
        assert client.delete(f"/api/list/{pid}/deeds", params={"text": "nope"}, headers=AUTH).status_code == 404


def test_edit_team():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        pid = person_id(client)
        assert client.patch(f"/api/list/{pid}", json={"team": "Security"}, headers=AUTH).status_code == 200
        assert client.get("/api/list?name=craig", headers=AUTH).json()[0]["team"] == "Security"


def test_delete_person_removes_everything_about_them():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        portal = client.portal
        portal.call(repo.remember_fact, PHONE, "Craig", "Plays Football Manager")
        portal.call(repo.record_gift, PHONE, "Craig", "Raspberry Pi", 2024, "received")
        portal.call(repo.add_wishes, PHONE, "Priya", ["a YubiKey"])
        pid = person_id(client)
        assert client.delete(f"/api/list/{pid}", headers=AUTH).json() == {"deleted": True}
        names = [p["name"] for p in client.get("/api/list", headers=AUTH).json()]
        assert names == ["Priya"]
        assert portal.call(repo.list_memories, PHONE, "Craig") == []
        assert portal.call(repo.gift_history, PHONE, "Craig") == []
        recent = client.get("/api/list/calls", headers=AUTH).json()
        assert recent and recent[0]["people"] == []  # the call stays, the name is gone
        assert client.delete(f"/api/list/{pid}", headers=AUTH).status_code == 404  # already gone


# --- names the phone line got wrong ---------------------------------------------------------

def call_handle(client, index=0):
    return client.get("/api/list/calls", headers=AUTH).json()[index]["id"]


def test_add_a_person_by_hand():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        made = client.post("/api/list", json={"name": "Siobhán", "team": "Cloud"}, headers=AUTH)
        assert made.status_code == 200 and len(made.json()["id"]) == 16
        found = client.get("/api/list?name=sio", headers=AUTH).json()
        assert found[0]["name"] == "Siobhán" and found[0]["team"] == "Cloud" and found[0]["calls"] == []
        assert client.post("/api/list", json={"name": "siobhán"}, headers=AUTH).status_code == 409
        assert client.post("/api/list", json={"name": "  "}, headers=AUTH).status_code == 422
        assert client.post("/api/list", json={"name": "Zed"}).status_code == 401


def test_add_another_name_for_the_same_caller_shares_the_calls():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        pid = person_id(client)
        assert client.post(f"/api/list/{pid}/people", json={"name": "Dara"}, headers=AUTH).status_code == 200
        assert client.post(f"/api/list/{pid}/people", json={"name": "dara"}, headers=AUTH).status_code == 409
        people = {p["name"]: p for p in client.get("/api/list", headers=AUTH).json()}
        assert "Dara" in people and people["Dara"]["calls"] == []  # not on that call yet


def test_name_a_call_whose_speech_to_text_missed_it():
    client, repo = seeded_client()
    with client:
        portal = client.portal
        portal.call(repo.start_call, "CAmissed000001", PHONE)
        portal.call(repo.end_call, "CAmissed000001", "caller_hung_up")
        handle = call_handle(client)
        row = client.get("/api/list/calls", headers=AUTH).json()[0]
        assert row["people"] == [] and "CAmissed000001" not in str(row)
        assert client.post(f"/api/list/calls/{handle}/people", json={"name": "Dara", "team": "Data"}, headers=AUTH).status_code == 200
        row = client.get("/api/list/calls", headers=AUTH).json()[0]
        assert row["people"] == ["Dara"]
        dara = client.get("/api/list?name=dara", headers=AUTH).json()[0]
        assert dara["team"] == "Data" and len(dara["calls"]) == 1  # the call now shows on their card
        assert client.post("/api/list/calls/nope/people", json={"name": "X"}, headers=AUTH).status_code == 404
        assert client.post(f"/api/list/calls/{handle}/people", json={"name": "X"}).status_code == 401


def test_rename_fixes_a_misheard_name_and_keeps_everything():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        client.portal.call(repo.remember_fact, PHONE, "Craig", "Plays Football Manager")
        pid = person_id(client)
        done = client.post(f"/api/list/{pid}/rename", json={"name": "Craigh"}, headers=AUTH).json()
        assert done["merged"] is False and done["id"] != pid
        person = client.get("/api/list?name=craigh", headers=AUTH).json()[0]
        assert person["wishes"] == ["a Steam Deck"] and len(person["calls"]) == 1
        assert client.get("/api/list?name=craig", headers=AUTH).json()[0]["name"] == "Craigh"  # prefix still matches
        facts = client.portal.call(repo.list_memories, PHONE, "Craigh")
        assert [f.text for f in facts] == ["Plays Football Manager"]
        assert client.portal.call(repo.list_memories, PHONE, "Craig") == []
        assert client.get("/api/list/calls", headers=AUTH).json()[0]["people"] == ["Craigh"]


def test_rename_into_an_existing_name_merges_the_two():
    client, repo = seeded_client()
    with client:
        seed(client, repo)
        portal = client.portal
        portal.call(repo.add_wishes, PHONE, "Dara d a r r a d h", ["a Steam Deck", "Hades II"])
        portal.call(repo.add_wishes, PHONE, "Dara", ["a kite"])
        portal.call(repo.add_good_deed, PHONE, "Dara d a r r a d h", "helped Sam")
        bad = next(p["id"] for p in client.get("/api/list", headers=AUTH).json() if p["name"].startswith("Dara d"))
        done = client.post(f"/api/list/{bad}/rename", json={"name": "dara"}, headers=AUTH).json()
        assert done["merged"] is True
        people = {p["name"]: p for p in client.get("/api/list", headers=AUTH).json()}
        assert "Dara d a r r a d h" not in people
        assert people["Dara"]["wishes"] == ["a kite", "a Steam Deck", "Hades II"]
        assert people["Dara"]["good_deeds"] == ["helped Sam"]
        assert client.post(f"/api/list/{bad}/rename", json={"name": "x"}, headers=AUTH).status_code == 404  # gone
