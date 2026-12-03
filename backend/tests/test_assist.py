"""Assisted farmer mode: an FPO operator makes a request on a farmer's behalf. Same safeguards as the farmer's own:
read-back, the farmer's agreement, then the approval queue. The record says who did it and how the farmer agreed."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

import change_requests as cr
import consent
from database import get_conn
from test_change_requests import (ADMIN, _anon, _as, _form, _fresh_rate_limit, _reply, api, llm)  # noqa: F401  (fixtures)

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (a Postgres)")
HALF = '{"changes":[{"field":"qty_kg","mode":"scale","value":0.5}]}'


def _preview(api, farmer_id=1, operator="Meena", **body):
    body = body or _form(("qty_kg", "shift", -5))
    return api.post("/assist/preview", json={"farmer_id": farmer_id, "operator": operator, **body})


def _row(request_id):
    with get_conn() as conn:
        return conn.execute("SELECT * FROM change_requests WHERE id = %s", (request_id,)).fetchone()


# ---------------------------------------------------------------- pure
def test_read_back_is_built_from_the_numbers_not_the_models_words():
    cur = {"qty_kg": 400.0, "ready_hr": 6.0, "deadline_hr": 14.0, "active": True}
    assert cr.read_back(cur, {"qty_kg": 300.0}) == (
        "Please check: your FPO will be asked to change your quantity from 400 kg to 300 kg. "
        "Nothing changes until the FPO approves it. Is that right?")
    two = cr.read_back(cur, {"qty_kg": 300.0, "ready_hr": 7.5})
    assert "quantity from 400 kg to 300 kg; and change your ready time from 06:00 to 07:30" in two
    assert "take you out of the plan" in cr.read_back(cur, {"active": False})
    assert "put you back in the plan" in cr.read_back({**cur, "active": False}, {"active": True})


# ---------------------------------------------------------------- the happy path, with the form (no AI needed)
@needs_db
def test_operator_request_is_read_back_confirmed_and_marked_in_the_queue(api):
    r = _preview(api, 1, "Meena")
    body = r.json()
    assert r.status_code == 200 and body["status"] == "confirm" and body["assisted_by"] == "Meena"
    assert "Please check" in body["read_back"] and body["changes"][0]["field"] == "qty_kg"
    rid = body["request_id"]
    row = _row(rid)
    assert (row["status"], row["submitted_by"], row["assisted_by"], row["raw_text"]) == ("draft", "operator", "Meena", "[form]")

    out = api.post(f"/assist/{rid}/confirm", json={"how": "read_back_in_person"})
    assert out.status_code == 200 and out.json()["status"] == "pending" and out.json()["submitted_by"] == "operator"
    row = _row(rid)
    assert (row["status"], row["assist_how"]) == ("pending", "read_back_in_person") and row["assisted_at"] > 0

    queue = {q["id"]: q for q in api.get("/change-requests?status=pending").json()["requests"]}
    assert queue[rid]["submitted_by"] == "operator" and queue[rid]["assisted_by"] == "Meena"
    assert queue[rid]["assist_how"] == "read_back_in_person"
    h = _as(api, 1)
    mine = {q["id"]: q for q in _anon().get("/farmer/requests", headers=h).json()["requests"]}
    assert mine[rid]["submitted_by"] == "operator" and mine[rid]["assisted_by"] == "Meena", "the farmer can see who asked for them"


@needs_db
def test_an_operator_draft_is_not_the_farmers_to_confirm(api):
    rid = _preview(api, 2).json()["request_id"]
    h = _as(api, 2)
    assert [q["id"] for q in _anon().get("/farmer/requests", headers=h).json()["requests"]].count(rid) == 0
    r = _anon().post(f"/farmer/requests/{rid}/confirm", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "assisted_mismatch"
    assert _row(rid)["status"] == "draft"


@needs_db
def test_the_farmers_own_draft_cannot_be_sent_through_the_operator_path(api):
    h = _as(api, 3)
    rid = _anon().post("/farmer/chat", json=_form(("qty_kg", "shift", -5)), headers=h).json()["request_id"]
    r = api.post(f"/assist/{rid}/confirm", json={"how": "read_back_in_person"})
    assert r.status_code == 409 and r.json()["code"] == "assisted_mismatch"
    assert _row(rid)["status"] == "draft" and _row(rid)["submitted_by"] == "farmer"


@needs_db
def test_how_the_farmer_agreed_must_be_one_of_the_two_recorded_ways(api):
    rid = _preview(api, 4).json()["request_id"]
    assert api.post(f"/assist/{rid}/confirm", json={"how": "they nodded"}).status_code == 409
    assert _row(rid)["status"] == "draft"
    assert api.post(f"/assist/{rid}/confirm", json={"how": "read_back_by_phone"}).status_code == 200
    assert api.post(f"/assist/{rid}/confirm", json={"how": "read_back_by_phone"}).status_code == 409   # not twice
    assert _row(rid)["assist_how"] == "read_back_by_phone"


@needs_db
def test_cancelling_leaves_no_trace_and_only_drafts_can_be_cancelled(api):
    rid = _preview(api, 5).json()["request_id"]
    assert api.post(f"/assist/{rid}/cancel").status_code == 200 and _row(rid) is None
    rid2 = _preview(api, 5).json()["request_id"]
    api.post(f"/assist/{rid2}/confirm", json={"how": "read_back_in_person"})
    assert api.post(f"/assist/{rid2}/cancel").status_code == 404 and _row(rid2)["status"] == "pending"


@needs_db
def test_approval_still_needs_the_operator_and_keeps_who_and_how(api):
    rid = _preview(api, 6, "Ravi", **_form(("qty_kg", "shift", -10))).json()["request_id"]
    api.post(f"/assist/{rid}/confirm", json={"how": "read_back_by_phone"})
    before = api.get("/farmers").json()
    qty0 = next(f for f in before if f["id"] == 6)["qty_kg"]
    assert _row(rid)["status"] == "pending", "nothing is applied until it is approved"
    pv = api.post("/change-requests/preview", json={"ids": [rid]}).json()
    ok = api.post("/change-requests/approve", json={"ids": [rid], "base_plan_id": pv["base_plan_id"]})
    assert ok.status_code == 200
    row = _row(rid)
    assert (row["status"], row["assisted_by"], row["assist_how"]) == ("approved", "Ravi", "read_back_by_phone")
    assert next(f for f in api.get("/farmers").json() if f["id"] == 6)["qty_kg"] == pytest.approx(qty0 - 10, abs=0.1)   # quantities are kept to 0.1 kg


# ---------------------------------------------------------------- the AI path needs the farmer's yes
@needs_db
def test_free_text_for_a_farmer_who_has_not_agreed_is_refused_and_not_sent(api, llm):
    sent = llm()
    r = _preview(api, 7, message="half of my produce")
    assert r.status_code == 403 and r.json()["code"] == "consent_required"
    assert sent == [] and consent.state(7)["ai"] is False


@needs_db
def test_the_farmer_saying_yes_beside_the_operator_is_recorded_as_such(api, llm):
    sent = llm(_reply(HALF))
    r = _preview(api, 8, message="half of my produce", farmer_allows_ai=True)
    assert r.status_code == 200 and r.json()["status"] == "confirm" and len(sent) == 1
    st = consent.state(8)
    assert st["ai"] is True and st["via"] == "operator" and st["voice"] is False
    with get_conn() as conn:
        n = conn.execute("SELECT COUNT(*) AS n FROM farmer_consent_log WHERE farmer_id = 8").fetchone()["n"]
    assert n == 1
    llm(_reply(HALF))
    assert _preview(api, 8, message="half again").status_code == 200       # no need to ask twice
    assert _anon().get("/farmer/consent", headers=_as(api, 8, consent=False)).json()["ai"] is True
    # and it can be withdrawn like any other yes
    _anon().delete("/farmer/consent", headers=_as(api, 8, consent=False))
    assert _preview(api, 8, message="again").status_code == 403


@needs_db
def test_the_form_never_needs_the_farmers_ai_consent(api, llm):
    llm()
    assert consent.state(9)["ai"] is False
    assert _preview(api, 9).json()["status"] == "confirm"


@needs_db
def test_what_the_model_is_sent_for_an_assisted_message_has_no_ids(api, llm):
    sent = llm(_reply(HALF))
    _preview(api, 10, message="call me on 98765 43210, half of the tomatoes", farmer_allows_ai=True)
    blob = str(sent)
    assert "98765" not in blob and "farmer_id" not in blob


# ---------------------------------------------------------------- guard rails
@needs_db
def test_the_operator_must_say_who_they_are(api):
    assert api.post("/assist/preview", json={"farmer_id": 1, **_form(("qty_kg", "shift", -5))}).status_code == 422
    assert _preview(api, 1, operator="   ").status_code == 422
    assert _preview(api, 1, operator=" Meena ").json()["assisted_by"] == "Meena"


@needs_db
def test_unknown_farmer_closed_window_and_invalid_numbers_are_refused_plainly(api):
    assert _preview(api, 9999).status_code == 404
    bad = _preview(api, 11, **_form(("qty_kg", "set", 999999)))
    assert bad.status_code == 200 and bad.json()["status"] == "invalid"
    api.put("/change-window", json={"is_open": False})
    try:
        assert _preview(api, 11).status_code == 409
        rid = None
    finally:
        api.put("/change-window", json={"is_open": True})
    rid = _preview(api, 11).json()["request_id"]
    api.put("/change-window", json={"is_open": False})
    try:
        assert api.post(f"/assist/{rid}/confirm", json={"how": "read_back_in_person"}).status_code == 409
    finally:
        api.put("/change-window", json={"is_open": True})


@needs_db
def test_assist_endpoints_are_for_operators_only(api):
    h = _as(api, 12)
    for call in (lambda: _anon().get("/assist/farmer/12", headers=h),
                 lambda: _anon().post("/assist/preview", json={"farmer_id": 12, "operator": "x", **_form(("qty_kg", "shift", -1))}, headers=h),
                 lambda: _anon().post("/assist/1/confirm", json={"how": "read_back_in_person"}, headers=h),
                 lambda: _anon().post("/assist/1/cancel", headers=h),
                 lambda: _anon().get("/assist/farmer/12")):
        assert call().status_code == 401


@needs_db
def test_the_lookup_shows_current_numbers_and_consent_but_no_phone_or_pin(api):
    out = api.get("/assist/farmer/13").json()
    assert set(out) == {"farmer_id", "crop", "active", "current", "window_open", "published_plan_id", "waiting", "ai_allowed"}
    assert set(out["current"]) == {"qty", "ready", "deadline"} and out["current"]["qty"].endswith(" kg")
    assert api.get("/assist/farmer/99999").status_code == 404


@needs_db
def test_an_operator_draft_does_not_disturb_the_farmers_waiting_requests(api):
    h = _as(api, 14)
    rid = _anon().post("/farmer/chat", json=_form(("qty_kg", "shift", -3)), headers=h).json()["request_id"]
    _anon().post(f"/farmer/requests/{rid}/confirm", headers=h)
    op = _preview(api, 14, **_form(("ready_hr", "shift", 1))).json()["request_id"]
    api.post(f"/assist/{op}/confirm", json={"how": "read_back_in_person"})
    waiting = api.get("/assist/farmer/14").json()["waiting"]
    assert {w["id"] for w in waiting} >= {rid, op}
    assert {w["submitted_by"] for w in waiting} >= {"farmer", "operator"}


@needs_db
def test_the_app_restarts_while_a_farmer_has_two_requests_waiting(api):
    """Regression: init_db used to re-create a one-pending-per-farmer index before dropping it, so startup failed on
    any database where a farmer had several waiting requests (which the app allows)."""
    from database import init_db
    ids = [_preview(api, 15, **_form(("qty_kg", "shift", -2 - i))).json()["request_id"] for i in range(2)]
    # the second preview replaced the first draft (one live draft), so confirm one, then make and confirm another
    api.post(f"/assist/{ids[1]}/confirm", json={"how": "read_back_in_person"})
    other = _preview(api, 15, **_form(("ready_hr", "shift", 1))).json()["request_id"]
    api.post(f"/assist/{other}/confirm", json={"how": "read_back_in_person"})
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM change_requests WHERE farmer_id = 15 AND status = 'pending'").fetchone()["n"] == 2
    init_db()          # must not raise


@needs_db
@pytest.mark.parametrize("structured,field", [
    ({"changes": [{"field": "ready_hr", "mode": "at", "clock": "06:30"}]}, "ready_hr"),     # exactly what the console form sends
    ({"changes": [{"field": "deadline_hr", "mode": "shift", "value": -1.0}]}, "deadline_hr"),
    ({"changes": [{"field": "qty_kg", "mode": "set", "value": 250.0}]}, "qty_kg"),
    ({"participation": "cancel"}, "active"),
])
def test_the_shapes_the_console_form_sends_are_accepted(api, structured, field):
    r = api.post("/assist/preview", json={"farmer_id": 16, "operator": "Meena", "structured": structured})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "confirm" and r.json()["changes"][0]["field"] == field
    api.post(f"/assist/{r.json()['request_id']}/cancel")
