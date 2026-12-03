"""Privacy and consent (consent.py): the AI assistant and voice need the farmer's yes; the form never does.

Needs a Postgres for the endpoint tests (DATABASE_URL); the prompt-content tests run anywhere."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

import chat_llm
import consent
from database import get_conn
from test_change_requests import (ADMIN, _anon, _as, _form, _fresh_rate_limit, _reply, api, llm)  # noqa: F401  (fixtures)

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (a Postgres)")
HALF = '{"changes":[{"field":"qty_kg","mode":"scale","value":0.5}]}'


def _consent(h, ai=True, voice=False, version=None):
    return _anon().post("/farmer/consent", json={"version": version or consent.CURRENT_VERSION, "ai": ai, "voice": voice}, headers=h)


def _log(farmer_id):
    with get_conn() as conn:
        return conn.execute("SELECT version, ai, voice, action, at FROM farmer_consent_log WHERE farmer_id = %s ORDER BY id",
                            (farmer_id,)).fetchall()


# ---------------------------------------------------------------- what the AI is (not) sent: no database needed
def test_the_model_never_gets_an_id_phone_pin_or_crop():
    current = {"farmer_id": 7, "phone": "+919876543210", "pin": "123456", "crop": "tomato", "lat": 12.9, "lng": 77.5,
               "qty_kg": 400, "ready_hr": 6, "deadline_hr": 14}
    msgs = chat_llm.build_messages("100 kg less", current, history=None)
    user_text = " ".join(m["content"] for m in msgs if m["role"] == "user")
    for secret in ("919876543210", "123456", "tomato", "12.9", "77.5", "farmer_id", "phone", "lat"):
        assert secret not in user_text, secret
    assert '"qty_kg": 400' in user_text and '"deadline_hr": 14' in user_text     # only the three numbers it needs


@pytest.mark.parametrize("said,kept", [
    ("call me on 98765 43210 about 100 kg", "call me on [number removed] about 100 kg"),
    ("my aadhaar is 1234 5678 9012", "my aadhaar is [number removed]"),
    ("+91-98765-43210 please", "[number removed] please"),
    ("mail me a.b@x.co.in", "mail me [removed]"),
    ("400 kg, ready at 6:30", "400 kg, ready at 6:30"),
    ("tomorrow at 6 am and 450 kg", "tomorrow at 6 am and 450 kg"),
])
def test_phone_numbers_ids_and_emails_are_removed_before_the_model_sees_them(said, kept):
    assert chat_llm.redact(said) == kept
    sent = json.dumps(chat_llm.build_messages(said, {"qty_kg": 1, "ready_hr": 1, "deadline_hr": 2}))
    assert "98765" not in sent and "9012" not in sent


def test_history_is_redacted_too():
    msgs = chat_llm.build_messages("ok", {"qty_kg": 1, "ready_hr": 1, "deadline_hr": 2},
                                   history=[{"role": "user", "content": "my number is 9876543210"}])
    assert "9876543210" not in json.dumps(msgs)


def test_notice_names_the_ai_service_and_what_is_not_sent():
    n = consent.NOTICE
    assert n["version"] == consent.CURRENT_VERSION
    assert {p["key"] for p in n["purposes"]} == {"ai", "voice"}
    ai = next(p for p in n["purposes"] if p["key"] == "ai")
    assert "OpenRouter" in ai["shared_with"] and "not sent" in ai["shared_with"] and ai["if_no"]


# ---------------------------------------------------------------- endpoints
@needs_db
def test_no_answer_yet_free_text_is_refused_and_the_model_is_not_called(api, llm):
    sent = llm()        # no answers queued: any call to the model would fail the test
    h = _as(api, 1, consent=False)
    st = _anon().get("/farmer/consent", headers=h).json()
    assert st["decided"] is False and st["ai"] is False and st["voice"] is False and st["notice"]["version"] == consent.CURRENT_VERSION
    r = _anon().post("/farmer/chat", json={"message": "half of my produce"}, headers=h)
    assert r.status_code == 403 and r.json()["code"] == "consent_required"
    assert sent == [], "nothing may reach the AI service before the farmer says yes"


@needs_db
def test_the_form_works_without_any_consent(api):
    h = _as(api, 2, consent=False)
    r = _anon().post("/farmer/chat", json=_form(("qty_kg", "shift", -5)), headers=h)
    assert r.status_code == 200 and r.json()["status"] == "confirm"


@needs_db
def test_saying_yes_records_version_and_time_and_unlocks_the_assistant(api, llm):
    sent = llm(_reply(HALF))
    h = _as(api, 3, consent=False)
    r = _consent(h, ai=True, voice=True)
    assert r.status_code == 200
    st = r.json()
    assert st["ai"] and st["voice"] and st["decided"] and st["version"] == consent.CURRENT_VERSION and st["at"] > 0
    row = _log(3)[-1]
    assert (row["version"], row["ai"], row["voice"], row["action"]) == (consent.CURRENT_VERSION, True, True, "grant")
    assert _anon().post("/farmer/chat", json={"message": "half of my produce"}, headers=h).json()["status"] == "confirm"
    assert len(sent) == 1


@needs_db
def test_saying_no_is_recorded_and_the_form_still_works(api, llm):
    llm()
    h = _as(api, 4, consent=False)
    st = _consent(h, ai=False, voice=True).json()
    assert st["decided"] and not st["ai"] and not st["voice"] and st["action"] == "decline"
    assert _anon().post("/farmer/chat", json={"message": "hello"}, headers=h).status_code == 403
    assert _anon().post("/farmer/chat", json=_form(("qty_kg", "shift", -5)), headers=h).status_code == 200


@needs_db
def test_voice_cannot_be_on_without_the_assistant(api):
    h = _as(api, 5, consent=False)
    assert _consent(h, ai=False, voice=True).json()["voice"] is False
    assert _log(5)[-1]["voice"] is False


@needs_db
def test_withdrawing_stops_the_assistant_and_deletes_the_chat_memory(api, llm):
    llm(_reply('{"changes":[],"clarify":"How many kg?"}'))
    h = _as(api, 6)
    assert _anon().post("/farmer/chat", json={"message": "less please"}, headers=h).json()["status"] == "clarify"
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM chat_context WHERE farmer_id = 6").fetchone()["n"] == 1
    plan_before = api.get("/published").json()["plan_id"]
    r = _anon().delete("/farmer/consent", headers=h)
    assert r.status_code == 200 and r.json()["ai"] is False and r.json()["action"] == "withdraw"
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM chat_context WHERE farmer_id = 6").fetchone()["n"] == 0
    assert _anon().post("/farmer/chat", json={"message": "less please"}, headers=h).status_code == 403
    assert _anon().post("/farmer/chat", json=_form(("qty_kg", "shift", -1)), headers=h).status_code == 200
    assert api.get("/published").json()["plan_id"] == plan_before, "withdrawing consent must not touch the plan"


@needs_db
def test_the_log_is_append_only_and_keeps_every_decision(api):
    h = _as(api, 8, consent=False)
    _consent(h, ai=True, voice=False)
    _anon().delete("/farmer/consent", headers=h)
    _consent(h, ai=True, voice=True)
    rows = _log(8)
    assert [r["action"] for r in rows] == ["grant", "withdraw", "grant"]
    assert [r["at"] for r in rows] == sorted(r["at"] for r in rows)
    assert _anon().get("/farmer/consent", headers=h).json()["voice"] is True


@needs_db
def test_a_changed_notice_asks_again(api, llm):
    llm()
    h = _as(api, 9, consent=False)
    with get_conn() as conn:       # a yes given under an older notice
        conn.execute("INSERT INTO farmer_consent_log (farmer_id, version, ai, voice, action, at) VALUES (9, '2020-v0', TRUE, TRUE, 'grant', 1)")
        conn.commit()
    st = _anon().get("/farmer/consent", headers=h).json()
    assert st["ai"] is False and st["decided"] is False and st["needs_renewal"] is True
    assert _anon().post("/farmer/chat", json={"message": "hi"}, headers=h).status_code == 403
    r = _consent(h, ai=True, version="2020-v0")                    # an old app cannot record a yes for the new notice
    assert r.status_code == 409


@needs_db
def test_each_farmer_sees_and_changes_only_their_own_consent(api):
    h10, h11 = _as(api, 10, consent=False), _as(api, 11, consent=False)
    _consent(h10, ai=True)
    assert _anon().get("/farmer/consent", headers=h10).json()["ai"] is True
    assert _anon().get("/farmer/consent", headers=h11).json()["ai"] is False
    # farmer 11 sends ?farmer_id=10: the id comes from the token only, so this writes farmer 11's own row
    assert _anon().post("/farmer/consent?farmer_id=10", json={"version": consent.CURRENT_VERSION, "ai": True}, headers=h11).status_code == 200
    assert [r["action"] for r in _log(10)] == ["grant"]
    assert [r["action"] for r in _log(11)] == ["grant"]
    assert _anon().get("/farmer/me", headers=h10).json()["consent"]["ai"] is True


@needs_db
def test_admin_and_farmer_credentials_are_not_interchangeable(api):
    h = _as(api, 12, consent=False)
    assert _anon().get("/farmer/consent", headers=ADMIN).status_code == 401       # the admin token is not a farmer
    assert _anon().get("/consents", headers=h).status_code == 401                 # a farmer token is not admin
    assert _anon().get("/consents").status_code == 401


@needs_db
def test_operator_summary_counts_states_without_personal_details(api):
    before = consent.summary()
    h = _as(api, 13, consent=False)
    _consent(h, ai=True, voice=True)
    mid = consent.summary()
    assert mid["ai_allowed"] == before["ai_allowed"] + 1 and mid["voice_allowed"] == before["voice_allowed"] + 1
    _anon().delete("/farmer/consent", headers=h)
    after = consent.summary()
    assert after["ai_allowed"] == before["ai_allowed"] and after["withdrawn"] == before["withdrawn"] + 1
    body = api.get("/consents").json()           # the module's api client carries the admin token
    assert set(body["rows"][0]) == {"farmer_id", "ai", "voice", "action", "at", "version", "via"}
    assert "phone" not in json.dumps(body) and "message" not in json.dumps(body)


# keep this one LAST: /reset empties the shared fixture's farmers and plan
@needs_db
def test_reset_clears_consent_so_a_new_farmer_with_the_same_id_starts_unasked(api):
    h = _as(api, 14, consent=False)
    _consent(h, ai=True)
    assert _log(14)
    assert api.post("/reset").status_code == 200
    assert _log(14) == [] and consent.summary()["rows"] == []
