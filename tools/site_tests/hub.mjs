/*
 * Copyright (c) 2026 ROKCT INTELLIGENCE (PTY) LTD
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU Affero General Public License as published
 * by the Free Software Foundation, version 3.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU Affero General Public License for more details.
 *
 * You should have received a copy of the GNU Affero General Public License
 * along with this program. If not, see <https://www.gnu.org/licenses/>.
 */
// The platform, played for the site's tests: made-up people and plans, answers shaped as the real server gives them
// (taken from it on 2026-12-23). Nothing is sent anywhere. The tests steer it at the addresses under /__.
import http from "node:http";

const RATE = 18; // rand for a dollar
const day = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
const plan = (name, cost, more = {}) => ({ name, plan_name: name, item: name, cost, currency: "USD", billing_cycle: /Yearly/.test(name) ? "Yearly" : "Monthly",
  billing_interval: "Monthly", trial_period_days: 7, is_free_plan: 0, is_ai: 1, plan_type: "Tenant", plan_category: "rokct", category: "rokct",
  allow_self_subscription: 1, storage_quota_gb: 10, features: ["Unlimited Sticks"], ...more });
const sold = (name, month, year, more) => [plan(`${name} (Monthly)`, month, more), plan(`${name} (Yearly)`, year, more)];
const STICK = { id: "s-1", name: "Sipho", role: "Sales", color: "#D9714E", pronouns: "he" };
const ask = (message, full, options) => ({ message, stick: STICK, asked_at: new Date(Date.now() - 36e5).toISOString(), question: full, site: null, answer_by: null, full, said: "", detail: "", draft: null,
  options: options.map(([id, label]) => ({ id, label })), typed: true, in_app: false });
const ERRORS = ["billing/pay.py:take:88", "crm/lead.py:save:41", "wallet/book.py:close:203", "tenders/feed.py:read:67", "telephony/line.py:ring:19", "erp/quote.py:send:132", "erp/stock.py:count:75", "mail/box.py:open:28", "tasks/board.py:move:54", "agent/plan.py:start:97"]
  .map((where, i) => ({ fingerprint: `f${i}`, where, error: `${["TimeoutError", "KeyError", "ValueError"][i % 3]}: made up`, tenants: 1 + (i % 2), times: 12 - i, last_seen: new Date(Date.now() - (i + 1) * 9e5).toISOString(), seen: i > 1, version: "1.25.0", commit: "abcdef012345",
    request_id: `req-${100 + i}`, path: "/api/v1/method/made.up", frames: [{ file: "api.py", function: "call", line: 12 }, { file: where.split(":")[0], function: where.split(":")[1], line: Number(where.split(":")[2]) }], reference: null }));
const fresh = () => ({
  plans: [...sold("Basic", 10, 100, { storage_quota_gb: 1 }), ...sold("Pro", 25, 225, { enable_tenders: 1 }), ...sold("Team", 40, 360, { storage_quota_gb: 20, enable_tenders: 1 }),
    ...sold("Ultra", 100, 800, { storage_quota_gb: 50, enable_tenders: 1 }),
    plan("Lending (Monthly)", 20, { plan_category: "lending", category: "lending" })],
  people: new Map([
    ["ann@made.example", { email: "ann@made.example", first: "Ann", pw: "right-password", site: "sunny" }],
    ["boss@made.example", { email: "boss@made.example", first: "Boss", pw: "right-password", site: null, code: "123456" }],
  ]),
  coupons: { FREE30: { days: 30 }, CARD60: { days: 60, card: true }, PROONLY: { days: 14, plans: ["Pro (Monthly)"] }, OLD: { no: "That coupon has expired." }, USED: { no: "That coupon has been used up." } },
  signups: new Map(), codes: new Map(), cards: new Map([["good-card", { state: "open" }], ["ended-card", { state: "open", ended: true }], ["saved-card", { state: "saved" }], ["closed-card", { state: "ended" }]]),
  asks: { Boss: [ask("m-1", "Should I restart the server tonight?", [["a", "Restart at 22:00"], ["deny", "Not tonight"]])],
    Ann: [ask("m-2", "Should I send the quote for 120 rolls?", [["yes", "Send the email"], ["deny", "Don't send"]]), ask("m-3", "Which photo goes on Saturday's post?", [])] },
  balance: null, engineDown: false, seen: [],
  invites: new Map([["sunny.made-up-secret", { business: "Sunny", email: "lerato@made.example" }]]),
  team: [{ user: "ann@made.example", full_name: "Ann Botha", owner: true, you: true, platform: false, can_take_off: false }, { user: "sipho@made.example", full_name: "Sipho Dube", owner: false, you: false, platform: false, can_take_off: true }],
  resets: new Map(), fails: new Map(), calls: [], down: false, slow: 0, n: 0,
});
let S = fresh();

