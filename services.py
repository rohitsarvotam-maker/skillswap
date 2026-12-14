"""
SkillSwap rules engine.

Every rule that moves a credit or changes a booking lives in this file and
nowhere else (the frontend only displays what these functions return).

Credit model
------------
* Each member starts with START_CREDITS. Balance = START_CREDITS + sum(ledger).
* Booking:     learner -cost  ->  POOL +cost      (credits held in escrow)
* Completion:  POOL -cost     ->  mentor +cost    (mentor earns only now)
* Cancel:      POOL -refund   ->  learner +refund
               The non-refunded part of a late cancel stays in POOL and is
               shown in the audit, so credits are never created or lost:
               sum(all member balances) + POOL == START_CREDITS * members.
"""
import secrets
import time
from contextlib import contextmanager

from db import WRITE_LOCK

START_CREDITS = 10
MAX_ACTIVE_BOOKINGS = 3
FULL_REFUND_WINDOW_MS = 2 * 60 * 60 * 1000          # 2 hours
SLOT_HORIZON_MS = 7 * 24 * 60 * 60 * 1000           # slots must be within 7 days
MIN_COST, MAX_COST = 1, 5
DURATIONS = (30, 60)
LEVELS = ("Beginner", "Intermediate", "Advanced")
CATEGORIES = ("Programming", "Design", "Music", "Languages", "Academics", "Data", "Lifestyle")
POOL = "POOL"
MAX_SLOTS_PER_OFFER = 20


class RuleError(Exception):
    """A rejected action. `status` is the HTTP status the API should return."""

    def __init__(self, message, code="invalid", status=400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


def now_ms():
    return int(time.time() * 1000)


@contextmanager
def transaction(conn):
    """Serialise writes and roll back everything if any rule fails midway."""
    with WRITE_LOCK:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")


def _mark_user_action(conn):
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('user_actions', '1') "
        "ON CONFLICT(key) DO UPDATE SET value = CAST(value AS INTEGER) + 1"
    )


# --------------------------------------------------------------------------
# Lookups
# --------------------------------------------------------------------------

def get_member(conn, member_id):
    row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
    if not row:
        raise RuleError("Unknown member. Pick a demo member from the switcher.", "no_member", 404)
    return row


def get_booking(conn, booking_id):
    row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if not row:
        raise RuleError(f"Booking {booking_id} does not exist.", "no_booking", 404)
    return row


def list_members(conn):
    return [dict(r) | {"balance": balance(conn, r["id"])} for r in conn.execute("SELECT * FROM members ORDER BY rowid")]


# --------------------------------------------------------------------------
# Ledger
# --------------------------------------------------------------------------

def starting_credits(account_id):
    return 0 if account_id == POOL else START_CREDITS


def balance(conn, account_id):
    total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM ledger WHERE account_id = ?", (account_id,)).fetchone()[0]
    return starting_credits(account_id) + total


def _post(conn, account_id, entry_type, amount, booking_id, note, now):
    conn.execute(
        "INSERT INTO ledger(account_id, type, amount, booking_id, note, created_at) VALUES (?,?,?,?,?,?)",
        (account_id, entry_type, amount, booking_id, note, now),
    )


def _new_booking_id(conn):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I confusion
    while True:
        bid = "SS-" + "".join(secrets.choice(alphabet) for _ in range(6))
        if not conn.execute("SELECT 1 FROM bookings WHERE id = ?", (bid,)).fetchone():
            return bid


# --------------------------------------------------------------------------
# Booking
# --------------------------------------------------------------------------

