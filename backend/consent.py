"""
consent.py -- what a farmer has agreed to, kept as an append-only log.

Two purposes, asked separately and never bundled:
  ai     the farmer's typed or spoken request for a change is read by an AI service (OpenRouter -> the model chosen
         in OPENROUTER_MODEL) to turn it into numbers. Without it the form still works: the form never reaches the AI.
  voice  speaking instead of typing. The phone browser's own online speech service hears the audio before the words
         reach us. Needs `ai`, because the words are only useful to the AI chat.

Every choice is a row (grant, decline or withdraw) with the notice version and a timestamp, and rows are never edited:
the farmer's current state is simply their newest row. A state only counts while its version is the current one,
so changing the notice (bump CURRENT_VERSION) asks everyone again.

Withdrawing also deletes that farmer's short chat memory (chat_context) at once.

What the AI is sent (chat_llm.build_messages): the farmer's message with long digit runs removed, and the current
quantity and ready/deadline hours. Never the farmer id, name, PIN, phone number, location or crop.
"""
import time

from fastapi import HTTPException

from database import get_conn

CURRENT_VERSION = "2026-12-v1"

NOTICE = {
    "version": CURRENT_VERSION,
    "purposes": [
        {"key": "ai", "what": "Your typed or spoken request, for example '100 kg less'.",
         "why": "An AI service reads it to work out the change you want. You always confirm before anything is sent to your FPO.",
         "shared_with": "An AI service (via OpenRouter). Your farmer ID, name, phone number and PIN are not sent.",
         "if_no": "You can still ask for changes with the form."},
        {"key": "voice", "what": "Your voice while you speak a request.",
         "why": "So you can speak instead of typing.",
         "shared_with": "Your phone browser's online speech service (on Chrome, Google). We never receive the audio, only the words.",
         "if_no": "You can type instead."},
    ],
    "kept": "Your last few chat messages are kept for 10 minutes so a follow-up makes sense. Withdrawing deletes them at once.",
    "withdraw": "You can withdraw at any time from Privacy in the app. This does not change your plan or payout.",
}


class ConsentError(HTTPException):
    pass


def _row(conn, farmer_id):
    return conn.execute("SELECT version, ai, voice, action, at, via FROM farmer_consent_log "
                        "WHERE farmer_id = %s ORDER BY id DESC LIMIT 1", (farmer_id,)).fetchone()


def _state(row) -> dict:
    """The farmer's current state from their newest row. A row from an older notice grants nothing."""
    current = row is not None and row["version"] == CURRENT_VERSION
    ai = bool(current and row["ai"])
    return {"version": CURRENT_VERSION, "decided": current, "ai": ai, "voice": bool(ai and row["voice"]),
            "action": row["action"] if row else None, "at": row["at"] if row else None, "via": row["via"] if row else None,
            "needs_renewal": bool(row is not None and not current and row["action"] == "grant" and row["ai"])}


def state(farmer_id: int) -> dict:
    with get_conn() as conn:
        return _state(_row(conn, farmer_id))


def ai_allowed(farmer_id: int) -> bool:
    return state(farmer_id)["ai"]


def record(farmer_id: int, version: str, ai: bool, voice: bool) -> dict:
    """The farmer's choice. ai=False is a recorded 'no' (they will not be asked again until the notice changes)."""
    if version != CURRENT_VERSION:
        raise HTTPException(409, "The privacy notice has changed. Please update the app and read it again.",
                            headers={"X-Consent-Code": "version"})
    voice = bool(voice and ai)
    with get_conn() as conn:
        conn.execute("INSERT INTO farmer_consent_log (farmer_id, version, ai, voice, action, at) "
                     "VALUES (%s, %s, %s, %s, %s, %s)",
                     (farmer_id, version, bool(ai), voice, "grant" if ai else "decline", time.time()))
        conn.commit()
        return _state(_row(conn, farmer_id))


def record_assisted(farmer_id: int) -> dict:
    """The farmer, with an operator beside them, said yes to the AI assistant reading what the operator types for
    them. Recorded like any other yes (so withdrawing it works the same) but marked via='operator'. Voice stays off:
    nothing the farmer says is sent to a speech service in this mode."""
    with get_conn() as conn:
        conn.execute("INSERT INTO farmer_consent_log (farmer_id, version, ai, voice, action, at, via) "
                     "VALUES (%s, %s, TRUE, FALSE, 'grant', %s, 'operator')", (farmer_id, CURRENT_VERSION, time.time()))
        conn.commit()
        return _state(_row(conn, farmer_id))


def withdraw(farmer_id: int) -> dict:
    """Withdraw everything, and delete the farmer's chat memory straight away."""
    with get_conn() as conn:
        conn.execute("INSERT INTO farmer_consent_log (farmer_id, version, ai, voice, action, at) "
                     "VALUES (%s, %s, FALSE, FALSE, 'withdraw', %s)", (farmer_id, CURRENT_VERSION, time.time()))
        conn.execute("DELETE FROM chat_context WHERE farmer_id = %s", (farmer_id,))
        conn.commit()
        return _state(_row(conn, farmer_id))


def summary() -> dict:
    """For the operator: how many farmers are in each state. Counts only; no phone numbers, names or messages."""
    with get_conn() as conn:
        rows = conn.execute("SELECT DISTINCT ON (farmer_id) farmer_id, version, ai, voice, action, at, via "
                            "FROM farmer_consent_log ORDER BY farmer_id, id DESC").fetchall()
        total = conn.execute("SELECT COUNT(*) AS n FROM farmers WHERE active").fetchone()["n"]
    states = [_state(r) | {"farmer_id": r["farmer_id"]} for r in rows]
    return {"version": CURRENT_VERSION, "active_farmers": total,
            "ai_allowed": sum(s["ai"] for s in states), "voice_allowed": sum(s["voice"] for s in states),
            "declined": sum(1 for s in states if s["decided"] and not s["ai"] and s["action"] == "decline"),
            "withdrawn": sum(1 for s in states if s["decided"] and s["action"] == "withdraw"),
            "needs_renewal": sum(s["needs_renewal"] for s in states),
            "not_asked": max(0, total - len(states)),
            "rows": [{k: s[k] for k in ("farmer_id", "ai", "voice", "action", "at", "version", "via")} for s in states]}
