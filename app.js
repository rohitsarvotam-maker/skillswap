/* SkillSwap frontend. All rules are enforced by the Python API; this file only displays results. */
(() => {
  "use strict";

  // ------------------------------------------------------------------ helpers
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const store = {
    get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };

  const CAT_COLORS = {
    Programming: "#1f3b73", Data: "#2563a8", Design: "#c2417a", Music: "#c4382c",
    Languages: "#5b7d1e", Academics: "#a65a00", Lifestyle: "#7a4fb5",
  };
  const LEVEL_N = { Beginner: 1, Intermediate: 2, Advanced: 3 };

  const ICON = {
    clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    cal: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>',
    user: '<svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/></svg>',
    tag: '<svg viewBox="0 0 24 24"><path d="M3 12V3h9l9 9-9 9-9-9z"/><circle cx="7.5" cy="7.5" r="1.5"/></svg>',
    hash: '<svg viewBox="0 0 24 24"><path d="M4 9h16M4 15h16M10 3L8 21M16 3l-2 18"/></svg>',
    check: '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7"/></svg>',
    search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>',
    wallet: '<svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="14" rx="3"/><path d="M3 10h18M16 15h2"/></svg>',
    book: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>',
    teach: '<svg viewBox="0 0 24 24"><path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M7 10.5V16c0 1.5 2.2 3 5 3s5-1.5 5-3v-5.5"/></svg>',
    info: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>',
    x: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  };

  const initials = (name) => name.split(/\s+/).map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  const avatar = (name, color, cls = "") => `<span class="avatar ${cls}" style="--c:${esc(color)}" aria-hidden="true">${esc(initials(name))}</span>`;
  const plural = (n, w) => `${n} ${n === 1 ? w : w.endsWith("y") ? w.slice(0, -1) + "ies" : w + "s"}`;

  const dtf = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
  const tf = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
  const dayf = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long" });
  const fmt = (ms) => dtf.format(new Date(ms));
  const fmtTime = (ms) => tf.format(new Date(ms));
  const dayKey = (ms) => new Date(ms).toDateString();

  function rel(ms) {
    const diff = ms - Date.now();
    const abs = Math.abs(diff);
    const m = Math.round(abs / 60000);
    let s;
    if (m < 1) s = "now";
    else if (m < 60) s = `${m}m`;
    else if (m < 60 * 24) s = `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}`;
    else s = `${Math.round(m / 1440)}d`;
    if (s === "now") return "right now";
    return diff > 0 ? `in ${s}` : `${s} ago`;
  }

  function dayLabel(ms) {
    const d = new Date(ms), today = new Date();
    const t0 = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
    const diff = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() - t0) / 86400000);
    if (diff === 0) return "Today";
    if (diff === 1) return "Tomorrow";
    if (diff === -1) return "Yesterday";
    return dayf.format(d);
  }

  function debounce(fn, ms) {
    let t;
    return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  }

  // ------------------------------------------------------------------ API
  class ApiError extends Error {
    constructor(msg, data) { super(msg); this.data = data || {}; }
  }

  async function api(path, { method = "GET", body } = {}) {
    let res;
    try {
      res = await fetch(path, {
        method,
        headers: body ? { "Content-Type": "application/json" } : {},
        body: body ? JSON.stringify(body) : undefined,
      });
    } catch {
      throw new ApiError("Can't reach the server. Check your connection and try again.");
    }
    let data = null;
    try { data = await res.json(); } catch { /* non-JSON */ }
    if (!res.ok) throw new ApiError((data && data.error) || `Request failed (${res.status}).`, data);
    return data;
  }

  const q = (params) => new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null)).toString();

  // ------------------------------------------------------------------ toasts
  function toast(kind, title, msg = "") {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.setAttribute("role", kind === "error" ? "alert" : "status");
    const icon = kind === "success" ? "✓" : kind === "error" ? "!" : "i";
    el.innerHTML = `<span class="t-icon">${icon}</span><div><strong>${esc(title)}</strong>${msg ? `<p>${esc(msg)}</p>` : ""}</div>`;
    $("#toasts").append(el);
    while ($("#toasts").children.length > 3) $("#toasts").firstElementChild.remove();
    const kill = () => { el.classList.add("out"); setTimeout(() => el.remove(), 250); };
    el.addEventListener("click", kill);
    setTimeout(kill, kind === "error" ? 6000 : 4200);
  }
  const fail = (err, title = "Not allowed") => toast("error", title, err.message || String(err));

  // ------------------------------------------------------------------ modal
  let lastFocus = null;
  function openModal(html) {
    lastFocus = document.activeElement;
    $("#modal .modal").classList.remove("wide");
    $("#modal-body").innerHTML = html;
    $("#modal").hidden = false;
    document.body.style.overflow = "hidden";
    setTimeout(() => ($("#modal-body [autofocus]") || $("#modal .modal-close")).focus(), 30);
  }
  function closeModal() {
    $("#modal").hidden = true;
    document.body.style.overflow = "";
    if (lastFocus && document.body.contains(lastFocus)) lastFocus.focus();
  }
  $("#modal").addEventListener("click", (e) => {
    if (e.target.id === "modal" || e.target.closest("[data-close]")) closeModal();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#modal").hidden) closeModal(); });

  function confirmDialog({ title, body, confirmText = "Confirm", danger = false }) {
    return new Promise((resolve) => {
      openModal(`
        <h2 id="modal-title">${esc(title)}</h2>
        <div class="lead">${body}</div>
        <div class="modal-actions">
          <button class="btn ghost" data-act="no">Keep it</button>
          <button class="btn ${danger ? "danger" : "primary"}" data-act="yes" autofocus>${esc(confirmText)}</button>
        </div>`);
      const done = (v) => { closeModal(); resolve(v); };
      $('#modal [data-act="yes"]').onclick = () => done(true);
      $('#modal [data-act="no"]').onclick = () => done(false);
      $("#modal .modal-close").onclick = () => done(false);
    });
  }

  // ------------------------------------------------------------------ state
  const state = {
    config: null,
    members: [],
    me: null,
    tab: "market",
    sessionFilter: "",
    sessionView: store.get("ss-view", "list"),
  };
  const meObj = () => state.members.find((m) => m.id === state.me);

  // ------------------------------------------------------------------ members & header
  async function loadMembers() {
    state.members = await api("/api/members");
    const sel = $("#member-select");
    const prev = $("#balance-value").textContent;
    sel.innerHTML = state.members.map((m) => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join("");
    if (!state.members.some((m) => m.id === state.me)) state.me = state.members[0]?.id;
    sel.value = state.me;
    const me = meObj();
    if (me) {
      const av = $("#me-avatar");
      av.style.setProperty("--c", me.color);
      av.textContent = initials(me.name);
      $("#balance-value").textContent = me.balance;
      if (prev !== "–" && prev !== String(me.balance)) {
        const chip = $("#balance-chip");
        chip.classList.remove("bump"); void chip.offsetWidth; chip.classList.add("bump");
      }
    }
  }

  async function loadActiveCount() {
    const s = await api(`/api/sessions?${q({ member: state.me })}`);
    const el = $("#active-count");
    el.hidden = !s.active;
    el.textContent = s.active;
    return s;
  }

  // ------------------------------------------------------------------ routing
  const VIEWS = { market: renderMarket, wallet: renderWallet, sessions: renderSessions, mentor: renderMentor };

  function route() {
    const tab = (location.hash || "#market").slice(1);
    state.tab = VIEWS[tab] ? tab : "market";
    $$(".view").forEach((v) => (v.hidden = v.id !== `view-${state.tab}`));
    $$(".tabs a").forEach((a) => {
      const on = a.dataset.tab === state.tab;
      a.classList.toggle("active", on);
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    return renderCurrent();
  }

  async function renderCurrent() {
    try {
      await VIEWS[state.tab]();
    } catch (e) {
      fail(e, "Couldn't load this page");
    }
  }

  async function refresh() {
    try {
      await Promise.all([loadMembers(), loadActiveCount()]);
    } catch (e) { fail(e, "Couldn't refresh"); }
    await renderCurrent();
  }

  // ------------------------------------------------------------------ MARKETPLACE
  const filters = () => ({
    q: $("#f-q").value.trim(),
    category: $("#f-category").value,
    level: $("#f-level").value,
    sort: $("#f-sort").value,
  });

  function levelHtml(level) {
    const n = LEVEL_N[level] || 1;
    return `<span class="level"><i>${[1, 2, 3].map((i) => `<b class="${i <= n ? "on" : ""}"></b>`).join("")}</i>${esc(level)}</span>`;
  }

  function starsHtml(avg, count) {
    if (avg == null) return `<span class="stars"><span class="muted">No ratings yet</span></span>`;
    return `<span class="stars">★ ${Number(avg).toFixed(1)} <span class="muted">(${count})</span></span>`;
  }

  function slotsHtml(n) {
    const cls = n === 0 ? "none" : n <= 1 ? "low" : "";
    return `<span class="slots-left ${cls}">${n === 0 ? "Fully Booked" : `${plural(n, "open slot")}`}</span>`;
  }

  function offerCard(o) {
    const cat = CAT_COLORS[o.category] || "#1f3b73";
    let cta;
    if (o.is_mine) cta = `<span class="btn sm disabled" aria-disabled="true">Your offer</span>`;
    else if (o.fully_booked) cta = `<span class="btn sm disabled" aria-disabled="true">Fully Booked</span>`;
    else cta = `<span class="btn sm primary">Book</span>`;
    return `
      <article class="offer ${o.fully_booked ? "full" : ""}" style="--cat:${cat}" tabindex="0" role="button"
               data-offer="${o.id}" aria-label="${esc(o.title)} by ${esc(o.mentor_name)}, ${o.cost} credits${o.fully_booked ? ", fully booked" : ""}">
        <div class="offer-top">
          <span class="cat-chip">${esc(o.category)}</span>
          ${levelHtml(o.level)}
        </div>
        <h3>${esc(o.title)}</h3>
        <div class="mentor-line">${avatar(o.mentor_name, o.mentor_color, "sm")}${esc(o.mentor_name)}${o.is_mine ? ' <span class="muted">(you)</span>' : ""}</div>
        <div class="offer-meta">
          <span>${ICON.clock}${o.duration} min</span>
          ${starsHtml(o.avg_rating, o.rating_count)}
          ${slotsHtml(o.open_slots)}
        </div>
        <div class="offer-foot">
          <span class="price">${o.cost}<small>credit${o.cost === 1 ? "" : "s"}</small></span>
          ${cta}
        </div>
      </article>`;
  }

  async function renderMarket() {
    const f = filters();
    const [offers, all, recs] = await Promise.all([
      api(`/api/offers?${q({ member: state.me, ...f })}`),
      api(`/api/offers?${q({ member: state.me })}`),
      api(`/api/recommendations?${q({ member: state.me })}`),
    ]);

    const mentors = new Set(all.map((o) => o.mentor_id)).size;
    const openSlots = all.reduce((s, o) => s + o.open_slots, 0);
    $("#hero-stats").innerHTML = `
      <div><dt>Offers</dt><dd>${all.length}</dd></div>
      <div><dt>Open slots</dt><dd>${openSlots}</dd></div>
      <div><dt>Mentors</dt><dd>${mentors}</dd></div>`;

    const active = Object.values(f).some(Boolean);
    $("#result-count").textContent = active
      ? `${plural(offers.length, "offer")} match your search`
      : `Showing all ${plural(offers.length, "offer")}`;

    $("#offer-grid").innerHTML = offers.length
      ? offers.map(offerCard).join("")
      : `<div class="empty">
           <div class="art">${ICON.search}</div>
           <h3>No offers match</h3>
           <p>Try a different search term, or clear the category and level filters.</p>
           <button class="btn ghost" data-clear>Clear filters</button>
         </div>`;

    const box = $("#recs");
    box.hidden = !recs.offers.length;
    if (recs.offers.length) {
      $("#recs-why").textContent = `Because you've booked ${recs.categories.slice(0, 2).join(" & ")} before`;
      $("#recs-row").innerHTML = recs.offers.map((o) => `
        <button class="rec" style="--cat:${CAT_COLORS[o.category] || "#1f3b73"}" data-offer="${o.id}">
          <span class="cat-chip">${esc(o.category)}</span>
          <strong>${esc(o.title)}</strong>
          <span class="muted">${esc(o.mentor_name)} · ${o.cost} credits · ${plural(o.open_slots, "slot")}</span>
        </button>`).join("");
    }
  }

  // Offer modal + booking flow ------------------------------------------------
  async function openOffer(id) {
    let o;
    try { o = await api(`/api/offers/${id}?${q({ member: state.me })}`); }
    catch (e) { return fail(e, "Couldn't open offer"); }

    const groups = {};
    o.slots.forEach((s) => (groups[dayKey(s.start_ms)] ||= []).push(s));
    const slotBtn = (s) => {
      const label = s.state === "open" ? (o.is_mine ? "Yours" : "Available")
        : s.state === "past" ? "Past" : s.mine ? "Booked by you" : "Taken";
      return `<button class="slot ${s.state} ${s.mine ? "mine" : ""}" data-slot="${s.id}" data-start="${s.start_ms}" data-state="${s.state}">
                ${esc(fmtTime(s.start_ms))}<small>${label}</small></button>`;
    };

    let notice = "";
    if (o.is_mine) notice = `<div class="notice info">${ICON.info}<span>This is your own offer. You can't book it. Switch to another member to test booking.</span></div>`;
    else if (o.fully_booked) notice = `<div class="notice warn">${ICON.info}<span><b>Fully Booked.</b> Every future slot of this offer has been taken.</span></div>`;

    openModal(`
      <span class="cat-chip" style="--cat:${CAT_COLORS[o.category] || "#1f3b73"}">${esc(o.category)}</span>
      <h2 id="modal-title" style="margin-top:10px">${esc(o.title)}</h2>
      <div class="modal-meta">
        <span class="mentor-line">${avatar(o.mentor_name, o.mentor_color, "sm")}${esc(o.mentor_name)}</span>
        <span class="muted">·</span>${levelHtml(o.level)}
        <span class="muted">·</span><span class="muted">${o.duration} min</span>
        <span class="muted">·</span>${starsHtml(o.avg_rating, o.rating_count)}
      </div>
      <div class="modal-meta"><span class="price">${o.cost}<small>credits per session</small></span><span style="margin-left:auto">${slotsHtml(o.open_slots)}</span></div>
      ${notice}
      <div id="slot-area">
        ${Object.values(groups).map((list) => `
          <div class="day-group">
            <h4>${esc(dayLabel(list[0].start_ms))}</h4>
            <div class="slot-grid">${list.map(slotBtn).join("")}</div>
          </div>`).join("") || '<p class="muted" style="margin-top:16px">This offer has no time slots.</p>'}
      </div>
      <div id="confirm-area"></div>`);

    $$("#modal .slot").forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.state === "open" && !o.is_mine) showConfirm(o, +b.dataset.slot, +b.dataset.start);
      else attemptBook(o, +b.dataset.slot); // server explains why it's blocked
    }));
  }

  function showConfirm(o, slotId, start) {
    const me = meObj();
    const after = me.balance - o.cost;
    $$("#modal .slot").forEach((b) => b.style.outline = +b.dataset.slot === slotId ? "2px solid var(--primary)" : "");
    $("#confirm-area").innerHTML = `
      <div class="confirm-box">
        <div class="line"><span>Session</span><b>${esc(fmt(start))}</b></div>
        <div class="line"><span>Your balance</span><b>${me.balance} credits</b></div>
        <div class="line"><span>Cost</span><b>−${o.cost}</b></div>
        <div class="line total"><span>Balance after booking</span><b style="color:${after < 0 ? "var(--danger)" : "inherit"}">${after} credits</b></div>
      </div>
      ${after < 0 ? `<div class="notice warn">${ICON.info}<span>You don't have enough credits for this session.</span></div>` : ""}
      <div class="modal-actions">
        <button class="btn ghost" data-close>Cancel</button>
        <button class="btn primary" id="confirm-book" autofocus>Confirm booking · ${o.cost} credits</button>
      </div>`;
    $("#confirm-book").focus();
    $("#confirm-book").onclick = () => attemptBook(o, slotId);
  }

  async function attemptBook(o, slotId) {
    const btn = $("#confirm-book");
    if (btn) btn.disabled = true;
    try {
      const r = await api("/api/bookings", { method: "POST", body: { member_id: state.me, slot_id: slotId } });
      openModal(`
        <div class="success-mark">${ICON.check}</div>
        <h2 id="modal-title">You're booked!</h2>
        <p class="lead">${esc(r.title)} · ${esc(fmt(r.start_ms))}</p>
        <div class="booking-id">
          <div><div class="muted" style="font-size:.78rem;font-weight:600">Booking ID</div><div class="mono">${esc(r.booking_id)}</div></div>
          <button class="btn sm ghost" id="copy-id">Copy</button>
        </div>
        <div class="confirm-box">
          <div class="line"><span>Credits deducted</span><b>−${r.cost}</b></div>
          <div class="line total"><span>New balance</span><b>${r.balance} credits</b></div>
        </div>
        <div class="modal-actions">
          <button class="btn ghost" data-close>Keep browsing</button>
          <a class="btn primary" href="#sessions" data-close autofocus>View My Sessions</a>
        </div>`);
      $("#copy-id").onclick = () => { navigator.clipboard?.writeText(r.booking_id); toast("info", "Booking ID copied"); };
      toast("success", `Booked · ${r.booking_id}`, `${r.cost} credits deducted. New balance: ${r.balance}.`);
      refresh();
    } catch (e) {
      if (btn) btn.disabled = false;
      fail(e, "Booking blocked");
    }
  }

  // ------------------------------------------------------------------ WALLET
  const TYPE_ICON = { Booking: "−", Refund: "↺", Earning: "+" };

  async function renderWallet() {
    const [w, a] = await Promise.all([api(`/api/wallet?${q({ member: state.me })}`), api("/api/audit")]);
    const me = meObj();
    $("#export-csv").href = `/api/wallet.csv?${q({ member: state.me })}`;
    const sign = (n) => (n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : "0");

    $("#balance-card").innerHTML = `
      <div class="label">${esc(me?.name || "")} · current balance</div>
      <div class="big">${w.balance}<small>credits</small></div>
      <div class="equation" aria-label="Reconciliation">
        <span>${w.starting} starting</span><span>${sign(w.ledger_sum)} ledger</span><span>= ${w.starting + w.ledger_sum}</span>
        <span class="${w.reconciled ? "ok" : "bad"}">${w.reconciled ? "✓ Reconciled" : "✗ Mismatch"}</span>
      </div>
      <div class="sub">${w.in_escrow ? `${w.in_escrow} credit${w.in_escrow === 1 ? "" : "s"} committed to upcoming sessions` : "No credits committed to upcoming sessions"}</div>`;

    $("#audit-card").innerHTML = `
      <div class="check ${a.conserved && a.pool_ok ? "" : "fail"}"><i>${a.conserved && a.pool_ok ? "✓" : "!"}</i>
        <span>${a.conserved && a.pool_ok ? "Every credit is accounted for" : "Credit totals don't add up"}</span></div>
      <dl>
        <dt>Credits issued to members</dt><dd>${a.expected_total}</dd>
        <dt>Held in member wallets</dt><dd>${a.actual_total - a.pool}</dd>
        <dt>Held for booked sessions</dt><dd>${a.in_escrow}</dd>
        <dt>Kept from late cancellations</dt><dd>${a.forfeited}</dd>
      </dl>
      <p class="muted" style="font-size:.8rem">Booked credits wait in escrow and reach the mentor only on completion.</p>`;

    $("#ledger-count").textContent = plural(w.entries.length, "entry");
    $("#ledger").innerHTML = w.entries.length ? `
      <div class="table-wrap"><table>
        <thead><tr><th>Date</th><th>Type</th><th>Session</th><th class="r">Amount</th><th class="r c-run">Balance</th></tr></thead>
        <tbody>${w.entries.map((e) => `
          <tr>
            <td class="c-date">${esc(fmt(e.created_at))}</td>
            <td><span class="type ${esc(e.type)}"><i>${TYPE_ICON[e.type] || "•"}</i>${esc(e.type)}</span></td>
            <td><div>${esc(e.session_title || e.note)}</div><div class="muted mono">${esc(e.booking_id || "")}</div></td>
            <td class="c-amt amount ${e.amount > 0 ? "pos" : "neg"}">${sign(e.amount)}</td>
            <td class="c-run">${e.balance_after}</td>
          </tr>`).join("")}
          <tr><td class="c-date muted">Start</td><td colspan="2" class="muted">Starting credits for every new member</td><td class="c-amt amount">+${w.starting}</td><td class="c-run">${w.starting}</td></tr>
        </tbody></table></div>`
      : `<div class="empty"><div class="art">${ICON.wallet}</div><h3>No transactions yet</h3>
           <p>You have your ${w.starting} starting credits. Book a session and it will show up here.</p>
           <a class="btn primary" href="#market">Browse the marketplace</a></div>`;
  }

  // ------------------------------------------------------------------ MY SESSIONS
  function dateTile(ms) {
    const d = new Date(ms);
    return `<div class="date-tile" aria-hidden="true">
      <div class="m">${d.toLocaleString(undefined, { month: "short" })}</div>
      <div class="d">${d.getDate()}</div>
      <div class="w">${d.toLocaleString(undefined, { weekday: "short" })}</div></div>`;
  }

  function sessionCard(s) {
    let actions = "";
    if (s.status === "Booked") {
      if (s.can_cancel) {
        const hint = s.refund_kind === "full"
          ? `Full refund of ${s.refund_preview} if cancelled now`
          : `Under 2h: refund ${s.refund_preview} of ${s.cost}`;
        actions = `<button class="btn sm danger" data-cancel="${esc(s.id)}">Cancel</button>
                   <span class="hint ${s.refund_kind === "half" ? "warn" : ""}">${hint}</span>`;
      } else {
        actions = `<button class="btn sm disabled" aria-disabled="true" data-cancel="${esc(s.id)}">Cancel</button><span class="hint">Started · waiting for the mentor to mark it complete</span>`;
      }
    } else if (s.status === "Completed") {
      actions = s.rating
        ? `<div class="rated" role="group" aria-label="You rated ${s.rating} out of 5">${[1, 2, 3, 4, 5].map((n) =>
            `<button class="rate-again" data-rate="${esc(s.id)}" data-n="${n}" aria-label="Rate again ${n}" style="color:${n <= s.rating ? "var(--star)" : "var(--surface-3)"}">★</button>`).join("")}<span class="muted">your rating</span></div>
           <button class="btn sm disabled" aria-disabled="true" data-cancel="${esc(s.id)}">Cancel</button>`
        : `<div class="rate" role="group" aria-label="Rate this session">${[1, 2, 3, 4, 5].map((n) =>
            `<button data-rate="${esc(s.id)}" data-n="${n}" aria-label="${n} star${n > 1 ? "s" : ""}">★</button>`).join("")}</div>
           <span class="hint">Rate this session (once)</span>
           <button class="btn sm disabled" aria-disabled="true" data-cancel="${esc(s.id)}">Cancel</button>`;
    } else {
      actions = `<span class="hint">Refunded ${s.refund ?? 0} of ${s.cost} credits</span>`;
    }
    return `
      <article class="session ${s.status}">
        ${dateTile(s.start_ms)}
        <div class="session-main">
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><span class="pill ${s.status}">${s.status}</span><span class="muted mono">${esc(s.id)}</span></div>
          <h3>${esc(s.title)}</h3>
          <div class="session-sub">
            <span>${ICON.user}${esc(s.mentor_name)}</span>
            <span>${ICON.clock}${esc(fmtTime(s.start_ms))} · ${s.duration} min · ${esc(rel(s.start_ms))}</span>
            <span>${ICON.tag}${s.cost} credit${s.cost === 1 ? "" : "s"}</span>
          </div>
        </div>
        <div class="session-actions">${actions}</div>
      </article>`;
  }

  async function renderSessions() {
    const data = await loadActiveCount();
    const max = data.limit;
    $("#active-meter").innerHTML = `
      <span>Active bookings</span>
      <span class="bars ${data.active >= max ? "max" : ""}">${Array.from({ length: max }, (_, i) => `<b class="${i < data.active ? "on" : ""}"></b>`).join("")}</span>
      <span>${data.active}/${max}</span>`;

    const counts = { "": data.sessions.length };
    data.sessions.forEach((s) => (counts[s.status] = (counts[s.status] || 0) + 1));
    $$("#session-filter .chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.status === state.sessionFilter);
      c.setAttribute("aria-selected", c.dataset.status === state.sessionFilter);
      c.innerHTML = `${c.dataset.status || "All"}<span class="n">${counts[c.dataset.status] || 0}</span>`;
    });

    $$(".view-toggle button").forEach((b) => b.classList.toggle("on", b.dataset.view === state.sessionView));
    const cal = state.sessionView === "calendar";
    $("#session-list").hidden = cal;
    $("#session-cal").hidden = !cal;
    if (cal) return renderCalendar(data.sessions);

    const list = data.sessions.filter((s) => !state.sessionFilter || s.status === state.sessionFilter);
    $("#session-list").innerHTML = list.length ? list.map(sessionCard).join("") : `
      <div class="empty card"><div class="art">${ICON.book}</div>
        <h3>${state.sessionFilter ? `No ${state.sessionFilter.toLowerCase()} sessions` : "No sessions yet"}</h3>
        <p>${state.sessionFilter ? "Try another filter." : "Find something you want to learn and book your first session."}</p>
        ${state.sessionFilter ? "" : '<a class="btn primary" href="#market">Browse the marketplace</a>'}</div>`;
  }

  async function renderCalendar(learning) {
    const teaching = (await api(`/api/mentor?${q({ member: state.me })}`)).bookings;
    const keep = (s) => !state.sessionFilter || s.status === state.sessionFilter;
    const events = [
      ...learning.filter(keep).map((s) => ({ ...s, role: "learn" })),
      ...teaching.filter(keep).map((s) => ({ ...s, role: "teach" })),
    ].sort((a, b) => a.start_ms - b.start_ms);
    const t = new Date(); t.setHours(0, 0, 0, 0);
    const days = Array.from({ length: 7 }, (_, i) => new Date(t.getTime() + i * 86400000));
    $("#session-cal").innerHTML = `
      <div class="week">${days.map((d, i) => {
        const evs = events.filter((e) => dayKey(e.start_ms) === d.toDateString());
        return `<div class="day ${i === 0 ? "today" : ""}">
          <div class="day-head"><b>${d.getDate()}</b><span>${i === 0 ? "Today" : d.toLocaleString(undefined, { weekday: "short" })}</span></div>
          <div class="day-body">${evs.length ? evs.map((e) => `
            <div class="ev ${e.role === "teach" ? "teach" : ""} ${e.status}" title="${esc(e.id)} · ${esc(e.status)}">
              <span class="t">${esc(fmtTime(e.start_ms))} · ${e.duration}m</span>
              <b>${esc(e.title)}</b>
              <span class="muted">${e.role === "teach" ? `Teaching ${esc(e.learner_name)}` : `with ${esc(e.mentor_name)}`}</span>
            </div>`).join("") : '<span class="day-empty">Free</span>'}</div>
        </div>`;
      }).join("")}</div>
      <div class="legend"><span><i style="background:var(--primary)"></i>Learning</span><span><i style="background:var(--accent)"></i>Teaching</span><span class="muted">Next 7 days · cancelled sessions are struck through</span></div>`;
  }

  // ------------------------------------------------------------------ DEMO GUIDE
  const SCENARIOS = [
    ["Book a 3-credit session with 10 credits", "Balance becomes 7; ledger shows a booking", "ishaan", "market", "Figma UI Design Fundamentals"],
    ["Book a 5-credit session with 4 credits", "Blocked: not enough credits", "zoya", "market", "Fingerstyle Guitar Techniques"],
    ["Book your own offer", "Blocked with a clear message", "aarav", "market", "Python Basics for Absolute Beginners"],
    ["Book a slot already taken by someone else", "Blocked: slot unavailable (Fully Booked offer)", "ishaan", "market", "Portfolio Review & Critique"],
    ["Hold 3 active bookings and try a fourth", "Blocked: booking limit reached", "ishaan", "market", null],
    ["Book two sessions at overlapping times", "Second booking is blocked (try the 9 PM slots tomorrow)", "ishaan", "market", "Typography for Screens"],
    ["Cancel 5 hours before start (cost 3)", "Full refund of 3 credits; slot reopens", "kabir", "sessions", null],
    ["Cancel 1 hour before start (cost 3)", "Refund of 1 credit (50% rounded down)", "kabir", "sessions", null],
    ["Try to cancel a Completed session", "Not allowed", "meera", "sessions", null],
    ["Mentor marks a session Completed before it starts", "Not allowed", "meera", "mentor", null],
    ["Mentor marks a session Completed after it starts", "Mentor wallet increases; ledger entry added", "aarav", "mentor", null],
    ["Rate a completed session twice", "Second rating is blocked", "meera", "sessions", null],
    ["Create an offer with no time slot", "Rejected with an error", "aarav", "mentor", null],
    ["Refresh the page", "Balances, bookings, ratings and offers remain", null, null, null],
  ];

  function openGuide() {
    const done = new Set(JSON.parse(store.get("ss-guide", "[]")));
    const name = (id) => state.members.find((m) => m.id === id)?.name.split(" ")[0] || "";
    openModal(`
      <h2 id="modal-title">Demo guide · self-test scenarios</h2>
      <p class="lead">Every scenario from the brief. <b>Go</b> switches to the right member and opens the right page; then do the action and check the message.</p>
      <ol class="scn">${SCENARIOS.map(([what, exp, who], i) => `
        <li class="${done.has(i) ? "done" : ""}">
          <div><div class="what">${esc(what)}</div><div class="exp">Expected: ${esc(exp)}</div>${who ? `<div class="who">As ${esc(name(who))}</div>` : ""}</div>
          <button class="btn sm ${who ? "soft" : "ghost"}" data-scn="${i}">${who ? "Go" : "Reload now"}</button>
        </li>`).join("")}</ol>
      <div class="modal-actions"><button class="btn ghost" data-guide-clear>Clear ticks</button><button class="btn primary" data-close>Done</button></div>`);
    $$("#modal [data-scn]").forEach((b) => b.addEventListener("click", () => runScenario(+b.dataset.scn)));
    $("#modal [data-guide-clear]").onclick = () => { store.set("ss-guide", "[]"); openGuide(); };
    $("#modal .modal").classList.add("wide");
  }

  async function runScenario(i) {
    const done = new Set(JSON.parse(store.get("ss-guide", "[]")));
    done.add(i); store.set("ss-guide", JSON.stringify([...done]));
    const [, , who, tab, offerTitle] = SCENARIOS[i];
    if (!who) return location.reload();
    closeModal();
    state.me = who; store.set("ss-member", who);
    state.sessionFilter = ""; state.sessionView = "list";
    await loadMembers(); await loadActiveCount();
    if (location.hash !== `#${tab}`) location.hash = tab; else await renderCurrent();
    toast("info", `Now acting as ${meObj().name}`, SCENARIOS[i][0]);
    if (offerTitle) {
      const found = await api(`/api/offers?${q({ member: who, q: offerTitle })}`);
      if (found[0]) openOffer(found[0].id);
    }
  }

  async function cancelSession(id) {
    const data = await api(`/api/sessions?${q({ member: state.me })}`);
    const s = data.sessions.find((x) => x.id === id);
    if (!s) return;
    if (!s.can_cancel) {
      try { await api(`/api/bookings/${encodeURIComponent(id)}/cancel`, { method: "POST", body: { member_id: state.me } }); }
      catch (e) { fail(e, "Can't cancel"); }
      return;
    }
    const body = s.can_cancel
      ? (s.refund_kind === "full"
        ? `<b>${esc(s.title)}</b> starts ${esc(rel(s.start_ms))}, more than 2 hours away, so you get a <b>full refund of ${s.refund_preview} credits</b>. The slot will reopen for others.`
        : `<b>${esc(s.title)}</b> starts ${esc(rel(s.start_ms))}, less than 2 hours away. You'll get <b>${s.refund_preview} of ${s.cost} credits</b> back (50%, rounded down).`)
      : "This session can't be cancelled.";
    const ok = await confirmDialog({ title: `Cancel ${id}?`, body, confirmText: "Cancel session", danger: true });
    if (!ok) return;
    try {
      const r = await api(`/api/bookings/${encodeURIComponent(id)}/cancel`, { method: "POST", body: { member_id: state.me } });
      toast("success", "Session cancelled", `Refunded ${r.refund} credit${r.refund === 1 ? "" : "s"}${r.forfeited ? ` (${r.forfeited} kept for late cancel)` : ""}. Slot reopened.`);
      refresh();
    } catch (e) { fail(e, "Can't cancel"); }
  }

  async function rateSession(id, n) {
    try {
      const r = await api(`/api/bookings/${encodeURIComponent(id)}/rate`, { method: "POST", body: { member_id: state.me, rating: n } });
      toast("success", `Thanks for rating ${"★".repeat(r.rating)}`, `The offer's average is now ${r.offer_avg} from ${plural(r.offer_count, "rating")}.`);
      refresh();
    } catch (e) { fail(e, "Rating not saved"); }
  }

  // ------------------------------------------------------------------ MENTOR DESK
  function mentorBooking(b) {
    let btn;
    if (b.status === "Completed") btn = `<span class="pill Completed">Completed</span>`;
    else if (b.status === "Cancelled") btn = `<span class="pill Cancelled">Cancelled</span><button class="btn sm disabled" aria-disabled="true" data-complete="${esc(b.id)}">Mark completed</button>`;
    else if (b.can_complete) btn = `<span class="pill live">Started</span><button class="btn sm success" data-complete="${esc(b.id)}">Mark completed · +${b.cost}</button>`;
    else btn = `<span class="pill Booked">Booked</span><button class="btn sm disabled" aria-disabled="true" data-complete="${esc(b.id)}" title="Available after the session starts">Mark completed</button>`;
    return `
      <div class="mb">
        <div class="mb-main">
          ${dateTile(b.start_ms)}
          <div>
            <h3>${esc(b.title)}</h3>
            <div class="sub"><span>${esc(b.learner_name)}</span><span>${esc(fmtTime(b.start_ms))} · ${esc(rel(b.start_ms))}</span><span class="mono">${esc(b.id)}</span><span>${b.cost} cr</span></div>
          </div>
        </div>
        <div class="mb-actions">${btn}</div>
      </div>`;
  }

  async function renderMentor() {
    const [d, lb] = await Promise.all([api(`/api/mentor?${q({ member: state.me })}`), api("/api/leaderboard")]);
    $("#earned").innerHTML = `<span>Earned from teaching</span><b>${d.earned}</b><span>credits</span>`;

    $("#mentor-bookings").innerHTML = d.bookings.length ? d.bookings.map(mentorBooking).join("") : `
      <div class="empty"><div class="art">${ICON.teach}</div><h3>No bookings yet</h3>
        <p>When someone books one of your offers it appears here. You earn the credits once you mark it completed.</p></div>`;

    $("#my-offer-count").textContent = plural(d.offers.length, "offer");
    $("#my-offers").innerHTML = d.offers.length ? d.offers.map((o) => `
      <div class="my-offer">
        <div><strong>${esc(o.title)}</strong><div class="sub">${esc(o.category)} · ${esc(o.level)} · ${o.duration} min · ${o.cost} cr</div></div>
        <div style="text-align:right">${starsHtml(o.avg_rating, o.rating_count)}<div class="sub">${slotsHtml(o.open_slots)}</div></div>
      </div>`).join("") : `<div class="empty" style="padding:20px"><h3>You haven't listed any skills</h3><p>Create your first offer with the form.</p></div>`;

    const max = Math.max(1, ...lb.map((m) => m.completed));
    $("#leaderboard").innerHTML = lb.map((m) => `
      <li>${avatar(m.name, m.color, "sm")}
        <div class="grow"><div style="display:flex;justify-content:space-between;gap:8px"><span>${esc(m.name)}${m.id === state.me ? ' <span class="muted">(you)</span>' : ""}</span>
        <span class="n">${m.completed}</span></div><div class="bar"><i style="width:${(m.completed / max) * 100}%"></i></div></div>
      </li>`).join("");
  }

  async function completeSession(id) {
    try {
      const r = await api(`/api/bookings/${encodeURIComponent(id)}/complete`, { method: "POST", body: { member_id: state.me } });
      toast("success", "Session completed", `+${r.earned} credits added to your wallet. Balance: ${r.balance}.`);
      refresh();
    } catch (e) { fail(e, "Can't complete"); }
  }

  // Offer form ---------------------------------------------------------------
  const pad = (n) => String(n).padStart(2, "0");
  const toLocalInput = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;

  function addSlotInput(value = "") {
    const now = new Date(), max = new Date(Date.now() + 7 * 86400000);
    const row = document.createElement("div");
    row.className = "slot-input";
    const n = $$(".slot-input").length + 1;
    row.innerHTML = `<input type="datetime-local" aria-label="Slot ${n} date and time" min="${toLocalInput(now)}" max="${toLocalInput(max)}" value="${value}">
      <button type="button" class="icon-btn" aria-label="Remove slot">${ICON.x}</button>`;
    row.querySelector("button").onclick = () => row.remove();
    $("#slot-inputs").append(row);
  }

  function showFieldErrors(errors) {
    $$("#offer-form [data-field]").forEach((f) => {
      const msg = errors[f.dataset.field] || "";
      f.classList.toggle("invalid", !!msg);
      $(".field-msg", f).textContent = msg;
    });
    const n = Object.keys(errors).length;
    const box = $("#offer-form-error");
    box.hidden = !n;
    box.textContent = n ? `Offer not created: please fix ${plural(n, "field")} below.` : "";
    if (n) $(`#offer-form [data-field="${Object.keys(errors)[0]}"] input, #offer-form [data-field="${Object.keys(errors)[0]}"] select`)?.focus();
  }

  function clientValidate(d) {
    const e = {};
    if (!d.title) e.title = "Title is required.";
    else if (d.title.length < 3) e.title = "Title must be 3–80 characters.";
    if (!d.category) e.category = "Choose a category.";
    if (!d.level) e.level = "Choose a level.";
    if (![30, 60].includes(d.duration)) e.duration = "Duration must be 30 or 60 minutes.";
    if (!/^\d+$/.test(String(d.costRaw)) || d.cost < 1 || d.cost > 5) e.cost = "Credit cost must be a whole number from 1 to 5.";
    if (d.blankSlots) e.slots = "Fill in or remove the empty slot.";
    else if (!d.slots.length) e.slots = "Add at least one time slot.";
    else if (d.slots.some((s) => s <= Date.now())) e.slots = "Every slot must be in the future.";
    return e;
  }

  async function submitOffer(ev) {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    const inputs = $$("#slot-inputs input");
    const d = {
      member_id: state.me,
      title: String(fd.get("title") || "").trim(),
      category: fd.get("category"),
      level: fd.get("level"),
      duration: Number(fd.get("duration")),
      costRaw: String(fd.get("cost") ?? "").trim(),
      blankSlots: inputs.length > 0 && inputs.some((i) => !i.value) && inputs.some((i) => i.value),
      slots: inputs.filter((i) => i.value).map((i) => new Date(i.value).getTime()),
    };
    d.cost = Number(d.costRaw);
    const errs = clientValidate(d);
    if (Object.keys(errs).length) { showFieldErrors(errs); return toast("error", "Offer not created", Object.values(errs)[0]); }

    const btn = $("#offer-form [type=submit]");
    btn.disabled = true;
    try {
      const r = await api("/api/offers", { method: "POST", body: { ...d, cost: d.costRaw } });
      showFieldErrors({});
      ev.target.reset();
      $("#slot-inputs").innerHTML = "";
      addSlotInput();
      toast("success", "Offer published", `"${r.title}" is live with ${plural(r.slots, "slot")}.`);
      refresh();
    } catch (e) {
      if (e.data.fields) showFieldErrors(e.data.fields);
      fail(e, "Offer not created");
    } finally { btn.disabled = false; }
  }

  // ------------------------------------------------------------------ events
  function bind() {
    window.addEventListener("hashchange", route);

    $("#member-select").addEventListener("change", (e) => {
      state.me = e.target.value;
      store.set("ss-member", state.me);
      const m = meObj();
      toast("info", `Now acting as ${m.name}`, `${plural(m.balance, "credit")} in wallet.`);
      refresh();
    });

    $("#theme-toggle").addEventListener("click", () => {
      const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = t;
      store.set("ss-theme", t);
    });

    $("#reset-btn").addEventListener("click", async () => {
      const ok = await confirmDialog({
        title: "Reset demo data?",
        body: "All bookings, offers, ratings and wallets go back to the starting demo data. This can't be undone.",
        confirmText: "Reset everything", danger: true,
      });
      if (!ok) return;
      try {
        await api("/api/reset", { method: "POST", body: {} });
        toast("success", "Demo data restored");
        refresh();
      } catch (e) { fail(e, "Reset failed"); }
    });

    const reMarket = debounce(() => renderMarket().catch((e) => fail(e)), 220);
    $("#f-q").addEventListener("input", reMarket);
    ["#f-category", "#f-level", "#f-sort"].forEach((s) => $(s).addEventListener("change", reMarket));
    const clear = () => { $("#filters").reset(); renderMarket().catch(fail); };
    $("#f-clear").addEventListener("click", clear);

    document.addEventListener("click", (e) => {
      const t = e.target;
      const offer = t.closest("[data-offer]");
      if (offer) return openOffer(offer.dataset.offer);
      if (t.closest("[data-clear]")) return clear();
      const c = t.closest("[data-cancel]");
      if (c) return cancelSession(c.dataset.cancel);
      const r = t.closest("[data-rate]");
      if (r) return rateSession(r.dataset.rate, Number(r.dataset.n));
      const m = t.closest("[data-complete]");
      if (m) return completeSession(m.dataset.complete);
      const chip = t.closest("#session-filter .chip");
      if (chip) { state.sessionFilter = chip.dataset.status; return renderSessions().catch(fail); }
    });
    document.addEventListener("keydown", (e) => {
      const offer = e.target.closest?.(".offer[data-offer]");
      if (offer && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openOffer(offer.dataset.offer); }
    });

    $$(".view-toggle button").forEach((b) => b.addEventListener("click", () => {
      state.sessionView = b.dataset.view; store.set("ss-view", state.sessionView);
      renderSessions().catch(fail);
    }));
    $("#guide-btn").addEventListener("click", openGuide);

    $("#offer-form").addEventListener("submit", submitOffer);
    $("#add-slot").addEventListener("click", () => addSlotInput());

    // Keep relative times and slot states fresh.
    setInterval(() => { if ($("#modal").hidden && !document.hidden) refresh(); }, 60000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  }

  // ------------------------------------------------------------------ init
  async function init() {
    bind();
    try {
      state.config = await api("/api/config");
      const opts = (arr) => arr.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
      $("#f-category").insertAdjacentHTML("beforeend", opts(state.config.categories));
      $("#f-level").insertAdjacentHTML("beforeend", opts(state.config.levels));
      $('#offer-form [name="category"]').insertAdjacentHTML("beforeend", opts(state.config.categories));
      $('#offer-form [name="level"]').insertAdjacentHTML("beforeend", opts(state.config.levels));
      addSlotInput();
      $("#offer-grid").innerHTML = '<div class="skeleton"></div>'.repeat(6);
      state.me = store.get("ss-member", null);
      await Promise.all([loadMembers(), null]);
      store.set("ss-member", state.me);
      await loadActiveCount();
      await route();
    } catch (e) {
      fail(e, "SkillSwap couldn't start");
    }
  }

  init();
})();