def book(conn, learner_id, slot_id, now=None, *, enforce_time=True):
    """Book one slot. Runs all five blocking checks, then moves credits to escrow."""
    now = now_ms() if now is None else now
    with transaction(conn):
        learner = get_member(conn, learner_id)
        slot = conn.execute(
            "SELECT s.id, s.start_ms, o.id AS offer_id, o.title, o.mentor_id, o.duration, o.cost "
            "FROM slots s JOIN offers o ON o.id = s.offer_id WHERE s.id = ?",
            (slot_id,),
        ).fetchone()
        if not slot:
            raise RuleError("That time slot does not exist.", "no_slot", 404)

        start, end = slot["start_ms"], slot["start_ms"] + slot["duration"] * 60_000

        # Block 5: own offer
        if slot["mentor_id"] == learner_id:
            raise RuleError("You can't book your own offer. Switch to another member to book it.", "own_offer", 403)

        # Block 2a: slot in the past
        if enforce_time and start <= now:
            raise RuleError("This slot has already started or is in the past. Pick a future slot.", "slot_past", 409)

        # Block 2b: slot taken
        taken = conn.execute(
            "SELECT 1 FROM bookings WHERE slot_id = ? AND status IN ('Booked','Completed')", (slot_id,)
        ).fetchone()
        if taken:
            raise RuleError("Slot unavailable: someone has already booked this time.", "slot_taken", 409)

        # Block 3: active booking limit
        active = conn.execute(
            "SELECT COUNT(*) FROM bookings WHERE learner_id = ? AND status = 'Booked'", (learner_id,)
        ).fetchone()[0]
        if active >= MAX_ACTIVE_BOOKINGS:
            raise RuleError(
                f"Booking limit reached: you already have {MAX_ACTIVE_BOOKINGS} active bookings. "
                "Complete or cancel one first.", "limit_reached", 409)

        # Block 4: overlap with another session the member is in (as learner or as mentor)
        clash = conn.execute(
            "SELECT b.id, o.title, b.start_ms FROM bookings b JOIN offers o ON o.id = b.offer_id "
            "WHERE b.status = 'Booked' AND (b.learner_id = ? OR b.mentor_id = ?) "
            "AND b.start_ms < ? AND ? < b.end_ms",
            (learner_id, learner_id, end, start),
        ).fetchone()
        if clash:
            raise RuleError(
                f"Time clash: this overlaps your session \"{clash['title']}\" ({clash['id']}).", "overlap", 409)

        # Block 1: enough credits
        have = balance(conn, learner_id)
        if have < slot["cost"]:
            raise RuleError(
                f"Not enough credits: this session costs {slot['cost']}, you have {have}.", "no_credits", 402)

        booking_id = _new_booking_id(conn)
        conn.execute(
            "INSERT INTO bookings(id, slot_id, offer_id, learner_id, mentor_id, start_ms, end_ms, cost, status, created_at) "
            "VALUES (?,?,?,?,?,?,?,?, 'Booked', ?)",
            (booking_id, slot_id, slot["offer_id"], learner_id, slot["mentor_id"], start, end, slot["cost"], now),
        )
        _post(conn, learner_id, "Booking", -slot["cost"], booking_id, f"Booked \"{slot['title']}\"", now)
        _post(conn, POOL, "Escrow in", slot["cost"], booking_id, f"Held for {booking_id}", now)
        _mark_user_action(conn)

    return {"booking_id": booking_id, "cost": slot["cost"], "title": slot["title"],
            "start_ms": start, "balance": balance(conn, learner_id), "learner": learner["name"]}


def refund_for(cost, start_ms, now):
    """2-hour rule: full refund at >= 2h before start, otherwise 50% rounded down."""
    if start_ms - now >= FULL_REFUND_WINDOW_MS:
        return cost, "full"
    return cost // 2, "half"


