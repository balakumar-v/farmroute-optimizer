"""
database.py
------------
Plain psycopg (v3), no ORM. Postgres (Neon in deployment). The connection
string comes from the DATABASE_URL environment variable -- see .env.example.
"""

import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS farmers (
    id SERIAL PRIMARY KEY,
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    crop TEXT NOT NULL,
    qty_kg DOUBLE PRECISION NOT NULL,
    ready_hr DOUBLE PRECISION NOT NULL,
    deadline_hr DOUBLE PRECISION NOT NULL,
    needs_refrigeration INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS vehicles (
    id SERIAL PRIMARY KEY,
    type_name TEXT NOT NULL,
    capacity_kg DOUBLE PRECISION NOT NULL,
    refrigerated INTEGER NOT NULL,
    fixed_cost DOUBLE PRECISION NOT NULL,
    per_km_cost DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS markets (
    id SERIAL PRIMARY KEY,
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    price TEXT NOT NULL,        -- JSON: {crop: inr_per_kg}
    capacity_kg TEXT NOT NULL   -- JSON: {crop: kg_absorbable}
);

-- available_at_hr is deliberately NOT stored here: it's per-run mutable
-- state for the algorithm, not a stored fact about a vehicle. Fresh
-- Vehicle objects (available_at_hr=0.0) are built from these rows on
-- every /plan/compute call.

CREATE TABLE IF NOT EXISTS plan_runs (
    id SERIAL PRIMARY KEY,
    created_at TEXT NOT NULL,
    input_snapshot TEXT NOT NULL,              -- JSON
    result_integrated_logistics_optimization TEXT NOT NULL, -- JSON {pools, summary}
    result_individual_transport TEXT NOT NULL, -- JSON {pools, summary}
    result_proximity_pooling TEXT NOT NULL,    -- JSON {pools, summary}
    result_ilo_trace TEXT,                     -- JSON {pool_id: {crop_allocations}} or NULL;
                                               -- run_ilo_v2(..., return_trace=True)'s per-crop
                                               -- market-allocation edges. Used by
                                               -- visualization_adapter.py for exact per-market
                                               -- kg breakdowns.
    result_realistic_baselines TEXT            -- JSON from baselines_v3.py (farm-gate / self-haul /
                                               -- neighbour pooling + farm-gate-valued summaries).
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    id SERIAL PRIMARY KEY,
    pool_id TEXT NOT NULL,
    temperature DOUBLE PRECISION NOT NULL,
    humidity DOUBLE PRECISION NOT NULL,
    timestamp DOUBLE PRECISION NOT NULL
);

-- Road-km matrix between every farmer/market of a scenario (see roads.py plan_distance_model).
CREATE TABLE IF NOT EXISTS road_matrices (
    key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    profile TEXT NOT NULL,
    points TEXT NOT NULL,      -- JSON [[lat, lng], ...] (rounded, sorted): row/column order of dist
    dist TEXT NOT NULL,        -- JSON square matrix of road km (null = no route)
    ratio DOUBLE PRECISION NOT NULL,
    created_at TEXT NOT NULL
);

-- Real-road geometry cache (see roads.py). Deliberately NOT cleared by /reset:
-- it is keyed by stop coordinates, so it stays valid across plans and scenarios.
CREATE TABLE IF NOT EXISTS road_routes (
    key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    profile TEXT NOT NULL,
    legs TEXT NOT NULL,        -- JSON [{coordinates, distanceKm, offRoadKm}, ...]
    created_at TEXT NOT NULL
);

-- Farmer portal. PINs are stored only as salted hashes. One row per farmer id.
CREATE TABLE IF NOT EXISTS farmer_credentials (
    farmer_id INTEGER PRIMARY KEY,
    pin_hash TEXT NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until DOUBLE PRECISION NOT NULL DEFAULT 0,   -- unix seconds; 0 = not locked
    created_at DOUBLE PRECISION NOT NULL
);

-- The one plan farmers can see, as ready-made per-farmer cards (so a farmer's request reads one card and never
-- touches the plan itself). A single row (id = 1).
CREATE TABLE IF NOT EXISTS published_plan (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    plan_id INTEGER NOT NULL,
    previous_plan_id INTEGER,
    published_at TEXT NOT NULL,
    cards TEXT NOT NULL      -- JSON: {farmer_id: card}
);

-- Farmer phone numbers for SMS / WhatsApp updates. A number is stored only after the farmer typed back a code sent to it.
CREATE TABLE IF NOT EXISTS farmer_phones (
    farmer_id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL,                  -- E.164, e.g. +919876543210
    lang TEXT NOT NULL DEFAULT 'en',      -- language of the messages (en, te, hi, ta)
    verified_at DOUBLE PRECISION NOT NULL
);

-- One pending code per farmer. Only a keyed digest of the code is kept.
CREATE TABLE IF NOT EXISTS phone_otps (
    farmer_id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL,
    lang TEXT NOT NULL DEFAULT 'en',
    digest TEXT NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    sent_at DOUBLE PRECISION NOT NULL,
    window_start DOUBLE PRECISION NOT NULL,   -- start of the current hour for the send limit
    send_count INTEGER NOT NULL DEFAULT 1
);

-- Every SMS / WhatsApp attempt (no phone numbers and no message text are stored here).
CREATE TABLE IF NOT EXISTS notification_log (
    id BIGSERIAL PRIMARY KEY,
    farmer_id INTEGER NOT NULL,
    channel TEXT NOT NULL,                -- sms | whatsapp
    kind TEXT NOT NULL,                   -- otp | update | changed | welcome
    ok BOOLEAN NOT NULL,
    detail TEXT NOT NULL,
    plan_id INTEGER,
    created_at DOUBLE PRECISION NOT NULL
);

-- Web Push subscriptions (push.py): one row per browser/phone. endpoint is the push service URL, unique per browser.
CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint TEXT PRIMARY KEY,
    farmer_id INTEGER NOT NULL,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    lang TEXT NOT NULL DEFAULT 'en',
    created_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS push_subscriptions_farmer ON push_subscriptions (farmer_id);

-- Idempotency keys for farmer requests captured while the phone was offline.
CREATE TABLE IF NOT EXISTS offline_request_sync (
    farmer_id INTEGER NOT NULL,
    client_request_id TEXT NOT NULL,
    request_id BIGINT,
    created_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (farmer_id, client_request_id)
);

-- Offline requests that need operator attention after a stale-plan or validation conflict.
CREATE TABLE IF NOT EXISTS offline_request_conflicts (
    id BIGSERIAL PRIMARY KEY,
    farmer_id INTEGER NOT NULL,
    client_request_id TEXT NOT NULL,
    submitted_at DOUBLE PRECISION NOT NULL,
    structured TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    UNIQUE (farmer_id, client_request_id)
);

-- WhatsApp Cloud API webhook status events (sent, delivered, read, failed).
CREATE TABLE IF NOT EXISTS whatsapp_delivery_statuses (
    id BIGSERIAL PRIMARY KEY,
    message_id TEXT NOT NULL,
    status TEXT NOT NULL,
    recipient_id TEXT,
    error_code INTEGER,
    error_message TEXT,
    timestamp DOUBLE PRECISION NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    CONSTRAINT uniq_wa_msg_status UNIQUE (message_id, status)
);

-- Farmer change requests (see change_requests.py). A farmer's chat message becomes a 'draft'; the farmer's tap on
-- Confirm makes it 'pending'; the admin then approves or rejects it. Nothing here touches the farmers table until
-- the admin approves. JSON columns follow the rest of this file (TEXT holding JSON).
CREATE TABLE IF NOT EXISTS change_requests (
    id BIGSERIAL PRIMARY KEY,
    farmer_id INTEGER NOT NULL,
    raw_text TEXT NOT NULL,        -- what the farmer typed ('[form]' when they used the form instead)
    parsed TEXT NOT NULL,          -- JSON: the validated ChangeParse (what the LLM / form said)
    current TEXT NOT NULL,         -- JSON: the farmer's qty_kg / ready_hr / deadline_hr when the request was made
    proposed TEXT NOT NULL,        -- JSON: the new absolute values, only the fields that change
    status TEXT NOT NULL,          -- draft | pending | approved | rejected | superseded | expired | withdrawn
    reason_code TEXT,              -- set when rejected
    applied_plan_id INTEGER,       -- the plan that applied it, when approved
    created_at DOUBLE PRECISION NOT NULL,
    decided_at DOUBLE PRECISION,
    decided_by TEXT
);
-- One live draft and one pending request per farmer: a newer one replaces the older.
-- (There used to be a one-pending-request-per-farmer index here. It is dropped below, and creating it first made
-- startup fail on any database where a farmer had two waiting requests, which the app allows.)
CREATE UNIQUE INDEX IF NOT EXISTS change_requests_one_draft ON change_requests (farmer_id) WHERE status = 'draft';

-- Whether farmers may send change requests right now (the admin closes it when dispatch starts). A single row
-- (id = 1); no row means open.
CREATE TABLE IF NOT EXISTS change_window (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    is_open BOOLEAN NOT NULL
);

-- Change-request chat additions.
-- A farmer may have several requests waiting at once: drop the old one-pending index.
DROP INDEX IF EXISTS change_requests_one_pending;
-- Cancelling participation keeps the farmer's row and marks them out of the plan (rejoining flips it back).
ALTER TABLE farmers ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT TRUE;
-- server clock (Unix seconds) when a sensor reading arrived: lets a plan compute use only a FRESH ESP32 reading
ALTER TABLE sensor_readings ADD COLUMN IF NOT EXISTS received_at DOUBLE PRECISION;
-- What this one farmer's own trader offered (Rs/kg), set when an admin approves a 'join the pool' request. NULL = use the
-- assumed doorstep price. It prices only this farmer's doorstep sale; nobody else's price reads it.
ALTER TABLE farmers ADD COLUMN IF NOT EXISTS trader_quote_per_kg DOUBLE PRECISION;
-- The calendar date that hour 0 of the plan means, so "tomorrow 6 AM" can become an hour. NULL = the day the plan
-- was published.
ALTER TABLE change_window ADD COLUMN IF NOT EXISTS plan_day TEXT;
-- The last few chat turns of a farmer, so a follow-up answer has its question. Short-lived (see change_requests.py).
CREATE TABLE IF NOT EXISTS chat_context (
    farmer_id INTEGER PRIMARY KEY,
    turns TEXT NOT NULL,              -- JSON: [{"role": "user" | "assistant", "content": "..."}]
    updated_at DOUBLE PRECISION NOT NULL
);
-- What each farmer agreed to (consent.py). Append-only: a farmer's state is their newest row; rows are never edited.
CREATE TABLE IF NOT EXISTS farmer_consent_log (
    id BIGSERIAL PRIMARY KEY,
    farmer_id INTEGER NOT NULL,
    version TEXT NOT NULL,            -- the privacy notice they saw
    ai BOOLEAN NOT NULL,              -- AI may read their typed or spoken requests
    voice BOOLEAN NOT NULL,           -- the browser's speech service may hear them (only with ai)
    action TEXT NOT NULL,             -- grant | decline | withdraw
    at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS farmer_consent_log_farmer ON farmer_consent_log (farmer_id, id DESC);
-- Assisted farmer mode: an FPO operator can make a request on a farmer's behalf (change_requests.py).
-- Who made it, and how the farmer agreed, stay on the row for the audit trail.
ALTER TABLE change_requests ADD COLUMN IF NOT EXISTS submitted_by TEXT NOT NULL DEFAULT 'farmer';   -- farmer | operator
ALTER TABLE change_requests ADD COLUMN IF NOT EXISTS assisted_by TEXT;           -- the operator's name, when submitted_by = operator
ALTER TABLE change_requests ADD COLUMN IF NOT EXISTS assist_how TEXT;            -- read_back_in_person | read_back_by_phone
ALTER TABLE change_requests ADD COLUMN IF NOT EXISTS assisted_at DOUBLE PRECISION;   -- when the farmer agreed to the read-back
-- A consent row may be recorded by an operator while the farmer is present (still the farmer's yes, said aloud).
ALTER TABLE farmer_consent_log ADD COLUMN IF NOT EXISTS via TEXT NOT NULL DEFAULT 'farmer';          -- farmer | operator
-- Cold chain (coldchain.py): per-vehicle temperature watch on the published plan, and what the operator decided.
CREATE INDEX IF NOT EXISTS sensor_readings_pool_time ON sensor_readings (pool_id, received_at);
CREATE TABLE IF NOT EXISTS cold_chain_limits (            -- the FPO's own safe-temperature limit per crop (defaults live in code)
    crop TEXT PRIMARY KEY,
    max_c DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS cold_chain_incidents (
    id BIGSERIAL PRIMARY KEY,
    plan_id INTEGER NOT NULL,
    vehicle_id INTEGER NOT NULL,
    kind TEXT NOT NULL,               -- excursion | stale_sensor | sensor_fault
    severity TEXT NOT NULL,           -- warning | critical
    status TEXT NOT NULL,             -- open | escalated | approved | rejected | resolved
    opened_at DOUBLE PRECISION NOT NULL,
    last_seen_at DOUBLE PRECISION NOT NULL,
    farmer_ids TEXT NOT NULL,         -- JSON array: farmers whose produce is on the vehicle
    details TEXT NOT NULL,            -- JSON: readings, exposure, load, recommendations, explanation
    decided_by TEXT,
    decided_at DOUBLE PRECISION,
    decision_note TEXT,
    reason_code TEXT
);
CREATE INDEX IF NOT EXISTS cold_chain_incidents_lookup ON cold_chain_incidents (plan_id, vehicle_id, kind, id DESC);
CREATE TABLE IF NOT EXISTS cold_chain_incident_events (   -- the incident's history: append-only
    id BIGSERIAL PRIMARY KEY,
    incident_id BIGINT NOT NULL,
    at DOUBLE PRECISION NOT NULL,
    actor TEXT NOT NULL,              -- system | an operator's name
    action TEXT NOT NULL,             -- detected | worsened | auto_resolved | approve | reject | escalate | ai_summary
    note TEXT
);
CREATE INDEX IF NOT EXISTS cold_chain_events_incident ON cold_chain_incident_events (incident_id, id);
"""


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Put your Neon connection string in "
            "backend/.env (see .env.example) and start uvicorn with --env-file .env."
        )
    return url


@contextmanager
def get_conn():
    # dict_row: rows are dicts, so r["id"] works exactly like sqlite3.Row did.
    # No autocommit: callers commit explicitly; closing without commit rolls back.
    # prepare_threshold=None: no server-side prepared statements, which is the
    # safe setting behind Neon's pooled (PgBouncer) endpoint.
    conn = psycopg.connect(
        _database_url(), row_factory=dict_row, connect_timeout=15, prepare_threshold=None
    )
    try:
        yield conn
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.execute(SCHEMA)
        # Upgrade installations created before offline request IDs became transaction reservations.
        conn.execute("ALTER TABLE offline_request_sync ALTER COLUMN request_id DROP NOT NULL")
        conn.commit()