class No extends Error { constructor(status, said) { super(said); this.status = status; } }
const rand = (p) => (p.cost * RATE).toFixed(2);
const say = (message, status_code = 200, data) => ({ message, status_code, ...(data ? { data } : {}) });
const checkout = (o) => ({ url: "https://sandbox.payfast.co.za/eng/process", fields: { merchant_id: "10000100", merchant_key: "made-up", frequency: "3", ...o, subscription_type: "1", cycles: "0", signature: "made-up" } });
const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "").slice(0, 40);

function signUp(p) {
  const email = String(p.email).trim().toLowerCase();
  if (p.password.length < 8) throw new No(417, "Password must be at least 8 characters long.");
  if (!/^\S+@\S+\.\S+$/.test(email)) throw new No(417, "You must provide a valid email address.");
  if (S.people.has(email)) throw new No(417, "A user with this email address already exists.");
  if (!slug(p.company_name)) throw new No(417, `'${p.company_name}' does not give a usable site name. Please choose a different company name.`);
  const pl = S.plans.find((x) => x.plan_name === p.plan);
  if (!pl) throw new No(417, `Subscription Plan '${p.plan}' not found.`);
  const code = (p.voucher_code ?? "").trim().toUpperCase(); const coupon = S.coupons[code];
  if (code && !coupon) throw new No(417, "That coupon code is not valid. Please check it and try again.");
  if (coupon?.no) throw new No(417, coupon.no);
  if (coupon?.plans && !coupon.plans.includes(p.plan)) throw new No(417, `That coupon does not work for this plan. It works for: ${coupon.plans.join(", ")}.`);
  const row = { id: `S${++S.n}`, email, first: p.first_name, pw: p.password, site: slug(p.company_name), state: "Awaiting Payment", days: coupon?.days ?? pl.trial_period_days };
  if (coupon && !coupon.card) return make(row), { status: "success", site_name: `${row.site}.usesticks.com`, onboarding_token: row.token };
  row.claim = `claim-${row.id}`; S.signups.set(row.id, row);
  return { status: "payment_required", payment_claim: row.claim, message: "Please pay for your plan to continue.",
    payment: checkout({ return_url: `${process.env.SITE}/register/paid`, cancel_url: `${process.env.SITE}/register`, name_first: p.first_name, name_last: p.last_name, email_address: email,
      m_payment_id: row.id, amount: row.days ? "0.00" : rand(pl), item_name: `${p.company_name} - ${p.plan}`, billing_date: day(row.days), recurring_amount: rand(pl), frequency: pl.billing_cycle === "Yearly" ? "6" : "3" }) };
}
function make(row) {
  S.people.set(row.email, { email: row.email, first: row.first, pw: row.pw, site: row.site });
  Object.assign(row, { state: "Provisioning", token: `token-${++S.n}` });
  S.codes.set(row.token, { email: row.email, code: String(100000 + ((S.n * 7919) % 899999)), tries: 3, sent: Date.now() });
}
const tokens = (who) => ({ access_token: `K${who.first}:S${who.first}`, refresh_token: "R", user: { id: who.email, email: who.email, firstname: who.first, lastname: "Made", role: who.site ? "user" : "System Manager", home_page: null, ...(who.site ? {} : { platform_admin: true }) } });
const session = (t) => { const c = S.codes.get(t); if (!c) throw new No(403, "Onboarding session not found."); return c; };

