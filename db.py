"""SQLite connection and schema for SkillSwap."""
import os
import sqlite3
import threading

DB_PATH = os.environ.get("SKILLSWAP_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "skillswap.db"))

# One process-wide lock: every write goes through it, so two requests can
# never book the same slot or spend the same credit at once.
WRITE_LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    tagline     TEXT NOT NULL,
    color       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS offers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    mentor_id   TEXT NOT NULL REFERENCES members(id),
    title       TEXT NOT NULL,
    category    TEXT NOT NULL,
    level       TEXT NOT NULL CHECK (level IN ('Beginner','Intermediate','Advanced')),
    duration    INTEGER NOT NULL CHECK (duration IN (30, 60)),
    cost        INTEGER NOT NULL CHECK (cost BETWEEN 1 AND 5),
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS slots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    offer_id    INTEGER NOT NULL REFERENCES offers(id),
    start_ms    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    id            TEXT PRIMARY KEY,
    slot_id       INTEGER NOT NULL REFERENCES slots(id),
    offer_id      INTEGER NOT NULL REFERENCES offers(id),
    learner_id    TEXT NOT NULL REFERENCES members(id),
    mentor_id     TEXT NOT NULL REFERENCES members(id),
    start_ms      INTEGER NOT NULL,
    end_ms        INTEGER NOT NULL,
    cost          INTEGER NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('Booked','Completed','Cancelled')),
    created_at    INTEGER NOT NULL,
    cancelled_at  INTEGER,
    refund        INTEGER,
    completed_at  INTEGER,
    rating        INTEGER CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
    rated_at      INTEGER
);

-- Database-level guarantee: one live (Booked/Completed) booking per slot.
CREATE UNIQUE INDEX IF NOT EXISTS one_learner_per_slot
    ON bookings(slot_id) WHERE status IN ('Booked','Completed');

-- account_id is a member id, or 'POOL' (the escrow that holds booked credits).
CREATE TABLE IF NOT EXISTS ledger (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  TEXT NOT NULL,
    type        TEXT NOT NULL,
    amount      INTEGER NOT NULL,
    booking_id  TEXT,
    note        TEXT NOT NULL,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn):
    conn.executescript(SCHEMA)


def drop_all(conn):
    conn.executescript(
        "DROP TABLE IF EXISTS ledger; DROP TABLE IF EXISTS bookings; DROP TABLE IF EXISTS slots;"
        "DROP TABLE IF EXISTS offers; DROP TABLE IF EXISTS members; DROP TABLE IF EXISTS meta;"
    )
