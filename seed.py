"""
Demo data. All names are fictional.

Slots are generated relative to the moment of seeding, so the demo always
has future slots, a session starting in ~1 hour (50% refund demo), one in
~5 hours (full refund demo) and one that started 30 minutes ago (mentor
completion demo). Historical sessions go through the same rules engine,
so every seeded balance reconciles with its ledger.
"""
import os
import random
from datetime import datetime, timedelta, timezone

import services as S
from db import WRITE_LOCK, drop_all, init_schema

HOUR = 3_600_000
MIN = 60_000
DAY = 24 * HOUR

# Slot times are picked as daytime hours in this UTC offset (default IST).
SEED_TZ = timezone(timedelta(minutes=int(os.environ.get("SKILLSWAP_TZ_MINUTES", "330"))))

MEMBERS = [
    ("aarav", "Aarav Mehta", "Python & data nerd", "#5b5bd6"),
    ("meera", "Meera Iyer", "Product designer", "#d6409f"),
    ("kabir", "Kabir Singh", "Guitarist & songwriter", "#e5484d"),
    ("zoya", "Zoya Khan", "Languages & maths tutor", "#12a594"),
    ("ishaan", "Ishaan Rao", "New member", "#f76b15"),
]

# title, mentor, category, level, duration, cost, number of future slots
OFFERS = [
    ("Python Basics for Absolute Beginners", "aarav", "Programming", "Beginner", 60, 3, 4),
    ("Pandas Data Cleaning Clinic", "aarav", "Data", "Intermediate", 60, 4, 3),
    ("Git & GitHub Without Fear", "aarav", "Programming", "Beginner", 30, 2, 4),
    ("SQL Joins, Finally Explained", "aarav", "Data", "Intermediate", 30, 2, 3),
    ("Figma UI Design Fundamentals", "meera", "Design", "Beginner", 60, 3, 3),
    ("Portfolio Review & Critique", "meera", "Design", "Advanced", 30, 5, 1),
    ("Typography for Screens", "meera", "Design", "Intermediate", 30, 2, 3),
    ("Acoustic Guitar: Your First 5 Chords", "kabir", "Music", "Beginner", 30, 1, 4),
    ("Music Theory for Songwriters", "kabir", "Music", "Intermediate", 60, 3, 3),
    ("Fingerstyle Guitar Techniques", "kabir", "Music", "Advanced", 60, 5, 2),
    ("Conversational Spanish A1", "zoya", "Languages", "Beginner", 60, 2, 3),
    ("IELTS Speaking Practice", "zoya", "Languages", "Intermediate", 30, 3, 3),
    ("Calculus: Limits & Derivatives", "zoya", "Academics", "Intermediate", 60, 4, 2),
    ("Public Speaking Warm-ups", "zoya", "Lifestyle", "Beginner", 30, 1, 3),
]


def _overlaps(start, dur_ms, taken):
    return any(start < s + d and s < start + dur_ms for s, d in taken)


