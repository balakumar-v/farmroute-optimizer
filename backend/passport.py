"""
passport.py -- the signed lot passport: a QR code a farmer can show at the mandi.

What it is: a small signed record of ONE planned lot (plan id, farmer id, crop, quantity, vehicle, planned pickup,
destination mandis). The QR holds a link to GET /passport/verify?t=<token>; whoever scans it sees the record and whether
its signature is valid and whether it still matches the plan the FPO has published.

How it is signed: HMAC-SHA256 over the record with the backend's FARMROUTE_SECRET (a different message prefix from the
farmer login tokens, so one kind of token can never pass as the other), the tag cut to 128 bits to keep the QR small.
Nothing is stored: the token IS the record, so a stolen database holds no passports and the same published plan always
gives the same QR.

What it proves: this lot was planned by this FarmRoute backend and the record has not been altered since. What it does
NOT prove: where the produce was grown, its quality, or that it is the physical lot on the truck. There are no phone
numbers, names or payouts in it, only the facts above and the farmer id.

FARMROUTE_SECRET must be set (not the random per-process fallback), or every printed QR would stop verifying at the next
restart. require_secret() refuses to issue until it is.
"""
import base64
import hashlib
import hmac
import html
import json
import os

from fastapi import HTTPException

DOMAIN = b"farmroute-lot-passport-v1:"
TAG_BYTES = 16
VERIFY_PATH = "/passport/verify"
_REQUIRED = ("v", "lot", "plan", "farmer", "crop", "kg")


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def require_secret() -> None:
    if not os.environ.get("FARMROUTE_SECRET", ""):
        raise HTTPException(503, "Passports need FARMROUTE_SECRET set on the backend, or they would stop verifying at the next restart.")


def _key() -> bytes:
    import auth
    return auth._key()


def _tag(body: str) -> bytes:
    return hmac.new(_key(), DOMAIN + body.encode(), hashlib.sha256).digest()[:TAG_BYTES]


def lot_from_card(card: dict, plan_id: int):
    """The record for a farmer's lot, or None when the farmer's produce is not on a planned trip."""
    trip = (card or {}).get("trip")
    if not card or card.get("status") != "hauled" or not trip:
        return None
    fid = int(card["farmer_id"])
    return {"v": 1, "lot": f"L{plan_id}-{fid}", "plan": int(plan_id), "farmer": fid, "crop": str(card["crop"]),
            "kg": round(float(card["qty_kg"]), 1), "pickup": trip.get("pickup_eta"), "veh": trip.get("vehicle_type"),
            "mandi": [m["id"] for m in trip.get("mandis", [])]}


def sign(lot: dict) -> str:
    body = _b64e(json.dumps(lot, sort_keys=True, separators=(",", ":")).encode())
    return f"{body}.{_b64e(_tag(body))}"


def verify(token: str):
    """The record if the signature is valid, else None. Never raises on bad input."""
    try:
        body, tag = token.rsplit(".", 1)
        if not hmac.compare_digest(_b64d(tag), _tag(body)):
            return None
        lot = json.loads(_b64d(body))
    except Exception:       # noqa: BLE001  any malformed token is simply "not valid"
        return None
    if not isinstance(lot, dict) or lot.get("v") != 1 or any(k not in lot for k in _REQUIRED):
        return None
    return lot


def issue(lot: dict) -> dict:
    token = sign(lot)
    return {"lot_id": lot["lot"], "token": token, "verify_path": f"{VERIFY_PATH}?t={token}", "lot": lot}


def is_current(lot: dict, published_plan_id, cards: dict) -> bool:
    """True while the lot is still on the plan the FPO has published and nothing about it has changed."""
    if published_plan_id != lot["plan"]:
        return False
    now = lot_from_card((cards or {}).get(str(lot["farmer"])), published_plan_id)
    return now is not None and now == lot


def _row(label: str, value) -> str:
    return f"<tr><th>{html.escape(label)}</th><td>{html.escape(str(value))}</td></tr>"


def page(lot, current) -> str:
    """The page a scan opens. Plain HTML, every value escaped."""
    css = ("body{font:16px/1.45 system-ui,sans-serif;margin:0;padding:20px;max-width:520px;margin-inline:auto;color:#14231B}"
           "h1{font-size:22px;margin:0 0 4px}.ok{color:#1E6B45}.bad{color:#B3261E}.warn{color:#8A5A00}"
           "table{border-collapse:collapse;width:100%;margin:14px 0}th{text-align:left;color:#566074;font-weight:600;padding:6px 10px 6px 0}"
           "td{padding:6px 0}small{color:#566074;display:block;margin-top:14px}")
    head = f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><meta name=robots content=noindex><title>Farmroute lot passport</title><style>{css}</style>"
    if lot is None:
        return head + ("<h1 class=bad>Not valid</h1><p>This code could not be verified. It may be damaged, copied wrongly, or not made by Farmroute. "
                       "Do not rely on it.</p>")
    state = ("<p class=ok><b>Current:</b> this lot is still on the published plan.</p>" if current else
             "<p class=warn><b>Not current:</b> the plan has changed or been withdrawn since this was issued. Ask the FPO.</p>" if current is False else
             "<p class=warn>Could not check against the latest plan right now.</p>")
    rows = "".join([_row("Lot", lot["lot"]), _row("Farmer ID", lot["farmer"]), _row("Crop", lot["crop"]), _row("Quantity", f"{lot['kg']} kg"),
                    _row("Vehicle", lot.get("veh") or "-"), _row("Planned pickup", (lot.get("pickup") or "-") + " from plan start"),
                    _row("Destination mandi", ", ".join(str(m) for m in lot.get("mandi", [])) or "-")])
    return (head + f"<h1 class=ok>Signature valid</h1><p>Signed by the Farmroute backend; the record has not been altered.</p>{state}<table>{rows}</table>"
            "<small>This shows the lot Farmroute planned. It does not prove where the produce was grown, its quality, or that it is the physical lot on the truck.</small>")