const answers = {
  "control:get_subscription_plans": (p) => S.plans.filter((x) => !p?.category || x.category === p.category),
  "control:get_pricing_metadata": (p) => { const za = /^(ZA|South Africa)$/.test(p?.country_code ?? p?.country ?? ""); const gb = p?.country_code === "GB";
    return za ? { currency: "ZAR", currency_symbol: "R", base_currency: "ZAR", exchange_rate: 1, country_name: "South Africa", country_code: "ZA" }
      : gb ? { currency: "GBP", currency_symbol: "£", base_currency: "ZAR", exchange_rate: 0.8 / RATE, country_name: "United Kingdom", country_code: "GB" }
        : { currency: "USD", currency_symbol: "$", base_currency: "ZAR", exchange_rate: 1 / RATE, country_name: "United States", country_code: "US" }; },
  "control:provision_new_tenant": (p, h) => { if (h.authorization !== "token k:s") throw new No(403, "not permitted"); return signUp(p); },
  "control:payfast_signup_status": (p) => { const r = [...S.signups.values()].find((x) => x.claim === p.claim); if (!r) return { state: "unknown" };
    const out = { state: r.state, site_name: r.token ? `${r.site}.usesticks.com` : null, email: r.email, nothing_today: r.days > 0, ...(r.message ? { message: r.message } : {}) };
    if (r.token && !r.handed) { r.handed = true; out.onboarding_token = r.token; } return out; },
  "control:onboarding_state": (p) => ({ email_verified: !!session(p.session_token).done }),
  "control:onboarding_verify_pin": (p) => { const c = session(p.session_token); if (c.done) return { verified: true }; if (c.old) throw new No(417, "That code has expired. Send a new one."); if (c.tries <= 0) throw new No(417, "Too many wrong codes. Send a new one.");
    if (p.pin !== c.code) { c.tries--; throw new No(417, c.tries ? `That code isn't right. ${c.tries} ${c.tries === 1 ? "try" : "tries"} left.` : "Too many wrong codes. Send a new one."); } c.done = true; return { verified: true }; },
  "control:onboarding_resend_pin": (p) => { const c = session(p.session_token); if (c.sent && Date.now() - c.sent < 6e4) throw new No(417, "Please wait 60 seconds before asking for a new code."); Object.assign(c, { code: String(100000 + ((++S.n * 7919) % 899999)), tries: 3, sent: Date.now(), old: false }); return { sent: true, resend_after: 60 }; },
  "control:coupon_card_page": (p) => { const c = S.cards.get(p.t); if (!c) return { ok: false, reason: "unknown" }; if (c.state !== "open") return { ok: false, reason: c.state };
    return { ok: true, business: "Sunny", plan: "Pro", price: rand(S.plans[2]), currency: "ZAR", cycle: "Monthly", free_until: c.ended ? day(-2) : day(3), first_charge_on: c.ended ? day(1) : day(4), ended: !!c.ended }; },
  "control:coupon_card_checkout": (p) => { const info = answers["control:coupon_card_page"](p); return info.ok ? { ok: true, payment: checkout({ return_url: `${process.env.SITE}/card/done`, cancel_url: `${process.env.SITE}/card?t=${p.t}`, m_payment_id: `card-${p.t}`, amount: "0.00", item_name: "Sunny - Pro (Monthly)", billing_date: info.first_charge_on, recurring_amount: info.price }) } : info; },
  "api.platform.sign_in_at": (p) => { const usr = String(p.usr).trim().toLowerCase(), who = S.people.get(usr); if ((S.fails.get(usr) ?? 0) >= 5) throw new No(429, "too many failed logins, try again later");
    if (!who || who.pw !== p.pwd) { S.fails.set(usr, (S.fails.get(usr) ?? 0) + 1); throw new No(401, "invalid login"); } return { site: `https://${who.site ?? "platform"}.usesticks.com` }; },
  "api.user.login": (p, h) => { const who = S.people.get(String(p.usr).trim().toLowerCase()); if (!who || who.pw !== p.pwd || h["x-test-host"] !== `${who.site ?? "platform"}.usesticks.com`) return say("Invalid credentials", 401);
    return who.code ? say("Two-factor code required", 200, { two_factor_required: true, tmp_id: "made-up-challenge" }) : say("Logged In", 200, tokens(who)); },
  "api.user.verify_login_otp": (p) => p.otp === "123456" ? say("Logged In", 200, tokens(S.people.get("boss@made.example"))) : say("Incorrect verification code", 401),
  "api.user.logout": () => say("Logged Out"),
  // The same answer for everybody, with an account or not; the code works once, and only the newest one.
  "api.user.forgot_password": (p) => { const usr = String(p.user).trim().toLowerCase(), r = S.resets.get(usr) ?? { asked: 0, tries: 0 }; if (++r.asked > 5) return say("Too many requests, try again later", 429);
    S.resets.set(usr, { ...r, code: String(100000 + ((++S.n * 7919) % 899999)) }); return say("If a user with this email/phone exists, a password reset code has been sent."); },
  "api.user.forgot_password_confirm": (p) => { const usr = String(p.email).trim().toLowerCase(), r = S.resets.get(usr), who = S.people.get(usr); if (r && ++r.tries > 10) return say("Too many requests, try again later", 429);
    if (!r?.code || r.code !== p.verify_code || !who) return say("Invalid or expired verification code", 400); r.code = null; who.pw = p.password; return say("Password updated successfully"); },
  // The people of a business (core pulsar/business_people.py): its owner adds them and takes them off, and a link works once.
  "api.sticks.business_people": (p, h) => ({ business: "Sunny", can_add: owner(h).can_add !== false, people: S.team, invited: [...S.invites.values()].map((i) => ({ email: i.email, until: day(6) })) }),
  "api.sticks.invite_person": (p, h) => { owner(h); const email = String(p.email).toLowerCase(); if (!/^\S+@\S+\.\S+$/.test(email)) throw new No(400, "That doesn't look like an email address."); if (S.people.has(email)) throw new No(409, "taken"); S.invites.set(`sunny.${++S.n}`, { business: "Sunny", email }); return { email, until: day(7) }; },
  "api.sticks.take_back_invite": (p, h) => { owner(h); const key = [...S.invites].find(([, i]) => i.email === p.email)?.[0]; if (!key) throw new No(404, "gone"); S.invites.delete(key); return { email: p.email }; },
  "api.sticks.take_off_person": (p, h) => { owner(h); if (!S.team.some((x) => x.user === p.user && x.can_take_off)) throw new No(404, "gone"); S.team = S.team.filter((x) => x.user !== p.user); return { user: p.user }; },
  "api.user.invite": (p) => { const i = S.invites.get(p.key); if (!i) throw new No(410, "This link no longer works."); return i; },
  "api.user.accept_invite": (p) => { const i = S.invites.get(p.key); if (!i) throw new No(410, "This link no longer works."); if (!String(p.name).trim()) throw new No(400, "Type your name."); if (p.password.length < 8) throw new No(422, "Your password needs at least 8 characters.");
    S.invites.delete(p.key); S.people.set(i.email, { email: i.email, first: p.name.trim().split(" ")[0], pw: p.password, site: "sunny", member: true }); return i; },
  "tenant.api.get_subscription_details": () => ({ plan: "Pro (Monthly)", status: "Active", is_free_plan: 0, is_ai: 1, modules: ["rokct"] }),
  // The signed-in home: figures, and the way to the Sticks server.
  "api.platform.spaces": (p, h) => { const { site } = whose(h); return { spaces: [site ? { space: site, name: "Sunny Shop", current: true } : { space: "sticks-platforms", name: "Sticks Platforms", current: false }] }; },
  "api.sticks.engine_token": (p, h) => { const who = whose(h); if (!who.site && p.space !== "sticks-platforms") throw new No(417, "name the business"); return { token: `T${who.first}` }; },
  "api.erp.home_sales": (p, h) => { whose(h); return { currency: "ZAR", month: 54400, days: [{ date: `${day(0).slice(0, 7)}-01`, total: 54400 }], owed: 12650, late: 3 }; },
  "control:platform_home": (p, h) => { staff(h); return { businesses: { total: 14, joined: 3, months: [{ month: day(-31).slice(0, 7), total: 11 }, { month: day(0).slice(0, 7), total: 14 }] }, anthropic: S.balance, credits_left_usd: null,
    plans: { this_month: [{ currency: "ZAR", total: 5400, payments: 9 }], months: [900, 2250, 2700, 4050, 5400].map((total, i) => ({ month: day(-31 * (4 - i)).slice(0, 7), total })) } }; },
  "control:phone_stock": (p, h) => { staff(h); return { free: 15, waiting: 5, waiting_anywhere: 0, short: true, codes: [{ code: "010", place: "Johannesburg", free: 1, waiting: 3 }] }; },
  "control:supplier_balance_set": (p, h) => { staff(h); return (S.balance = { usd: Number(p.usd), typed_at: new Date().toISOString() }); },
  "control:error_board": (p, h) => { staff(h); return { errors_24h: 6, bugs: 2, tenants_affected: 2, tenants_total: 14, tenants_down: 0, rows: ERRORS.map((e) => ({ ...e, seen: e.seen || S.seen.includes(e.fingerprint) })) }; },
  "control:error_mark_seen": (p, h) => { staff(h); S.seen.push(p.fingerprint); return { seen: true }; },
  "control:get_feature_switches": (p, h) => { staff(h); const keys = ["plugin_building", "unsupported_service_plugins", "voice_calls", "hands_on", "operator"], on = { Basic: 1, Pro: 3, Team: 4, Ultra: 5 };
    return { features: keys, plans: Object.entries(on).map(([name, n]) => ({ name, plan_name: name, features: Object.fromEntries(keys.map((k, i) => [k, i < n])) })), tenants: [{ name: "sub-1", site_name: "sunny.usesticks.com", plan: "Pro" }],
      overrides: [{ name: "sub-1", site_name: "sunny.usesticks.com", customer: "Sunny Shop", plan: "Pro", overrides: { hands_on: "On" } }] }; },
  "control:fleet_board": (p, h) => { staff(h); return { servers: [{ name: "server-1", dockers_count: 1, sites_count: 14, red: 0 }], dockers: [{ name: "d1", docker_type: "tenant", server: "server-1", state: "running", health: "green", settings_revision_desired: 3, settings_revision_applied: 3 }] }; },
  "api.system.my_sdks": () => ({ sdks: ["agent", "crm", "wallet"] }),
};
const whose = (h) => { const who = [...S.people.values()].find((x) => h.authorization === `token K${x.first}:S${x.first}`); if (!who) throw new No(401, "login required"); return who; };
const owner = (h) => { const who = whose(h); if (who.site !== "sunny" || who.member) throw new No(403, "Only the owner manages the people of a business."); return who; };
const staff = (h) => { if (whose(h).site) throw new No(403, "not permitted"); };
// The Sticks server (/sticks-engine at each address): trades that token for a session, then shows what waits and takes the answer.
function sticks(path, auth, b) {
  if (S.engineDown) throw new No(503, "away");
  if (path === "/internal/pulsar/sign-in") { if (!/^Bearer T/.test(auth)) throw new No(401, "unauthorized"); return { token: `E${auth.slice(8)}`, expiresAt: new Date(Date.now() + 432e5).toISOString() }; }
  const open = S.asks[/^Bearer E(\w+)$/.exec(auth)?.[1]]; if (!open) throw new No(401, "unauthorized");
  const credits = { total: 1268, days: [{ date: day(-1), credits: 600 }, { date: day(0), credits: 668 }] };
  if (path === "/internal/home") return { waiting: { count: open.length, first: open[0] ?? null }, credits, tasks: { open: 5, doing: 2 }, ...(auth === "Bearer EBoss" ? { platform: { credits, claude_spent_usd: 80 } } : {}) };
  if (path === "/internal/assignments/mine") return { allowed: true, assignments: [{ botId: "s-2", botName: "Naledi", spaceId: "sunny", person: "sipho@made.example", personName: "Sipho Dube", kind: "pa", creditCap: null }] };
  if (path === "/internal/waiting") return { items: open };
  if (path === "/internal/waiting/answer") { const i = open.findIndex((x) => x.message === b.message); if (i < 0) throw new No(409, "not_waiting"); open.splice(i, 1); return { answered: true }; }
  throw new No(404, "not found");
}
const steer = {
  "/__reset": () => { S = fresh(); return "ok"; }, "/__calls": () => S.calls, "/__set": (b) => Object.assign(S, b) && "ok",
  "/__price": (b) => { S.plans.find((x) => x.plan_name === b.plan).cost = b.cost; return "ok"; },
  "/__code": (b) => [...S.codes.values()].filter((c) => c.email === b.email).at(-1)?.code ?? null,
  "/__reset_code": (b) => S.resets.get(b.email)?.code ?? null,
  "/__later": (b) => { [...S.codes.values()].filter((c) => c.email === b.email).at(-1).sent = 0; return "ok"; }, // a minute after the code was sent
  "/__expire": (b) => { [...S.codes.values()].filter((c) => c.email === b.email).at(-1).old = true; return "ok"; },
  // What PayFast tells the server: paid, cancelled, or that the account could not be made yet.
  "/__payfast": (b) => { if (b.id.startsWith("card-")) { S.cards.delete(b.id.slice(5)); return "ok"; } const r = S.signups.get(b.id); if (b.what === "paid") make(r); else if (b.what === "cancelled") r.state = "Cancelled"; else if (b.what === "late") r.state = "Paid"; else if (b.what === "failed") Object.assign(r, { state: "Setup Failed", message: "made up" }); return "ok"; },
};
http.createServer((req, res) => {
  let raw = ""; req.on("data", (c) => (raw += c)); req.on("end", async () => {
    const send = (status, body) => { res.writeHead(status, { "Content-Type": "application/json" }); res.end(JSON.stringify(body)); };
    let b = {}; try { b = JSON.parse(raw || "{}"); } catch { /* not ours */ }
    if (steer[req.url]) return send(200, steer[req.url](b));
    if (S.down) return send(502, "away");
    if (S.slow) await new Promise((r) => setTimeout(r, S.slow));
    const engine = /^\/sticks-engine(\/[^?]*)/.exec(req.url)?.[1];
    if (engine) { S.calls.push({ cmd: engine, payload: b }); try { return send(200, sticks(engine, req.headers.authorization ?? "", b)); } catch (e) { return send(e.status ?? 500, { error: e.message }); } }
    const call = { cmd: b.cmd ?? null, host: req.headers["x-test-host"] ?? null, payload: b.payload ?? null }; S.calls.push(call);
    try { if (!answers[b.cmd]) throw new No(404, "not found"); const message = answers[b.cmd](b.payload ?? {}, req.headers); call.status = 200; send(200, { message }); }
    catch (e) { call.status = e.status ?? 500; send(call.status, { error: e.message }); }
  });
}).listen(Number(process.env.HUB_PORT ?? 8899), "127.0.0.1");