def cancel(conn, learner_id, booking_id, now=None):
    now = now_ms() if now is None else now
    with transaction(conn):
        get_member(conn, learner_id)
        b = get_booking(conn, booking_id)
        if b["learner_id"] != learner_id:
            raise RuleError("Only the learner who made this booking can cancel it.", "not_yours", 403)
        if b["status"] != "Booked":
            raise RuleError(f"Not allowed: this session is already {b['status']}. Only Booked sessions can be cancelled.",
                            "bad_status", 409)
        if b["start_ms"] <= now:
            raise RuleError("Not allowed: this session has already started. Ask the mentor to mark it complete.",
                            "already_started", 409)

        refund, kind = refund_for(b["cost"], b["start_ms"], now)
        conn.execute("UPDATE bookings SET status = 'Cancelled', cancelled_at = ?, refund = ? WHERE id = ?",
                     (now, refund, booking_id))
        label = "Full refund" if kind == "full" else "50% refund (late cancel)"
        if refund:
            _post(conn, POOL, "Escrow out", -refund, booking_id, f"Refund for {booking_id}", now)
            _post(conn, learner_id, "Refund", refund, booking_id, f"{label} for {booking_id}", now)
        kept = b["cost"] - refund
        if kept:
            # Recorded on the pool's ledger only, so the learner's ledger stays truthful
            # and the forfeited credits remain visible in the audit.
            _post(conn, POOL, "Forfeit kept", 0, booking_id, f"{kept} credit(s) forfeited by late cancel", now)
        _mark_user_action(conn)
    return {"booking_id": booking_id, "refund": refund, "kind": kind, "forfeited": kept,
            "balance": balance(conn, learner_id)}


def complete(conn, mentor_id, booking_id, now=None):
    now = now_ms() if now is None else now
    with transaction(conn):
        get_member(conn, mentor_id)
        b = get_booking(conn, booking_id)
        if b["mentor_id"] != mentor_id:
            raise RuleError("Only the mentor of this session can mark it completed.", "not_mentor", 403)
        if b["status"] == "Cancelled":
            raise RuleError("Not allowed: a Cancelled session can't be marked Completed.", "cancelled", 409)
        if b["status"] == "Completed":
            raise RuleError("This session is already Completed.", "already_done", 409)
        if now < b["start_ms"]:
            raise RuleError("Not allowed yet: a session can only be completed after its start time.", "too_early", 409)

        conn.execute("UPDATE bookings SET status = 'Completed', completed_at = ? WHERE id = ?", (now, booking_id))
        title = conn.execute("SELECT title FROM offers WHERE id = ?", (b["offer_id"],)).fetchone()["title"]
        _post(conn, POOL, "Escrow out", -b["cost"], booking_id, f"Released to mentor for {booking_id}", now)
        _post(conn, mentor_id, "Earning", b["cost"], booking_id, f"Taught \"{title}\"", now)
        _mark_user_action(conn)
    return {"booking_id": booking_id, "earned": b["cost"], "balance": balance(conn, mentor_id)}


def rate(conn, learner_id, booking_id, rating, now=None):
    now = now_ms() if now is None else now
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        raise RuleError("Rating must be a whole number from 1 to 5.", "bad_rating")
    if not 1 <= rating <= 5:
        raise RuleError("Rating must be between 1 and 5.", "bad_rating")
    with transaction(conn):
        b = get_booking(conn, booking_id)
        if b["learner_id"] != learner_id:
            raise RuleError("Only the learner of this session can rate it.", "not_yours", 403)
        if b["status"] != "Completed":
            raise RuleError("You can rate a session only after the mentor marks it Completed.", "not_completed", 409)
        if b["rating"] is not None:
            raise RuleError(f"Already rated: you gave this session {b['rating']}★. Each session can be rated once.",
                            "already_rated", 409)
        conn.execute("UPDATE bookings SET rating = ?, rated_at = ? WHERE id = ?", (rating, now, booking_id))
        _mark_user_action(conn)
    avg, count = _offer_rating(conn, b["offer_id"])
    return {"booking_id": booking_id, "rating": rating, "offer_avg": avg, "offer_count": count}


# --------------------------------------------------------------------------
# Mentor: create offer
# --------------------------------------------------------------------------

