# SkillSwap: Peer Skill Exchange & Time-Credit Platform

Students teach what they know, learn what they need, and pay each other in time credits.

**Stack:** Python 3 (Flask) + SQLite on the backend; plain HTML, CSS and JavaScript on the frontend.
Every rule lives in Python, in `services.py`. The browser only displays what the API returns, so you can't get around a rule from the browser console.

```
app.py        Flask routes (JSON API + page)          <- Enrollment No. 2601040074 (fixed)
services.py   ALL business rules: booking, cancel, complete, rate, ledger
seed.py       Fictional demo data, generated relative to "now"
db.py         SQLite schema (unique index = one learner per slot)
templates/    index.html
static/       style.css, app.js
tests/        20 tests covering all 14 self-test scenarios from the brief
```

## Run locally

```bash
pip install -r requirements.txt
python app.py      # Enrollment No. 2601040074 is fixed in app.py
# open http://localhost:5000
```

Run the tests: `pip install pytest && python -m pytest -q`

## Deploy

Use a host with a **persistent disk**, because SQLite is a file on disk.

### PythonAnywhere (recommended: free, keeps data, no sleep)
1. Sign up at pythonanywhere.com and open a **Bash console**.
2. Upload the project (`git clone <your repo>` or upload the zip and run `unzip`).
3. `pip install --user flask`
4. **Web** tab → *Add a new web app* → *Manual configuration* → Python 3.x.
5. Open the WSGI file link and replace its contents with:
   ```python
   import os, sys
   path = "/home/YOURUSERNAME/skillswap"
   sys.path.insert(0, path); os.chdir(path)
   from app import app as application
   ```
6. On the Web tab, under *Static files*, map URL `/static/` to `/home/YOURUSERNAME/skillswap/static`.
7. Click **Reload**, then open `https://YOURUSERNAME.pythonanywhere.com` in an incognito window.

### Render (works, with one caveat)
New → Web Service → connect the repo. Build: `pip install -r requirements.txt`. Start: the `Procfile` command.
**Caveat:** on the free tier the disk is wiped when the service sleeps or redeploys,
so data resets to the demo seed. It still survives page refreshes while the service is awake.

## Short note (for submission)

**Completed features**
- Marketplace: 14 offers; search by title or mentor; category and level filters; sort by credits or rating. All of these combine in one query. Shows Fully Booked, and blocks self-booking.
- Credit wallet: 10 starting credits and a full ledger (booking, refund, earning) with date, amount and session. A live check shows `balance == 10 + sum(ledger)`.
- Booking: all five blocks enforced on the server with a clear message for each. Credits are deducted immediately and each booking gets a unique ID (`SS-XXXXXX`). The database enforces one learner per slot.
- My Sessions: shows status. Cancelling at least 2h before the start gives a full refund; under 2h gives 50%, rounded down. The slot reopens. Each completed session can be rated once, and the offer's average updates.
- Mentor desk: offer creation validated per field. Bookings are sorted by start time. A session can be completed only after its start, and the mentor is paid only on completion.
- Persistence in SQLite (survives refresh), responsive layout (bottom tab bar on phones), success, error and empty-state messages, Reset demo.
- Optional enhancements (all five from the brief): recommendations based on categories you booked before; a **7-day calendar view** of upcoming sessions (learning and teaching); CSV ledger export; a top-mentors leaderboard; dark mode.
- Beyond the brief: an in-app **Demo guide** that lists all 14 self-test scenarios and switches to the right member and page in one click; a ledger with a **running balance** per row; and a platform-wide credit audit (escrow pool).

**Design decisions** (be ready to explain these)
- **Escrow.** Booked credits move to a `POOL` account. They go to the mentor on completion or back to the learner on cancel. With a 50% late-cancel refund, the unrefunded half stays in the pool and shows in the audit. So the rule "credits are never created or lost" holds: total member credits + pool = 10 × members.
- A learner can't cancel after the session has started. That would let them claw back credits after the session already took place.
- The overlap check covers sessions you are **teaching** as well as ones you're learning.
- A mentor can't publish slots that clash with their own existing slots.
- Demo data is generated relative to the current time. A session ~1h away (for the 50% refund demo), one ~5h away (full refund) and one that started 30 min ago (mentor completion) always exist. If nobody has used the demo for 6 hours it re-seeds itself, so slots never all end up in the past. Use *Reset demo* any time.

**AI tools used:** _fill in (e.g. Claude)_

**Known issues**
- There is no real authentication; switching demo members stands in for it, as the brief asks.
- On free hosts without a persistent disk, data resets when the server restarts.

## Demo members (fictional)
| Member | Good for demonstrating |
|---|---|
| Ishaan Rao | Fresh member with 10 credits: book a 3-credit session → 7 |
| Kabir Singh | Holds a booking ~1h away (cancel → 50%) and one ~5h away (cancel → full) |
| Aarav Mehta | Mentor with a session that has started: Mark completed → earns credits |
| Meera Iyer | Has a completed, unrated session: rate it, then try rating it again |
| Zoya Khan | Has 4 credits: try the 5-credit "Fingerstyle Guitar" → not enough credits. Also holds the only slot of "Portfolio Review" (Fully Booked) |
| Ishaan, overlap | "Typography for Screens" and "Public Speaking Warm-ups" both have a slot tomorrow at 9 PM: book one, then the other → time clash |

Easiest way to demo: click **Demo guide** in the top bar.
