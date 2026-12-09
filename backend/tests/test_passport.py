"""Signed lot passport (passport.py): signing, tampering, scope of the record, and the public verify route."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import auth
import passport
from fastapi import HTTPException

CARD = {"farmer_id": 7, "crop": "tomato", "qty_kg": 581.94, "status": "hauled",
        "trip": {"pickup_eta": "06:30", "vehicle_type": "mini_truck", "mandis": [{"id": 3, "lat": 1, "lng": 2}]},
        "payout": {"total_inr": 9622}, "fpo_phone": "+919800000000"}


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setenv("FARMROUTE_SECRET", "a-long-random-secret-for-tests")
    return monkeypatch


def test_lot_holds_only_the_lot_facts():
    lot = passport.lot_from_card(CARD, 12)
    assert lot == {"v": 1, "lot": "L12-7", "plan": 12, "farmer": 7, "crop": "tomato", "kg": 581.9,
                   "pickup": "06:30", "veh": "mini_truck", "mandi": [3]}
    assert "payout" not in lot and "fpo_phone" not in lot and "phone" not in str(lot)


def test_only_a_hauled_lot_gets_a_passport():
    assert passport.lot_from_card({**CARD, "status": "farmgate", "trip": None}, 12) is None
    assert passport.lot_from_card({"farmer_id": 7, "status": "withdrawn"}, 12) is None
    assert passport.lot_from_card(None, 12) is None


def test_sign_and_verify_round_trip_and_same_plan_gives_the_same_qr(secret):
    lot = passport.lot_from_card(CARD, 12)
    token = passport.sign(lot)
    assert passport.verify(token) == lot
    assert passport.sign(lot) == token
    assert len(token) < 220                      # small enough for a comfortable QR


def test_tampering_is_rejected(secret):
    token = passport.sign(passport.lot_from_card(CARD, 12))
    body, tag = token.rsplit(".", 1)
    forged = passport._b64e(passport._b64d(body).replace(b"581.9", b"999.9"))
    assert passport.verify(forged + "." + tag) is None            # edited quantity, old tag
    assert passport.verify(body + "." + passport._b64e(b"x" * 16)) is None
    for junk in ("", ".", "abc", "a.b", body, body + ".", "\u00e9.\u00e9", token + "extra"):
        assert passport.verify(junk) is None


def test_other_secret_cannot_verify(secret):
    token = passport.sign(passport.lot_from_card(CARD, 12))
    secret.setenv("FARMROUTE_SECRET", "a-different-long-secret-value")
    assert passport.verify(token) is None


def test_farmer_login_token_and_passport_token_are_not_interchangeable(secret):
    farmer_token = auth.make_token(7, "scrypt$hash")
    assert passport.verify(farmer_token) is None
    assert auth.parse_token(passport.sign(passport.lot_from_card(CARD, 12))) is None


def test_issuing_needs_a_real_secret(monkeypatch):
    monkeypatch.delenv("FARMROUTE_SECRET", raising=False)
    with pytest.raises(HTTPException) as e:
        passport.require_secret()
    assert e.value.status_code == 503


def test_is_current_follows_the_published_plan():
    lot = passport.lot_from_card(CARD, 12)
    cards = {"7": CARD}
    assert passport.is_current(lot, 12, cards)
    assert not passport.is_current(lot, 13, cards)                                   # a newer plan was published
    assert not passport.is_current(lot, None, cards)                                 # nothing published
    assert not passport.is_current(lot, 12, {"7": {**CARD, "qty_kg": 400}})          # quantity changed
    assert not passport.is_current(lot, 12, {"7": {**CARD, "status": "farmgate", "trip": None}})


def test_page_escapes_every_value_and_states_its_limits():
    lot = passport.lot_from_card({**CARD, "crop": "<script>alert(1)</script>"}, 12)
    html_text = passport.page(lot, True)
    assert "<script>alert" not in html_text and "&lt;script&gt;" in html_text
    assert "does not prove where the produce was grown" in html_text
    assert "Not valid" in passport.page(None, None)
    assert "Not current" in passport.page(lot, False)


def test_verify_route_is_public_and_needs_no_database(secret):
    from fastapi.testclient import TestClient
    import main
    secret.setenv("ADMIN_TOKEN", "admin-secret")                     # admin routes closed, this one stays open
    c = TestClient(main.app)
    token = passport.sign(passport.lot_from_card(CARD, 12))
    ok = c.get("/passport/verify", params={"t": token, "format": "json"})
    assert ok.status_code == 200 and ok.json()["valid"] is True and ok.json()["lot"]["lot"] == "L12-7"
    assert "Signature valid" in c.get("/passport/verify", params={"t": token}).text
    bad = c.get("/passport/verify", params={"t": token[:-2] + "AA", "format": "json"})
    assert bad.status_code == 400 and bad.json()["valid"] is False
    assert c.get("/passport/verify").status_code == 400
    assert c.get("/passports").status_code == 401                    # the printing list is admin only
