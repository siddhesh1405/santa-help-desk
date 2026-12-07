from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest
from conftest import FakeBrain, call_tool, say
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from santa_line.config import Settings
from santa_line.main import create_app
from santa_line.storage import MemoryRepository

AUTH_TOKEN = "test-auth-token"
BASE = "https://santa.example.ngrok.app"


def make_settings(**overrides) -> Settings:
    base = Settings(
        openai_api_key="sk-test",
        model="test-model",
        reasoning_effort=None,
        mongodb_uri=None,
        mongodb_db=None,
        twilio_auth_token=None,
        allow_unsigned_requests=True,
        public_base_url=None,
        tts_provider="ElevenLabs",
        santa_voice=None,
        language="en-US",
        transcription_provider=None,
        speech_model=None,
        shared_caller_ids=frozenset(),
        elf_helpline_number=None,
        admin_token=None,
        store_transcripts=False,
    )
    return replace(base, **overrides)


def client_for(settings=None, brain=None, repo=None):
    repo = repo or MemoryRepository()
    app = create_app(settings or make_settings(), repo=repo, brain=brain or FakeBrain())
    return TestClient(app), repo


def sign(url, params=None):
    return RequestValidator(AUTH_TOKEN).compute_signature(url, params or {})


def relay_attrs(xml: str) -> dict:
    root = ET.fromstring(xml)
    connect = root.find("Connect")
    assert connect.get("action") == "/call-ended"
    return connect.find("ConversationRelay").attrib


def test_twiml_points_at_websocket_with_forwarded_host():
    client, _ = client_for()
    with client:
        r = client.post(
            "/twiml",
            data={"CallSid": "CA1"},
            headers={"host": "abc.ngrok.app", "x-forwarded-proto": "https"},
        )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/xml")
    attrs = relay_attrs(r.text)
    assert attrs["url"] == "wss://abc.ngrok.app/ws"
    assert attrs["welcomeGreeting"].startswith("Ho ho ho")
    assert attrs["ttsProvider"] == "ElevenLabs"
    assert attrs["language"] == "en-US"
    assert "voice" not in attrs


def test_twiml_uses_public_base_url_and_voice():
    client, _ = client_for(make_settings(public_base_url=BASE, santa_voice="abc123"))
    with client:
        attrs = relay_attrs(client.post("/twiml").text)
    assert attrs["url"] == "wss://santa.example.ngrok.app/ws"
    assert attrs["voice"] == "abc123"


def test_twiml_signature_validation():
    client, _ = client_for(make_settings(twilio_auth_token=AUTH_TOKEN, public_base_url=BASE))
    params = {"CallSid": "CA1", "From": "+15555550100"}
    with client:
        assert client.post("/twiml", data=params).status_code == 403
        bad = client.post("/twiml", data=params, headers={"x-twilio-signature": "nope"})
        assert bad.status_code == 403
        good = client.post(
            "/twiml", data=params, headers={"x-twilio-signature": sign(f"{BASE}/twiml", params)}
        )
        assert good.status_code == 200


@pytest.mark.parametrize(
    "form,helper,expect",
    [
        ({"HandoffData": json.dumps({"reason": "goodbye"})}, None, ["Hangup"]),
        ({"HandoffData": json.dumps({"reason": "transfer"})}, "+15555550111", ["Dial", "Hangup"]),
        ({"HandoffData": json.dumps({"reason": "transfer"})}, None, ["Say", "Hangup"]),
        ({"ErrorCode": "64107", "ErrorMessage": "socket closed"}, None, ["Say", "Hangup"]),
        ({"SessionStatus": "completed"}, None, ["Hangup"]),
        ({"HandoffData": "not json"}, None, ["Hangup"]),
    ],
)
def test_call_ended(form, helper, expect):
    client, _ = client_for(make_settings(elf_helpline_number=helper))
    with client:
        r = client.post("/call-ended", data=form)
    root = ET.fromstring(r.text)
    assert [el.tag for el in root] == expect
    if helper and "Dial" in expect:
        assert root.find("Dial").text == helper


def test_websocket_conversation_end_to_end():
    brain = FakeBrain(
        call_tool("save_person", json.dumps({"name": "Emma", "team": "Platform"}), then=say("Hi Emma!")),
        call_tool("end_call", json.dumps({"farewell": "Bye Emma!"})),
    )
    repo = MemoryRepository()
    client, _ = client_for(brain=brain, repo=repo)

    with client, client.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps({"type": "setup", "callSid": "CA9", "from": "+15555550100"}))
        ws.send_text(json.dumps({"type": "prompt", "voicePrompt": "I'm Emma, I'm six", "last": True}))
        got = [json.loads(ws.receive_text()) for _ in range(2)]
        assert got == [
            {"type": "text", "token": "Hi Emma!", "last": False},
            {"type": "text", "token": "", "last": True},
        ]
        ws.send_text(json.dumps({"type": "prompt", "voicePrompt": "bye", "last": True}))
        assert json.loads(ws.receive_text()) == {"type": "text", "token": "Bye Emma!", "last": True, "interruptible": False}
        end = json.loads(ws.receive_text())
        assert end["type"] == "end"
        assert json.loads(end["handoffData"])["reason"] == "goodbye"

    person = repo._people[("+15555550100", "emma")]
    assert person.team == "Platform"
    assert repo._calls["CA9"].outcome == "goodbye"