def create_offer(conn, mentor_id, data, now=None, *, enforce_time=True):
    now = now_ms() if now is None else now
    errors = {}

    title = str(data.get("title") or "").strip()
    if not title:
        errors["title"] = "Title is required."
    elif len(title) < 3 or len(title) > 80:
        errors["title"] = "Title must be 3–80 characters."

    category = data.get("category")
    if category not in CATEGORIES:
        errors["category"] = "Choose a category."

    level = data.get("level")
    if level not in LEVELS:
        errors["level"] = "Choose Beginner, Intermediate or Advanced."

    try:
        duration = int(data.get("duration"))
    except (TypeError, ValueError):
        duration = None
    if duration not in DURATIONS:
        errors["duration"] = "Duration must be 30 or 60 minutes."

    try:
        cost = int(data.get("cost"))
    except (TypeError, ValueError):
        cost = None
    if cost is None or not MIN_COST <= cost <= MAX_COST or str(data.get("cost")).strip() != str(cost):
        errors["cost"] = f"Credit cost must be a whole number from {MIN_COST} to {MAX_COST}."

    raw_slots = data.get("slots") or []
    slots = []
    if not isinstance(raw_slots, list) or not raw_slots:
        errors["slots"] = "Add at least one time slot."
    elif len(raw_slots) > MAX_SLOTS_PER_OFFER:
        errors["slots"] = f"At most {MAX_SLOTS_PER_OFFER} slots per offer."
    else:
        for s in raw_slots:
            try:
                slots.append(int(s))
            except (TypeError, ValueError):
                errors["slots"] = "One of the slots is not a valid date and time."
                break

    if "slots" not in errors and slots and duration in DURATIONS:
        slots.sort()
        dur_ms = duration * 60_000
        if enforce_time and any(s <= now for s in slots):
            errors["slots"] = "Every slot must be in the future."
        elif enforce_time and any(s > now + SLOT_HORIZON_MS for s in slots):
            errors["slots"] = "Slots must be within the next 7 days."
        elif any(b - a < dur_ms for a, b in zip(slots, slots[1:])):
            errors["slots"] = "Two of your slots overlap or are duplicates."
        else:
            clash = conn.execute(
                "SELECT o.title, s.start_ms, o.duration FROM slots s JOIN offers o ON o.id = s.offer_id "
                "WHERE o.mentor_id = ?", (mentor_id,)).fetchall()
            for s in slots:
                for c in clash:
                    if s < c["start_ms"] + c["duration"] * 60_000 and c["start_ms"] < s + dur_ms:
                        errors["slots"] = f"A slot clashes with your existing offer \"{c['title']}\"."
                        break
                if "slots" in errors:
                    break

    if errors:
        raise RuleError("Please fix the highlighted fields.", "validation", 422) from _Fields(errors)

    with transaction(conn):
        get_member(conn, mentor_id)
        cur = conn.execute(
            "INSERT INTO offers(mentor_id, title, category, level, duration, cost, created_at) VALUES (?,?,?,?,?,?,?)",
            (mentor_id, title, category, level, duration, cost, now))
        offer_id = cur.lastrowid
        conn.executemany("INSERT INTO slots(offer_id, start_ms) VALUES (?,?)", [(offer_id, s) for s in slots])
        _mark_user_action(conn)
    return {"offer_id": offer_id, "title": title, "slots": len(slots)}


class _Fields(Exception):
    """Carries per-field validation errors as the __cause__ of a RuleError."""

    def __init__(self, fields):
        super().__init__(fields)
        self.fields = fields


def field_errors(err):
    cause = err.__cause__
    return cause.fields if isinstance(cause, _Fields) else None


# --------------------------------------------------------------------------
# Read models
# --------------------------------------------------------------------------

def _offer_rating(conn, offer_id):
    r = conn.execute("SELECT AVG(rating), COUNT(rating) FROM bookings WHERE offer_id = ? AND rating IS NOT NULL",
                     (offer_id,)).fetchone()
    return (round(r[0], 1) if r[0] is not None else None), r[1]


_OFFER_SQL = """
SELECT o.*, m.name AS mentor_name, m.color AS mentor_color,
       (SELECT ROUND(AVG(rating), 1) FROM bookings WHERE offer_id = o.id AND rating IS NOT NULL) AS avg_rating,
       (SELECT COUNT(rating) FROM bookings WHERE offer_id = o.id AND rating IS NOT NULL) AS rating_count,
       (SELECT COUNT(*) FROM slots s WHERE s.offer_id = o.id AND s.start_ms > :now
          AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.slot_id = s.id AND b.status IN ('Booked','Completed'))
       ) AS open_slots,
       (SELECT MIN(s.start_ms) FROM slots s WHERE s.offer_id = o.id AND s.start_ms > :now
          AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.slot_id = s.id AND b.status IN ('Booked','Completed'))
       ) AS next_open
FROM offers o JOIN members m ON m.id = o.mentor_id
"""

