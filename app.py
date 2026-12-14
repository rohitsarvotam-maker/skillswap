"""SkillSwap: Flask API + page. Run locally with:  python app.py"""
import csv
import io
import os
import threading

from flask import Flask, Response, jsonify, render_template, request

import seed
import services as S
from db import connect, init_schema

# Enrollment number shown in the top-right corner. Fixed in code: no setting or env var changes it.
ROLL_NUMBER = "2601040074"

app = Flask(__name__)
_local = threading.local()
_seed_lock = threading.Lock()


def db():
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _local.conn = connect()
    return conn


def ensure_seeded():
    conn = db()
    with _seed_lock:
        init_schema(conn)
        if seed.is_stale(conn):
            seed.reset(conn)


@app.before_request
def _before():
    ensure_seeded()


@app.errorhandler(S.RuleError)
def _rule_error(err):
    body = {"ok": False, "error": err.message, "code": err.code}
    fields = S.field_errors(err)
    if fields:
        body["fields"] = fields
    return jsonify(body), err.status


@app.errorhandler(404)
def _not_found(_):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "Not found."}), 404
    return render_template("index.html", roll=ROLL_NUMBER), 200


@app.errorhandler(500)
def _server_error(_):
    return jsonify({"ok": False, "error": "Something went wrong on the server. Please try again."}), 500


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise S.RuleError("Request body must be JSON.", "bad_json")
    return data


def member_param():
    mid = request.args.get("member") or (request.get_json(silent=True) or {}).get("member_id")
    if not mid:
        raise S.RuleError("No member selected.", "no_member")
    return mid


# ---------------------------------------------------------------- pages

@app.get("/")
def index():
    return render_template("index.html", roll=ROLL_NUMBER)


# ---------------------------------------------------------------- reads

@app.get("/api/config")
def config():
    return jsonify({"roll": ROLL_NUMBER, "categories": S.CATEGORIES, "levels": S.LEVELS,
                    "durations": S.DURATIONS, "min_cost": S.MIN_COST, "max_cost": S.MAX_COST,
                    "start_credits": S.START_CREDITS, "max_active": S.MAX_ACTIVE_BOOKINGS,
                    "server_now": S.now_ms()})


@app.get("/api/members")
def members():
    return jsonify(S.list_members(db()))


@app.get("/api/offers")
def offers():
    a = request.args
    return jsonify(S.list_offers(db(), a.get("member"), a.get("q", ""), a.get("category", ""),
                                 a.get("level", ""), a.get("sort", "")))


@app.get("/api/offers/<int:offer_id>")
def offer(offer_id):
    return jsonify(S.offer_detail(db(), offer_id, request.args.get("member")))


@app.get("/api/wallet")
def wallet():
    return jsonify(S.wallet(db(), member_param()))


@app.get("/api/wallet.csv")
def wallet_csv():
    w = S.wallet(db(), member_param())
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["date_utc_ms", "type", "amount", "booking_id", "session", "note"])
    for e in reversed(w["entries"]):
        out.writerow([e["created_at"], e["type"], e["amount"], e["booking_id"] or "", e["session_title"] or "", e["note"]])
    out.writerow([])
    out.writerow(["starting_credits", w["starting"]])
    out.writerow(["ledger_sum", w["ledger_sum"]])
    out.writerow(["balance", w["balance"]])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=skillswap-ledger-{w['member_id']}.csv"})


@app.get("/api/sessions")
def sessions():
    return jsonify(S.my_sessions(db(), member_param()))


@app.get("/api/mentor")
def mentor():
    return jsonify(S.mentor_desk(db(), member_param()))


@app.get("/api/leaderboard")
def leaderboard():
    return jsonify(S.leaderboard(db()))


@app.get("/api/recommendations")
def recommendations():
    return jsonify(S.recommendations(db(), member_param()))


@app.get("/api/audit")
def audit():
    return jsonify(S.audit(db()))


# ---------------------------------------------------------------- writes

@app.post("/api/bookings")
def create_booking():
    d = body()
    return jsonify({"ok": True, **S.book(db(), d.get("member_id"), d.get("slot_id"))}), 201


@app.post("/api/bookings/<booking_id>/cancel")
def cancel_booking(booking_id):
    return jsonify({"ok": True, **S.cancel(db(), body().get("member_id"), booking_id)})


@app.post("/api/bookings/<booking_id>/complete")
def complete_booking(booking_id):
    return jsonify({"ok": True, **S.complete(db(), body().get("member_id"), booking_id)})


@app.post("/api/bookings/<booking_id>/rate")
def rate_booking(booking_id):
    d = body()
    return jsonify({"ok": True, **S.rate(db(), d.get("member_id"), booking_id, d.get("rating"))})


@app.post("/api/offers")
def create_offer():
    d = body()
    return jsonify({"ok": True, **S.create_offer(db(), d.get("member_id"), d)}), 201


@app.post("/api/reset")
def reset():
    with _seed_lock:
        seed.reset(db())
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