def test_websocket_rejects_bad_signature():
    client, _ = client_for(make_settings(twilio_auth_token=AUTH_TOKEN, public_base_url=BASE))
    with client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect("/ws", headers={"x-twilio-signature": "nope"}) as ws:
                ws.receive_text()
        assert exc.value.code == 1008


def signed_ws_url(client, call_sid="CA1"):
    """Do what Twilio does: fetch /twiml, then connect to the URL it returned, signed."""
    params = {"CallSid": call_sid, "From": "+15555550100"}
    r = client.post("/twiml", data=params, headers={"x-twilio-signature": sign(f"{BASE}/twiml", params)})
    url = relay_attrs(r.text)["url"]
    assert url.startswith("wss://santa.example.ngrok.app/ws?cs=" + call_sid)
    return url, {"x-twilio-signature": sign(url)}


def test_websocket_accepts_signed_per_call_url_once():
    client, _ = client_for(make_settings(twilio_auth_token=AUTH_TOKEN, public_base_url=BASE))
    with client:
        url, headers = signed_ws_url(client)
        path = url.removeprefix("wss://santa.example.ngrok.app")
        with client.websocket_connect(path, headers=headers) as ws:
            ws.send_text(json.dumps({"type": "setup", "callSid": "CA1", "from": "+1555"}))
            ws.send_text(json.dumps({"type": "prompt", "voicePrompt": "hi", "last": True}))
            assert json.loads(ws.receive_text())["type"] == "text"
        # replaying the same URL + signature is refused
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(path, headers=headers) as ws:
                ws.receive_text()
        assert exc.value.code == 1008


def test_websocket_rejects_url_without_call_token():
    client, _ = client_for(make_settings(twilio_auth_token=AUTH_TOKEN, public_base_url=BASE))
    with client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/ws", headers={"x-twilio-signature": sign("wss://santa.example.ngrok.app/ws")}
            ) as ws:
                ws.receive_text()


def test_websocket_rejects_setup_for_another_call():
    client, _ = client_for(make_settings(twilio_auth_token=AUTH_TOKEN, public_base_url=BASE))
    with client:
        url, headers = signed_ws_url(client, "CA1")
        with client.websocket_connect(url.removeprefix("wss://santa.example.ngrok.app"), headers=headers) as ws:
            ws.send_text(json.dumps({"type": "setup", "callSid": "CA_OTHER", "from": "+1555"}))
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_text()
            assert exc.value.code == 1008


def test_refuses_to_start_without_auth_token():
    with pytest.raises(RuntimeError, match="TWILIO_AUTH_TOKEN"):
        create_app(make_settings(allow_unsigned_requests=False), repo=MemoryRepository(), brain=FakeBrain())


def test_admin_api_requires_token():
    client, repo = client_for(make_settings(admin_token="elf-secret"))
    with client:
        client.portal.call(repo.add_wishes, "+15555550100", "Emma", ["a sled"])
        assert client.get("/api/people").status_code == 401
        assert client.get("/api/people", headers={"authorization": "Bearer wrong"}).status_code == 401
        ok = client.get("/api/people", headers={"authorization": "Bearer elf-secret"})
        assert ok.status_code == 200
        assert ok.json()[0]["wishes"][0]["item"] == "a sled"
        phone = client.post(
            "/api/people/lookup",
            json={"phone": "+15555550100"},
            headers={"authorization": "Bearer elf-secret"},
        )
        assert phone.json()[0]["name"] == "Emma"
        flagged = client.get("/api/calls/flagged", headers={"authorization": "Bearer elf-secret"})
        assert flagged.json() == []


def test_admin_api_disabled_without_token():
    client, _ = client_for()
    with client:
        assert client.get("/api/people").status_code == 404


def test_health():
    client, _ = client_for()
    with client:
        assert client.get("/health").json() == {"status": "ok"}


def test_status_page_and_api():
    client, _ = client_for(make_settings(public_base_url=None, hotline_number="+15555550100"))
    with client:
        page = client.get("/")
        data = client.get("/api/status").json()
    assert page.status_code == 200 and "Santa Line" in page.text
    assert data["phone_number"] == "+15555550100"
    names = {c["name"]: c for c in data["components"]}
    assert names["Santa Line server"]["status"] == "ok"
    assert names["Storage"]["status"] == "warn"  # in-memory
    assert names["Elf helpline transfer"]["status"] == "warn"
    assert data["overall"] == "warn"
    assert "sk-test" not in json.dumps(data)
