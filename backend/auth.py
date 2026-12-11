"""
auth.py -- who may call what.

Three kinds of caller, kept apart on purpose:
  * admin   one shared secret, env ADMIN_TOKEN, sent as "Authorization: Bearer ...". Every route that is not
            under /farmer/ requires it (default-deny: a route added later is protected without anyone remembering).
  * farmer  farmer id + 6-digit PIN -> a signed 12-hour token that is only good for GET /farmer/me. The PIN is
            stored as a salted scrypt hash, five wrong guesses lock that farmer for 15 minutes, and issuing a
            new PIN cancels every token issued under the old one.
  * nobody  /docs and /openapi.json (served by FastAPI itself).

If ADMIN_TOKEN is NOT set the admin routes stay open (local development), and the farmer routes refuse to work
(503): farmers must never be reachable on a backend whose admin routes are open by accident. Running with open
admin routes AND the farmer portal is possible only on purpose, with ADMIN_AUTH=off (demos, early pilots). While
that is set, anyone who can reach the backend can read all data, reset it, and issue a PIN for any farmer, which
means logging in as that farmer. Turn it back on (remove ADMIN_AUTH, set ADMIN_TOKEN) before real farmers use it.

Production fails closed: when FARMROUTE_ENV=production (or the host sets RENDER and FARMROUTE_ENV is not set to
something else) the backend refuses to start without ADMIN_TOKEN, refuses ADMIN_AUTH=off, and the guard itself answers
503 instead of letting a request through if either condition appears later. See startup_check().

Sensors: an ESP32 must not hold the admin token. Give each device its own key with SENSOR_KEYS="pool_id=key,pool_id=key"
(for example "room=...,4:2=..."). A device key is accepted only on POST /sensors/reading, and only for the pool_id it
is bound to, so a stolen device key cannot read data, change plans or post as another vehicle. The admin token is still
accepted on that route for operator tools and the simulator.

Known limits, deliberately not hidden: lockout is per farmer, so someone who knows an id can lock that farmer out
for 15 minutes (an admin re-issuing the PIN clears it); there is no per-IP limit because behind Render's proxy
every caller shares one address; tokens cannot be revoked one by one before they expire except by re-issuing
that farmer's PIN.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from fastapi import HTTPException, Request

from database import get_conn

TOKEN_TTL_S = 12 * 3600
MAX_FAILED = 5
LOCK_S = 15 * 60
PIN_DIGITS = 6
FARMER_PREFIX = "/farmer/"
PUBLIC_PATHS = frozenset({"/health", "/passport/verify"})   # uptime probes carry no token; a scanned lot passport carries its own signature
WHATSAPP_PUBLIC_PREFIXES = (   # Meta calls these itself: webhook verification + delivery events, and the safe config check
    "/api/whatsapp/webhook",
    "/webhook/whatsapp",
    "/api/whatsapp/health",
)
_SCRYPT_LEGACY = dict(n=2 ** 14, r=8, p=1, dklen=32)   # hashes stored as "scrypt$salt$dk" (no params in the string)
# New hashes: 2^12 by default (4x cheaper, 4 MB each). On a heavily throttled host set FARMROUTE_PIN_SCRYPT_LOG2N=10
# (16x cheaper than the original, 1 MB each). Old hashes carry their own cost, so changing this never breaks them.
_SCRYPT_LOG2N = min(14, max(8, int(os.environ.get("FARMROUTE_PIN_SCRYPT_LOG2N", "12") or 12)))
_SCRYPT = dict(n=2 ** _SCRYPT_LOG2N, r=8, p=1, dklen=32)
# A PIN is 6 digits, so the real brute-force protection is the 5-try / 15-minute lockout below, not the hash cost.

_process_secret = None


# ---------------------------------------------------------------- admin
SENSOR_PATH = "/sensors/reading"
MIN_SECRET_LEN = 16          # shortest sensor key accepted in production


def admin_configured() -> bool:
    return bool(os.environ.get("ADMIN_TOKEN", ""))


def admin_auth_off() -> bool:
    """ADMIN_AUTH=off: the operator chose open admin routes. The only way to combine them with the farmer portal."""
    return os.environ.get("ADMIN_AUTH", "on").strip().lower() == "off"


def is_production() -> bool:
    """FARMROUTE_ENV=production|prod, or (when FARMROUTE_ENV is unset) a host that sets RENDER, as Render does.
    FARMROUTE_ENV=development turns it off explicitly, for example on a staging copy."""
    env = os.environ.get("FARMROUTE_ENV", "").strip().lower()
    if env:
        return env in ("production", "prod")
    return os.environ.get("RENDER", "").strip().lower() in ("true", "1", "yes")


def startup_check() -> None:
    """Fail closed: a production backend must not come up with open admin routes. Called once at startup."""
    if not is_production():
        return
    problems = []
    if admin_auth_off():
        problems.append("ADMIN_AUTH=off opens every admin route")
    if not admin_configured():
        problems.append("ADMIN_TOKEN is not set")
    short = [pid for pid, key in sensor_keys().items() if len(key) < MIN_SECRET_LEN]
    if short:
        problems.append(f"SENSOR_KEYS has keys shorter than {MIN_SECRET_LEN} characters for: {', '.join(short)}")
    if problems:
        raise RuntimeError(
            "Refusing to start in production: " + "; ".join(problems) + ". Set ADMIN_TOKEN (a long random string) and remove "
            "ADMIN_AUTH=off, or set FARMROUTE_ENV=development if this is not a production deployment.")


def _bearer(request: Request):
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else None


def sensor_keys() -> dict:
    """SENSOR_KEYS="pool_id=key,pool_id=key" -> {pool_id: key}. Blank or malformed entries are ignored."""
    out = {}
    for part in os.environ.get("SENSOR_KEYS", "").split(","):
        pid, sep, key = part.partition("=")
        pid, key = pid.strip(), key.strip()
        if sep and pid and key:
            out[pid] = key
    return out


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _bearer_is_a_sensor_key(request: Request) -> bool:
    got = _bearer(request)
    if not got:
        return False
    return any([_same(got, key) for key in sensor_keys().values()])   # no early exit: same work for every key


def authorize_sensor(request: Request, pool_id: str) -> None:
    """Called by POST /sensors/reading once the body is parsed. A device key works only for its own pool_id.
    The admin token is accepted too (operator tools, the simulator). With no admin token configured outside
    production the routes are open anyway (local development), so nothing is checked."""
    if admin_auth_off() or not admin_configured():
        if is_production():
            raise HTTPException(503, "Admin authentication is not configured.")
        return
    got = _bearer(request)
    if got and _same(got, os.environ["ADMIN_TOKEN"]):
        return
    key = sensor_keys().get(pool_id)
    if got and key and _same(got, key):
        return
    raise HTTPException(403, "This key is not valid for that sensor pool.")


def admin_guard(request: Request) -> None:
    """App-wide dependency: everything except the farmer routes needs the admin token (when one is set)."""
    path = request.url.path
    if (
        path in PUBLIC_PATHS
        or path.startswith(FARMER_PREFIX)
        or any(path.startswith(p) for p in WHATSAPP_PUBLIC_PREFIXES)
    ):
        return
    expected = os.environ.get("ADMIN_TOKEN", "")
    if is_production() and (admin_auth_off() or not expected):
        raise HTTPException(503, "Admin authentication is not configured.")   # fail closed, never open
    if admin_auth_off() or not expected:
        return
    got = _bearer(request)
    if got and hmac.compare_digest(got.encode(), expected.encode()):
        return
    if path == SENSOR_PATH and _bearer_is_a_sensor_key(request):
        return                    # a device key: the route checks it against the reading's pool_id
    raise HTTPException(401, "Admin token required.", headers={"WWW-Authenticate": "Bearer"})


# ---------------------------------------------------------------- PINs
def generate_pin() -> str:
    return f"{secrets.randbelow(10 ** PIN_DIGITS):0{PIN_DIGITS}d}"


def hash_pin(pin: str) -> str:
    """New format: scrypt2$<log2 n>$salt$dk (the cost is stored, so it can change later without breaking old PINs)."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT)
    return f"scrypt2${_SCRYPT_LOG2N}${salt.hex()}${dk.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    """Accepts both the legacy format (scrypt$salt$dk, n=2^14) and the new one, so already-issued PINs keep working."""
    try:
        parts = stored.split("$")
        if parts[0] == "scrypt2":
            params, salt, dk = dict(_SCRYPT, n=2 ** int(parts[1])), parts[2], parts[3]
        else:
            params, salt, dk = _SCRYPT_LEGACY, parts[1], parts[2]
        got = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), **params)
        return hmac.compare_digest(got, bytes.fromhex(dk))
    except (ValueError, TypeError, IndexError):
        return False


_dummy_hash = None


def _dummy() -> str:
    """Hash checked when the farmer id is unknown, so 'no such farmer' and 'wrong PIN' take the same time."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_pin("000000")
    return _dummy_hash


