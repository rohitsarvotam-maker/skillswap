"""The 14 self-test scenarios from the brief, plus integrity checks. Run:  python -m pytest -q"""
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["SKILLSWAP_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import db  # noqa: E402
import seed  # noqa: E402
import services as S  # noqa: E402

HOUR, MIN = 3_600_000, 60_000
NOW = 1_800_000_000_000


@pytest.fixture
def conn():
    c = db.connect()
    seed.reset(c, now=NOW)
    yield c
    c.close()


def offer_by_title(conn, title):
    return conn.execute("SELECT * FROM offers WHERE title=?", (title,)).fetchone()


def new_offer(conn, mentor, cost, starts, duration=60, title="Test Offer"):
    return S.create_offer(conn, mentor, {"title": title, "category": "Programming", "level": "Beginner",
                                         "duration": duration, "cost": cost, "slots": starts}, now=NOW)["offer_id"]


def slot_ids(conn, offer_id):
    return [r[0] for r in conn.execute("SELECT id FROM slots WHERE offer_id=? ORDER BY start_ms", (offer_id,))]


def assert_integrity(conn):
    for m in S.list_members(conn):
        assert S.wallet(conn, m["id"])["reconciled"]
    a = S.audit(conn)
    assert a["conserved"] and a["pool_ok"], a


def test_seed_is_consistent(conn):
    assert len(S.list_offers(conn, now=NOW)) >= 12
    assert S.balance(conn, "ishaan") == 10
    assert any(o["fully_booked"] for o in S.list_offers(conn, now=NOW))
    assert_integrity(conn)


def test_book_3_credit_with_10(conn):
    oid = new_offer(conn, "aarav", 3, [NOW + 10 * HOUR])
    r = S.book(conn, "ishaan", slot_ids(conn, oid)[0], now=NOW)
    assert r["balance"] == 7 and r["booking_id"].startswith("SS-")
    e = S.wallet(conn, "ishaan")["entries"][0]
    assert e["type"] == "Booking" and e["amount"] == -3
    assert_integrity(conn)


def test_not_enough_credits(conn):
    oid = new_offer(conn, "aarav", 5, [NOW + 10 * HOUR, NOW + 12 * HOUR, NOW + 14 * HOUR])
    s = slot_ids(conn, oid)
    S.book(conn, "ishaan", s[0], now=NOW)            # 10 -> 5
    oid1 = new_offer(conn, "meera", 1, [NOW + 20 * HOUR], title="One credit")
    S.book(conn, "ishaan", slot_ids(conn, oid1)[0], now=NOW)  # 5 -> 4
    with pytest.raises(S.RuleError) as e:
        S.book(conn, "ishaan", s[1], now=NOW)
    assert e.value.code == "no_credits" and "Not enough credits" in e.value.message


def test_own_offer_blocked(conn):
    oid = offer_by_title(conn, "Git & GitHub Without Fear")["id"]
    future = [s for s in S.offer_detail(conn, oid, now=NOW)["slots"] if s["state"] == "open"][0]
    with pytest.raises(S.RuleError) as e:
        S.book(conn, "aarav", future["id"], now=NOW)
    assert e.value.code == "own_offer"


def test_taken_slot_blocked(conn):
    oid = new_offer(conn, "aarav", 2, [NOW + 10 * HOUR])
    sid = slot_ids(conn, oid)[0]
    S.book(conn, "ishaan", sid, now=NOW)
    with pytest.raises(S.RuleError) as e:
        S.book(conn, "zoya", sid, now=NOW)
    assert e.value.code == "slot_taken"


def test_past_slot_blocked(conn):
    sid = conn.execute("SELECT id FROM slots WHERE start_ms < ? LIMIT 1", (NOW,)).fetchone()[0]
    with pytest.raises(S.RuleError) as e:
        S.book(conn, "ishaan", sid, now=NOW)
    assert e.value.code in ("slot_past", "own_offer", "slot_taken")


def test_fourth_booking_blocked(conn):
    oid = new_offer(conn, "aarav", 1, [NOW + h * HOUR for h in (10, 12, 14, 16)])
    s = slot_ids(conn, oid)
    for sid in s[:3]:
        S.book(conn, "ishaan", sid, now=NOW)
    with pytest.raises(S.RuleError) as e:
        S.book(conn, "ishaan", s[3], now=NOW)
    assert e.value.code == "limit_reached"


def test_overlap_blocked(conn):
    a = new_offer(conn, "aarav", 1, [NOW + 36 * HOUR], title="Night A")
    b = new_offer(conn, "meera", 1, [NOW + 36 * HOUR + 30 * MIN], title="Night B")
    S.book(conn, "ishaan", slot_ids(conn, a)[0], now=NOW)
    with pytest.raises(S.RuleError) as e:
        S.book(conn, "ishaan", slot_ids(conn, b)[0], now=NOW)
    assert e.value.code == "overlap"


def test_cancel_5h_full_refund_and_slot_reopens(conn):
    oid = new_offer(conn, "aarav", 3, [NOW + 5 * HOUR])
    sid = slot_ids(conn, oid)[0]
    bid = S.book(conn, "ishaan", sid, now=NOW)["booking_id"]
    r = S.cancel(conn, "ishaan", bid, now=NOW)
    assert r["refund"] == 3 and r["balance"] == 10
    assert S.offer_detail(conn, oid, now=NOW)["slots"][0]["state"] == "open"
    S.book(conn, "zoya", sid, now=NOW)  # someone else can now take it
    assert_integrity(conn)


def test_cancel_1h_half_refund_rounded_down(conn):
    oid = new_offer(conn, "aarav", 3, [NOW + 1 * HOUR])
    bid = S.book(conn, "ishaan", slot_ids(conn, oid)[0], now=NOW)["booking_id"]
    r = S.cancel(conn, "ishaan", bid, now=NOW)
    assert r["refund"] == 1 and r["balance"] == 8 and r["forfeited"] == 2
    assert_integrity(conn)


def test_exactly_two_hours_is_full_refund():
    assert S.refund_for(3, NOW + 2 * HOUR, NOW) == (3, "full")
    assert S.refund_for(3, NOW + 2 * HOUR - 1, NOW) == (1, "half")
    assert S.refund_for(5, NOW + HOUR, NOW) == (2, "half")


def test_cannot_cancel_completed(conn):
    bid = conn.execute("SELECT id FROM bookings WHERE status='Completed' LIMIT 1").fetchone()[0]
    learner = conn.execute("SELECT learner_id FROM bookings WHERE id=?", (bid,)).fetchone()[0]
    with pytest.raises(S.RuleError) as e:
        S.cancel(conn, learner, bid, now=NOW)
    assert e.value.code == "bad_status"


def test_complete_before_start_blocked(conn):
    oid = new_offer(conn, "aarav", 3, [NOW + 5 * HOUR])
    bid = S.book(conn, "ishaan", slot_ids(conn, oid)[0], now=NOW)["booking_id"]
    with pytest.raises(S.RuleError) as e:
        S.complete(conn, "aarav", bid, now=NOW)
    assert e.value.code == "too_early"


def test_complete_after_start_pays_mentor_only_then(conn):
    oid = new_offer(conn, "aarav", 3, [NOW + 5 * HOUR])
    before = S.balance(conn, "aarav")
    bid = S.book(conn, "ishaan", slot_ids(conn, oid)[0], now=NOW)["booking_id"]
    assert S.balance(conn, "aarav") == before            # not paid on booking
    r = S.complete(conn, "aarav", bid, now=NOW + 5 * HOUR + MIN)
    assert r["balance"] == before + 3
    assert S.wallet(conn, "aarav")["entries"][0]["type"] == "Earning"
    assert_integrity(conn)


def test_cancelled_cannot_be_completed(conn):
    oid = new_offer(conn, "aarav", 3, [NOW + 5 * HOUR])
    bid = S.book(conn, "ishaan", slot_ids(conn, oid)[0], now=NOW)["booking_id"]
    S.cancel(conn, "ishaan", bid, now=NOW)
    with pytest.raises(S.RuleError) as e:
        S.complete(conn, "aarav", bid, now=NOW + 6 * HOUR)
    assert e.value.code == "cancelled"


def test_rate_once_and_average_updates(conn):
    oid = new_offer(conn, "aarav", 2, [NOW + 5 * HOUR, NOW + 8 * HOUR])
    s = slot_ids(conn, oid)
    b1 = S.book(conn, "ishaan", s[0], now=NOW)["booking_id"]
    b2 = S.book(conn, "zoya", s[1], now=NOW)["booking_id"]
    with pytest.raises(S.RuleError):
        S.rate(conn, "ishaan", b1, 5, now=NOW)            # not completed yet
    S.complete(conn, "aarav", b1, now=NOW + 9 * HOUR)
    S.complete(conn, "aarav", b2, now=NOW + 9 * HOUR)
    assert S.rate(conn, "ishaan", b1, 5, now=NOW + 10 * HOUR)["offer_avg"] == 5
    assert S.rate(conn, "zoya", b2, 2, now=NOW + 10 * HOUR)["offer_avg"] == 3.5
    with pytest.raises(S.RuleError) as e:
        S.rate(conn, "ishaan", b1, 4, now=NOW + 11 * HOUR)
    assert e.value.code == "already_rated"


def test_offer_validation(conn):
    with pytest.raises(S.RuleError) as e:
        S.create_offer(conn, "aarav", {"title": "No slots", "category": "Music", "level": "Beginner",
                                       "duration": 30, "cost": 2, "slots": []}, now=NOW)
    assert "slots" in S.field_errors(e.value)
    with pytest.raises(S.RuleError) as e:
        S.create_offer(conn, "aarav", {"title": " ", "category": "X", "level": "Pro", "duration": 45,
                                       "cost": 9, "slots": [NOW - HOUR]}, now=NOW)
    assert set(S.field_errors(e.value)) == {"title", "category", "level", "duration", "cost"}
    with pytest.raises(S.RuleError) as e:
        S.create_offer(conn, "aarav", {"title": "Past", "category": "Music", "level": "Beginner",
                                       "duration": 30, "cost": 2, "slots": [NOW - HOUR]}, now=NOW)
    assert "future" in S.field_errors(e.value)["slots"]


def test_filters_search_sort_combine(conn):
    res = S.list_offers(conn, q="guitar", category="Music", level="Beginner", sort="cost_asc", now=NOW)
    assert [o["title"] for o in res] == ["Acoustic Guitar: Your First 5 Chords"]
    by_cost = S.list_offers(conn, sort="cost_desc", now=NOW)
    assert [o["cost"] for o in by_cost] == sorted((o["cost"] for o in by_cost), reverse=True)
    assert S.list_offers(conn, q="zoya", now=NOW) and all(o["mentor_name"] == "Zoya Khan"
                                                          for o in S.list_offers(conn, q="zoya", now=NOW))


def test_fully_booked_cannot_be_booked(conn):
    full = [o for o in S.list_offers(conn, now=NOW) if o["fully_booked"]][0]
    for s in S.offer_detail(conn, full["id"], now=NOW)["slots"]:
        with pytest.raises(S.RuleError):
            S.book(conn, "ishaan", s["id"], now=NOW)


def test_persistence_across_connections(conn):
    oid = new_offer(conn, "aarav", 3, [NOW + 10 * HOUR])
    bid = S.book(conn, "ishaan", slot_ids(conn, oid)[0], now=NOW)["booking_id"]
    other = db.connect()
    assert other.execute("SELECT status FROM bookings WHERE id=?", (bid,)).fetchone()[0] == "Booked"
    assert S.balance(other, "ishaan") == 7