def reset(conn, now=None, rng_seed=7):
    now = S.now_ms() if now is None else now
    now = now - now % (5 * MIN)  # tidy times
    rng = random.Random(rng_seed)

    with WRITE_LOCK:
        drop_all(conn)
        init_schema(conn)
        conn.executemany("INSERT INTO members VALUES (?,?,?,?)", MEMBERS)

        mentor_busy = {m[0]: [] for m in MEMBERS}   # (start, dur_ms) per mentor
        offer_ids, slot_of = {}, {}

        def add_slot(offer_id, mentor, start, dur):
            mentor_busy[mentor].append((start, dur * MIN))
            return conn.execute("INSERT INTO slots(offer_id, start_ms) VALUES (?,?)", (offer_id, start)).lastrowid

        for i, (title, mentor, cat, lvl, dur, cost, _) in enumerate(OFFERS):
            offer_ids[title] = conn.execute(
                "INSERT INTO offers(mentor_id,title,category,level,duration,cost,created_at) VALUES (?,?,?,?,?,?,?)",
                (mentor, title, cat, lvl, dur, cost, now - (len(OFFERS) - i) * HOUR)).lastrowid

        # Fixed demo slots, placed first so random ones avoid them.
        demo = {
            "started": ("Python Basics for Absolute Beginners", now - 30 * MIN),
            "in_1h": ("IELTS Speaking Practice", now + 65 * MIN),
            "in_5h": ("Figma UI Design Fundamentals", now + 5 * HOUR),
        }
        meta = {t: (m, d) for t, m, _, _, d, _, _ in OFFERS}
        for key, (title, start) in demo.items():
            mentor, dur = meta[title]
            slot_of[key] = add_slot(offer_ids[title], mentor, start, dur)

        # Two offers by different mentors share a slot tomorrow at 9 PM (overlap demo).
        # Added before the random slots, so the clash check keeps those mentors free at 9 PM.
        local_midnight = datetime.fromtimestamp(now / 1000, SEED_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        overlap_at = int((local_midnight + timedelta(days=1, hours=21)).timestamp() * 1000)
        for title in ("Typography for Screens", "Public Speaking Warm-ups"):
            mentor, dur = meta[title]
            add_slot(offer_ids[title], mentor, overlap_at, dur)

        # Historical (past) slots for completed, rated sessions.
        history = [  # learner, offer, days ago, rating
            ("meera", "Git & GitHub Without Fear", 6, 5),
            ("kabir", "Python Basics for Absolute Beginners", 5, 4),
            ("zoya", "Figma UI Design Fundamentals", 5, 5),
            ("aarav", "Acoustic Guitar: Your First 5 Chords", 4, 4),
            ("aarav", "Conversational Spanish A1", 3, 5),
            ("meera", "Music Theory for Songwriters", 3, 3),
            ("zoya", "Pandas Data Cleaning Clinic", 2, 4),
            ("meera", "Calculus: Limits & Derivatives", 1, None),   # completed, left unrated for the rating demo
        ]
        hist_slots = []
        for n, (learner, title, days, rating) in enumerate(history):
            mentor, dur = meta[title]
            start = now - days * DAY - (2 + (n * 5) % 9) * HOUR
            hist_slots.append((learner, add_slot(offer_ids[title], mentor, start, dur), start, dur, rating))

        # Regular future slots at daytime hours over the next 7 days.
        local_midnight = datetime.fromtimestamp(now / 1000, SEED_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
        for title, mentor, _, _, dur, _, count in OFFERS:
            made, tries = 0, 0
            while made < count and tries < 500:
                tries += 1
                day = rng.randint(0, 6)
                hour = rng.randint(9, 20)
                minute = rng.choice((0, 30))
                start = int((local_midnight + timedelta(days=day, hours=hour, minutes=minute)).timestamp() * 1000)
                if not (now + 3 * HOUR <= start <= now + 7 * DAY - HOUR):
                    continue
                if _overlaps(start, dur * MIN, mentor_busy[mentor]):
                    continue
                key = "portfolio" if title == "Portfolio Review & Critique" else None
                sid = add_slot(offer_ids[title], mentor, start, dur)
                if key:
                    slot_of[key] = sid
                made += 1

        conn.execute("INSERT INTO meta VALUES ('seeded_at', ?)", (str(now),))
        conn.execute("INSERT INTO meta VALUES ('user_actions', '0')")

        # Run history through the real rules engine.
        for learner, sid, start, dur, rating in hist_slots:
            res = S.book(conn, learner, sid, now=start - 2 * DAY, enforce_time=False)
            mentor = conn.execute("SELECT mentor_id FROM bookings WHERE id=?", (res["booking_id"],)).fetchone()[0]
            S.complete(conn, mentor, res["booking_id"], now=start + dur * MIN)
            if rating:
                S.rate(conn, learner, res["booking_id"], rating, now=start + dur * MIN + HOUR)

        # Live demo bookings.
        S.book(conn, "meera", slot_of["started"], now=now - DAY, enforce_time=False)   # Aarav can complete it
        S.book(conn, "kabir", slot_of["in_1h"], now=now - DAY)                         # 50% refund demo
        S.book(conn, "kabir", slot_of["in_5h"], now=now - DAY)                         # full refund demo
        S.book(conn, "zoya", slot_of["portfolio"], now=now - DAY)                      # makes an offer Fully Booked

        conn.execute("UPDATE meta SET value='0' WHERE key='user_actions'")


def is_stale(conn, now=None, max_age_ms=6 * HOUR):
    """True if nobody has touched the demo since it was seeded long ago (slots would be in the past)."""
    now = S.now_ms() if now is None else now
    try:
        rows = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    except Exception:
        return True
    if "seeded_at" not in rows:
        return True
    return rows.get("user_actions", "0") == "0" and now - int(rows["seeded_at"]) > max_age_ms