def set_pin(conn, farmer_id: int) -> str:
    """Issues a fresh PIN (replacing any old one, clearing any lockout). Returns it once; only the hash is kept.
    The caller commits."""
    pin = generate_pin()
    conn.execute(
        "INSERT INTO farmer_credentials (farmer_id, pin_hash, failed_attempts, locked_until, created_at) "
        "VALUES (%s, %s, 0, 0, %s) ON CONFLICT (farmer_id) DO UPDATE SET pin_hash = EXCLUDED.pin_hash, "
        "failed_attempts = 0, locked_until = 0, created_at = EXCLUDED.created_at",
        (farmer_id, hash_pin(pin), time.time()))
    return pin


def set_pins_bulk(conn, farmer_ids) -> list:
    """Issues PINs for many farmers at once: hashes computed up front (in parallel threads), then ONE statement writes
    every row (unnest of arrays), so the cost is one database round trip however many farmers there are. Same result
    as calling set_pin() per farmer. The caller commits."""
    from concurrent.futures import ThreadPoolExecutor
    ids = [int(i) for i in farmer_ids]
    if not ids:
        return []
    pins = [generate_pin() for _ in ids]
    with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as pool:
        hashes = list(pool.map(hash_pin, pins))
    conn.execute(
        "INSERT INTO farmer_credentials (farmer_id, pin_hash, failed_attempts, locked_until, created_at) "
        "SELECT t.fid, t.h, 0, 0, %s FROM unnest(%s::int[], %s::text[]) AS t(fid, h) "
        "ON CONFLICT (farmer_id) DO UPDATE SET pin_hash = EXCLUDED.pin_hash, "
        "failed_attempts = 0, locked_until = 0, created_at = EXCLUDED.created_at",
        (time.time(), ids, hashes))
    return [{"farmer_id": fid, "pin": pin} for fid, pin in zip(ids, pins)]