SORTS = {
    "cost_asc": "o.cost ASC, avg_rating IS NULL, avg_rating DESC",
    "cost_desc": "o.cost DESC, avg_rating IS NULL, avg_rating DESC",
    "rating_desc": "avg_rating IS NULL, avg_rating DESC, rating_count DESC",
    "rating_asc": "avg_rating IS NULL, avg_rating ASC, rating_count DESC",
    "newest": "o.created_at DESC, o.id DESC",
}


def _offer_dict(row, member_id):
    d = dict(row)
    d["fully_booked"] = d["open_slots"] == 0
    d["is_mine"] = d["mentor_id"] == member_id
    return d


def list_offers(conn, member_id=None, q="", category="", level="", sort="", now=None):
    """Search + both filters + sort, all applied together in one query."""
    now = now_ms() if now is None else now
    where, params = [], {"now": now}
    q = (q or "").strip()
    if q:
        where.append("(LOWER(o.title) LIKE :q OR LOWER(m.name) LIKE :q)")
        params["q"] = f"%{q.lower()}%"
    if category:
        where.append("o.category = :category")
        params["category"] = category
    if level:
        where.append("o.level = :level")
        params["level"] = level
    order = SORTS.get(sort, "o.id ASC")
    sql = _OFFER_SQL + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {order}, o.id ASC"
    return [_offer_dict(r, member_id) for r in conn.execute(sql, params)]


def offer_detail(conn, offer_id, member_id=None, now=None):
    now = now_ms() if now is None else now
    row = conn.execute(_OFFER_SQL + " WHERE o.id = :id", {"now": now, "id": offer_id}).fetchone()
    if not row:
        raise RuleError("That offer does not exist.", "no_offer", 404)
    slots = []
    for s in conn.execute(
        "SELECT s.id, s.start_ms, b.learner_id FROM slots s LEFT JOIN bookings b "
        "ON b.slot_id = s.id AND b.status IN ('Booked','Completed') WHERE s.offer_id = ? ORDER BY s.start_ms",
        (offer_id,)):
        state = "past" if s["start_ms"] <= now else ("taken" if s["learner_id"] else "open")
        slots.append({"id": s["id"], "start_ms": s["start_ms"], "state": state,
                      "mine": s["learner_id"] == member_id and member_id is not None})
    return _offer_dict(row, member_id) | {"slots": slots}


def wallet(conn, member_id):
    get_member(conn, member_id)
    entries = [dict(r) for r in conn.execute(
        "SELECT l.*, o.title AS session_title FROM ledger l "
        "LEFT JOIN bookings b ON b.id = l.booking_id LEFT JOIN offers o ON o.id = b.offer_id "
        "WHERE l.account_id = ? ORDER BY l.created_at DESC, l.id DESC", (member_id,))]
    running = START_CREDITS
    for e in reversed(entries):            # oldest first: balance after each entry
        running += e["amount"]
        e["balance_after"] = running
    total = sum(e["amount"] for e in entries)
    bal = balance(conn, member_id)
    held = conn.execute("SELECT COALESCE(SUM(cost),0) FROM bookings WHERE learner_id=? AND status='Booked'",
                        (member_id,)).fetchone()[0]
    return {"member_id": member_id, "starting": START_CREDITS, "ledger_sum": total, "balance": bal,
            "reconciled": bal == START_CREDITS + total, "in_escrow": held, "entries": entries}


_SESSION_SQL = """
SELECT b.*, o.title, o.category, o.duration, ml.name AS learner_name, mm.name AS mentor_name
FROM bookings b JOIN offers o ON o.id = b.offer_id
JOIN members ml ON ml.id = b.learner_id JOIN members mm ON mm.id = b.mentor_id
"""