# ---------------------------------------------------------------- tokens
def _key() -> bytes:
    global _process_secret
    env = os.environ.get("FARMROUTE_SECRET", "")
    if env:
        return env.encode()
    if _process_secret is None:       # tokens then stop working on restart, and across several workers
        _process_secret = secrets.token_bytes(32)
    return _process_secret


def fingerprint(pin_hash: str) -> str:
    return hashlib.sha256(pin_hash.encode()).hexdigest()[:12]


def make_token(farmer_id: int, pin_hash: str, ttl_s: int = TOKEN_TTL_S, now=None) -> str:
    body = base64.urlsafe_b64encode(json.dumps(
        {"f": farmer_id, "e": int((now or time.time()) + ttl_s), "k": fingerprint(pin_hash)}).encode()).decode()
    sig = hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def parse_token(token: str):
    """The payload if the signature is valid and the token has not expired, else None."""
    try:
        body, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(sig, hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()):
            return None
        payload = json.loads(base64.urlsafe_b64decode(body.encode()))
        return payload if payload["e"] > time.time() and isinstance(payload["f"], int) else None
    except (ValueError, KeyError, TypeError):
        return None


# ---------------------------------------------------------------- farmer login and identity
def _require_configured():
    if not (admin_configured() or admin_auth_off()):
        raise HTTPException(503, "Farmer access is disabled until ADMIN_TOKEN is set on the backend.")


def login(farmer_id: int, pin: str) -> str:
    _require_configured()
    now = time.time()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM farmer_credentials WHERE farmer_id = %s FOR UPDATE",
                           (farmer_id,)).fetchone()
        if row is None:
            verify_pin(pin, _dummy())
            raise HTTPException(401, "Wrong farmer ID or PIN.")
        if row["locked_until"] > now:
            raise HTTPException(429, "Too many wrong PINs. Try again later or ask your FPO for a new PIN.",
                                headers={"Retry-After": str(int(row["locked_until"] - now) + 1)})
        if verify_pin(pin, row["pin_hash"]):
            conn.execute("UPDATE farmer_credentials SET failed_attempts = 0, locked_until = 0 WHERE farmer_id = %s",
                         (farmer_id,))
            conn.commit()
            return make_token(farmer_id, row["pin_hash"])
        failed = row["failed_attempts"] + 1
        lock = failed >= MAX_FAILED
        conn.execute("UPDATE farmer_credentials SET failed_attempts = %s, locked_until = %s WHERE farmer_id = %s",
                     (0 if lock else failed, now + LOCK_S if lock else 0, farmer_id))
        conn.commit()
    if lock:
        raise HTTPException(429, "Too many wrong PINs. Try again later or ask your FPO for a new PIN.",
                            headers={"Retry-After": str(LOCK_S)})
    raise HTTPException(401, "Wrong farmer ID or PIN.")


def current_farmer(request: Request) -> int:
    """Dependency for farmer routes: the id inside a valid, still-current farmer token. Nothing else in the
    request (query, path, body) can choose which farmer's data comes back."""
    _require_configured()
    tok = _bearer(request)
    payload = parse_token(tok) if tok else None
    if payload is None:
        raise HTTPException(401, "Please log in again.", headers={"WWW-Authenticate": "Bearer"})
    with get_conn() as conn:
        row = conn.execute("SELECT pin_hash FROM farmer_credentials WHERE farmer_id = %s",
                           (payload["f"],)).fetchone()
    if row is None or not hmac.compare_digest(fingerprint(row["pin_hash"]), payload["k"]):
        raise HTTPException(401, "Please log in again.", headers={"WWW-Authenticate": "Bearer"})
    return payload["f"]