def _session_dict(row, now):
    d = dict(row)
    d["started"] = now >= d["start_ms"]
    d["can_cancel"] = d["status"] == "Booked" and not d["started"]
    if d["can_cancel"]:
        d["refund_preview"], d["refund_kind"] = refund_for(d["cost"], d["start_ms"], now)
    return d


def my_sessions(conn, member_id, now=None):
    now = now_ms() if now is None else now
    get_member(conn, member_id)
    rows = conn.execute(_SESSION_SQL + " WHERE b.learner_id = ? ORDER BY "
                        "CASE b.status WHEN 'Booked' THEN 0 WHEN 'Completed' THEN 1 ELSE 2 END, b.start_ms",
                        (member_id,))
    sessions = [_session_dict(r, now) for r in rows]
    return {"sessions": sessions, "active": sum(s["status"] == "Booked" for s in sessions),
            "limit": MAX_ACTIVE_BOOKINGS}


def mentor_desk(conn, member_id, now=None):
    now = now_ms() if now is None else now
    get_member(conn, member_id)
    bookings = [_session_dict(r, now) | {"can_complete": r["status"] == "Booked" and now >= r["start_ms"]}
                for r in conn.execute(_SESSION_SQL + " WHERE b.mentor_id = ? ORDER BY b.start_ms ASC", (member_id,))]
    offers = [o for o in list_offers(conn, member_id, now=now) if o["mentor_id"] == member_id]
    earned = conn.execute("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE account_id=? AND type='Earning'",
                          (member_id,)).fetchone()[0]
    return {"bookings": bookings, "offers": offers, "earned": earned}


def leaderboard(conn, limit=5):
    return [dict(r) for r in conn.execute(
        "SELECT m.id, m.name, m.color, COUNT(b.id) AS completed, ROUND(AVG(b.rating),1) AS avg_rating "
        "FROM members m LEFT JOIN bookings b ON b.mentor_id = m.id AND b.status = 'Completed' "
        "GROUP BY m.id ORDER BY completed DESC, avg_rating IS NULL, avg_rating DESC, m.name LIMIT ?", (limit,))]


def recommendations(conn, member_id, now=None, limit=4):
    """Offers in categories the member booked before, excluding own offers and ones already booked."""
    now = now_ms() if now is None else now
    cats = [r[0] for r in conn.execute(
        "SELECT o.category FROM bookings b JOIN offers o ON o.id = b.offer_id WHERE b.learner_id = ? "
        "GROUP BY o.category ORDER BY COUNT(*) DESC", (member_id,))]
    if not cats:
        return {"categories": [], "offers": []}
    booked_offers = {r[0] for r in conn.execute("SELECT offer_id FROM bookings WHERE learner_id = ?", (member_id,))}
    rank = {c: i for i, c in enumerate(cats)}
    pool = [o for o in list_offers(conn, member_id, sort="rating_desc", now=now)
            if o["category"] in rank and not o["is_mine"] and not o["fully_booked"] and o["id"] not in booked_offers]
    pool.sort(key=lambda o: rank[o["category"]])
    return {"categories": cats, "offers": pool[:limit]}


def audit(conn):
    members = [r["id"] for r in conn.execute("SELECT id FROM members")]
    per_member = {m: balance(conn, m) for m in members}
    pool = balance(conn, POOL)
    in_escrow = conn.execute("SELECT COALESCE(SUM(cost),0) FROM bookings WHERE status='Booked'").fetchone()[0]
    forfeited = conn.execute(
        "SELECT COALESCE(SUM(cost - refund),0) FROM bookings WHERE status='Cancelled'").fetchone()[0]
    expected = START_CREDITS * len(members)
    actual = sum(per_member.values()) + pool
    return {"expected_total": expected, "actual_total": actual, "conserved": expected == actual,
            "pool": pool, "in_escrow": in_escrow, "forfeited": forfeited,
            "pool_ok": pool == in_escrow + forfeited}
