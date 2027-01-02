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
import { existsSync, readFileSync } from "node:fs";
import http from "node:http";

const RATE = 18; // rand for a dollar
const day = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
const plan = (name, cost, more = {}) => ({ name, plan_name: name, item: name, cost, currency: "USD", billing_cycle: /Yearly/.test(name) ? "Yearly" : "Monthly",
  billing_interval: "Monthly", trial_period_days: 7, is_free_plan: 0, is_ai: 1, plan_type: "Tenant", plan_category: "rokct", category: "rokct",
  allow_self_subscription: 1, storage_quota_gb: 10, features: ["Unlimited Sticks"], ...more });
// Each plan's credits a month, paid by the month and by the year, as the live hub tells them since 2026-12-23.
const CREDITS = { Basic: [300, 250], Pro: [750, 560], Team: [1200, 900], Ultra: [3000, 2000] };
const sold = (name, month, year, more) => [plan(`${name} (Monthly)`, month, { credits_a_month: CREDITS[name][0], trial_credits: 100, ...more }), plan(`${name} (Yearly)`, year, { credits_a_month: CREDITS[name][1], trial_credits: 100, ...more })];
// Sunny's own plan as tenant.api.my_plan tells it (agent queue items 349, 706, 835), with made-up amounts: a bigger plan
// starts today and gets the paid days, a smaller one starts when they end.
const offer = (name, cycle, price, starts, days_added = 0) => ({ plan: `${name} (${cycle})`, name, cycle, price, credits: 40, storage_gb: 10, tenders: true, delivery: name === "Team", starts, starts_on: starts === "later" ? day(18) : day(0), today: starts === "now" ? price : 0, days_left: 18, days_added, next_payment_on: day(starts === "now" ? 31 + days_added : 18) });
const MY_PLAN = { plan: "Pro (Monthly)", name: "Pro", cycle: "Monthly", state: "paid", price: 450, currency: "ZAR", next_payment_on: day(18), next_price: null, stops_on: null, can_keep: false, credits: 100, storage_gb: 10, pays_with: "payfast", manage_url: null, next_plan: null, can_change: true,
  payments: [-13, -44].map((n) => ({ paid_on: day(n), amount: 450, currency: "ZAR", plan: "Pro", cycle: "Monthly" })),
  offers: [offer("Basic", "Monthly", 180, "later"), offer("Pro", "Monthly", 450, "current"), offer("Team", "Monthly", 720, "now", 12), offer("Pro", "Yearly", 4050, "now", 24)] };
const STICK = { id: "s-1", name: "Sipho", role: "Sales", color: "#D9714E", pronouns: "he" };
const ask = (message, full, options) => ({ message, stick: STICK, asked_at: new Date(Date.now() - 36e5).toISOString(), question: full, site: null, answer_by: null, full, said: "", detail: "", draft: null,
  options: options.map(([id, label]) => ({ id, label })), typed: true, in_app: false });
// The Sticks of a business as the server's team list gives them to the app (bots/list, /internal/last-results,
// /internal/stick-looks), made up: one at work, one that waits, and how the others' last jobs ended.
const mate = (id, name, description, color, threadStatus = "idle", preview = "") => ({ id, name, description, color, threadStatus, preview, archivedAt: null, createdAt: "2026-12-01T08:00:00Z", updatedAt: new Date().toISOString(), parentBotId: null, unread: id === "s-5" });
const TEAM = { chief: (role) => mate("s-2", "Mandy", `${role}\nLeads the team. (She/her)`, "#3F5BD9", "running", "Reading this week's **sign-ups**"),
  rest: [mate("s-1", "Sipho", "Sales\nSells. (He/him)", "#D9714E", "waiting_input"), mate("s-3", "Kabelo", "Bookkeeper\nKeeps the books. (He/him)", "#3A8F5C"), mate("s-4", "Tumi", "Tenders Officer\n(She/her)", "#8A5CC0"), mate("s-5", "Thandi", "Support\n(She/her)", "#D9A62B")] };
const ENDED = [{ id: "s-3", kind: "job", text: "Invoices of the week", at: new Date(Date.now() - 72e5).toISOString(), failed: false }, { id: "s-4", kind: "timed", text: "Papers for the Musina tender", at: new Date(Date.now() - 2 * 864e5).toISOString(), failed: true }];
const ERRORS = ["billing/pay.py:take:88", "crm/lead.py:save:41", "wallet/book.py:close:203", "tenders/feed.py:read:67", "telephony/line.py:ring:19", "erp/quote.py:send:132", "erp/stock.py:count:75", "mail/box.py:open:28", "tasks/board.py:move:54", "agent/plan.py:start:97"]
  .map((where, i) => ({ fingerprint: `f${i}`, where, error: `${["TimeoutError", "KeyError", "ValueError"][i % 3]}: made up`, tenants: 1 + (i % 2), times: 12 - i, last_seen: new Date(Date.now() - (i + 1) * 9e5).toISOString(), seen: i > 1, version: "1.25.0", commit: "abcdef012345",
    request_id: `req-${100 + i}`, path: "/api/v1/method/made.up", frames: [{ file: "api.py", function: "call", line: 12 }, { file: where.split(":")[0], function: where.split(":")[1], line: Number(where.split(":")[2]) }], reference: null }));
// The questions of Ann's plan as agent api.sticks.ready_plan_answers gives them: three ready answers, one of them old, one that the business's record answers.
const asksOf = (key, name, question, section, more = {}) => ({ key, name, question, section, required: false, example: "", answer: null, ready: null, ...more });
const waitsReady = (answer, look_again = null) => ({ ready: { answer, look_again, confirmed: false } });
const PLAN_ASKS = () => ({ done: false, questions: [
  asksOf("trading_name", "Trading name", "What is the business called?", "The business", { required: true, suggestion: { answer: "Sunny Shop", from: "record" } }),
  asksOf("industry", "Industry", "What does the business do?", "The business", { required: true, may_suggest: "idea", example: "A bakery that delivers to shops." }),
  asksOf("vision_statement", "Vision", "Where should the business be in five years?", "The business", { required: true, may_suggest: "idea" }),
  asksOf("headcount", "Headcount", "How many people work there?", "People", { required: true, ...waitsReady("4 bakers and a driver", "You wrote this in 2024, so count again.") }),
  asksOf("owners", "Owners", "Who owns what part of it?", "People", waitsReady("Ann Botha, all of it")),
  asksOf("working_hours", "Working hours", "When are you open?", "People", waitsReady("Monday to Friday, 07:00 to 16:00")),
  asksOf("key_competitors", "Competitors", "Who else sells this near you?", "The market", { may_suggest: "said" }),
  asksOf("growth_strategy", "Growth", "How will you sell more?", "The market", { may_suggest: "idea" }),
] });
const PLAN_IDEAS = { industry: { answer: "A bakery that sells bread and rolls to shops and schools.", from: "chat" }, growth_strategy: { answer: "Sell to two more schools each term.", from: "idea" } };
const fresh = () => ({
  plans: [...sold("Basic", 10, 100, { storage_quota_gb: 1 }), ...sold("Pro", 25, 225, { enable_tenders: 1 }), ...sold("Team", 40, 360, { storage_quota_gb: 20, enable_tenders: 1, delivery: true }),
    ...sold("Ultra", 100, 800, { storage_quota_gb: 50, enable_tenders: 1, delivery: true }),
    plan("Lending (Monthly)", 20, { plan_category: "lending", category: "lending" })],
  people: new Map([
    ["ann@made.example", { email: "ann@made.example", first: "Ann", pw: "right-password", site: "sunny" }],
    ["corner@made.example", { email: "corner@made.example", first: "Corner", pw: "right-password", site: "sunny", outside: true }],
    ["boss@made.example", { email: "boss@made.example", first: "Boss", pw: "right-password", site: null, code: "123456" }],
  ]),
  coupons: { FREE30: { days: 30 }, CARD60: { days: 60, card: true }, PROONLY: { days: 14, plans: ["Pro (Monthly)"] }, OLD: { no: "That coupon has expired." }, USED: { no: "That coupon has been used up." } },
  names: new Set(["sunny bakery"]), left: new Set(["thandi@old-sunny.example"]),
  signups: new Map(), codes: new Map(), cards: new Map([["good-card", { state: "open" }], ["ended-card", { state: "open", ended: true }], ["saved-card", { state: "saved" }], ["closed-card", { state: "ended" }], ["again-card", { state: "open", again: { cycle: "Monthly", credits: 100, credits_today: 80 } }], ["again-year", { state: "open", again: { cycle: "Yearly", credits: 100, credits_today: 100 } }], ["again-uncounted", { state: "open", again: { cycle: "Monthly" } }], ...(process.env.SHOW && existsSync(`${process.env.SHOW}/card.json`) ? [["shown", { state: "open", again: JSON.parse(readFileSync(`${process.env.SHOW}/card.json`, "utf8")) }]] : [])]),
  asks: { Boss: [ask("m-1", "Should I restart the server tonight?", [["a", "Restart at 22:00"], ["deny", "Not tonight"]])],
    Ann: [ask("m-2", "Should I send the quote for 120 rolls?", [["yes", "Send the email"], ["deny", "Don't send"]]), ask("m-3", "Which photo goes on Saturday's post?", [])] },
  balance: null, spentSince: {}, engineDown: false, seen: [],
  // The business's credits as the Sticks server tells them (null: nothing counts them, as today), and the packs on sale.
  credits: null, packs: [], packOwner: true, orders: new Map(),
  myPlan: MY_PLAN, delivery: { allowed: false, on: false, may_switch: false }, look: null,
  // setup: null is a server that doesn't know the questions yet. ideas: what the Sticks server suggests; null when it has no model to ask.
  setup: null, ideas: PLAN_IDEAS, ideasLeft: 12, ideasTake: 0,
  invites: new Map([["sunny.made-up-secret", { business: "Sunny", email: "lerato@made.example" }]]),
  team: [{ user: "ann@made.example", full_name: "Ann Botha", owner: true, you: true, platform: false, can_take_off: false }, { user: "sipho@made.example", full_name: "Sipho Dube", owner: false, you: false, platform: false, can_take_off: true }],
  resets: new Map(), fails: new Map(), calls: [], down: false, slow: 0, n: 0, ahead: 0,
});
let S = fresh();

class No extends Error { constructor(status, said) { super(said); this.status = status; } }
const rand = (p) => (p.cost * RATE).toFixed(2);
const say = (message, status_code = 200, data) => ({ message, status_code, ...(data ? { data } : {}) });
const checkout = (o) => ({ url: "https://sandbox.payfast.co.za/eng/process", fields: { merchant_id: "10000100", merchant_key: "made-up", frequency: "3", ...o, subscription_type: "1", cycles: "0", signature: "made-up" } });
const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "").slice(0, 40);

const asksFirst = (title, message) => ({ status: "failed", alert: { title, message } }); // a question: nothing is made yet
function signUp(p) {
  const email = String(p.email).trim().toLowerCase();
  if (p.password.length < 8) throw new No(417, "Password must be at least 8 characters long.");
  if (!/^\S+@\S+\.\S+$/.test(email)) throw new No(417, "You must provide a valid email address.");
  if (S.people.has(email)) throw new No(417, "A user with this email address already exists.");
  const pl = S.plans.find((x) => x.plan_name === p.plan);
  if (!pl) throw new No(417, `Subscription Plan '${p.plan}' not found.`);
  const yes = String(p.agreed ?? "").split(",");
  if (p.profile_type !== "life" && S.names.has(p.company_name.trim().toLowerCase()) && !yes.includes("same_name")) return asksFirst("Name In Use", `A business called '${p.company_name}' is already here.`);
  const back = S.left.has(email), per = pl.billing_cycle === "Yearly" ? "year" : "month";
  if (back && !yes.includes("pay_today")) return asksFirst("Welcome Back", `You have had your free days. You pay R${Math.round(rand(pl))} today, then R${Math.round(rand(pl))} a ${per}.`);
  const code = (p.voucher_code ?? "").trim().toUpperCase(); const coupon = S.coupons[code];
  if (code && !coupon) throw new No(417, "That coupon code is not valid. Please check it and try again.");
  if (coupon?.no) throw new No(417, coupon.no);
  if (coupon?.plans && !coupon.plans.includes(p.plan)) throw new No(417, `That coupon does not work for this plan. It works for: ${coupon.plans.join(", ")}.`);
  const row = { id: `S${++S.n}`, email, first: p.first_name, pw: p.password, site: slug(p.company_name), state: "Awaiting Payment", days: coupon?.days ?? (back ? 0 : pl.trial_period_days) };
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
// Somebody's keys: they stop after a day (/__tomorrow), and the refresh token that came with them, good once, gets new ones.
const secret = (who) => `S${who.first}${who.turn ? `-${who.turn}` : ""}`;
const keys = (who) => ({ access_token: `K${who.first}:${secret(who)}`, refresh_token: `R${who.first}-${who.turn ?? 0}`, expires_at: (Date.now() + S.ahead) / 1000 + 86400 });
const tokens = (who) => ({ ...keys(who), user: { id: who.email, email: who.email, firstname: who.first, lastname: "Made", role: who.site ? "user" : "System Manager", home_page: null, ...(who.site ? {} : { platform_admin: true }) } });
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
  "control:onboarding_state": (p) => { const c = session(p.session_token); return { email_verified: !!c.done, can_change_email: !c.done && !c.email.endsWith("@older.example") }; },
  "control:onboarding_verify_pin": (p) => { const c = session(p.session_token); if (c.done) return { verified: true }; if (c.old) throw new No(417, "That code has expired. Send a new one."); if (c.tries <= 0) throw new No(417, "Too many wrong codes. Send a new one.");
    if (p.pin !== c.code) { c.tries--; throw new No(417, c.tries ? `That code isn't right. ${c.tries} ${c.tries === 1 ? "try" : "tries"} left.` : "Too many wrong codes. Send a new one."); } c.done = true; return { verified: true }; },
  "control:onboarding_resend_pin": (p) => { const c = session(p.session_token); if (c.sent && Date.now() - c.sent < 6e4) throw new No(417, "Please wait 60 seconds before asking for a new code."); const both = !c.old && c.tries > 0; Object.assign(c, { before: both ? c.code : null, code: String(100000 + ((++S.n * 7919) % 899999)), tries: 3, sent: Date.now(), old: false }); return { sent: true, resend_after: 60, both_work: both }; },
  "control:onboarding_change_email": (p) => { const c = session(p.session_token), email = String(p.email).trim().toLowerCase(); if (c.done) return { verified: true };
    if (S.people.has(email) && email !== c.email) throw new No(417, "A user with this email address already exists.");
    const who = S.people.get(c.email); S.people.delete(c.email); S.people.set(email, { ...who, email });
    Object.assign(c, { email, before: null, code: String(100000 + ((++S.n * 7919) % 899999)), tries: 3, sent: Date.now(), old: false }); return { sent: true, resend_after: 60, both_work: false }; },
  "control:coupon_card_page": (p) => { const c = S.cards.get(p.t); if (!c) return { ok: false, reason: "unknown" }; if (c.state !== "open") return { ok: false, reason: c.state };
    if (c.again) return { ok: true, pay_again: true, business: "Sunny", plan: "Pro", price: rand(S.plans[2]), currency: "ZAR", closed: true, ...c.again };
    return { ok: true, business: "Sunny", plan: "Pro", price: rand(S.plans[2]), currency: "ZAR", cycle: "Monthly", free_until: c.ended ? day(-2) : day(3), first_charge_on: c.ended ? day(1) : day(4), ended: !!c.ended }; },
  "control:coupon_card_checkout": (p) => { const info = answers["control:coupon_card_page"](p); return info.ok ? { ok: true, payment: checkout({ return_url: `${process.env.SITE}/card/done`, cancel_url: `${process.env.SITE}/card?t=${p.t}`, m_payment_id: `card-${p.t}`, amount: info.pay_again ? info.price : "0.00", item_name: "Sunny - Pro (Monthly)", billing_date: info.first_charge_on ?? day(0), recurring_amount: info.price }) } : info; },
  "api.platform.sign_in_at": (p) => { const usr = String(p.usr).trim().toLowerCase(), who = S.people.get(usr); if ((S.fails.get(usr) ?? 0) >= 5) throw new No(429, "too many failed logins, try again later");
    if (!who || who.pw !== p.pwd) { S.fails.set(usr, (S.fails.get(usr) ?? 0) + 1); throw new No(401, "invalid login"); } return { site: `https://${who.site ?? "platform"}.usesticks.com` }; },
  "api.user.login": (p, h) => { const who = S.people.get(String(p.usr).trim().toLowerCase()); if (!who || who.pw !== p.pwd || h["x-test-host"] !== `${who.site ?? "platform"}.usesticks.com`) return say("Invalid credentials", 401);
    return who.code ? say("Two-factor code required", 200, { two_factor_required: true, tmp_id: "made-up-challenge" }) : say("Logged In", 200, tokens(who)); },
  "api.user.verify_login_otp": (p) => p.otp === "123456" ? say("Logged In", 200, tokens(S.people.get("boss@made.example"))) : say("Incorrect verification code", 401),
  "api.auth.refresh": (p) => { const who = [...S.people.values()].find((x) => !x.ended && p.refresh_token === `R${x.first}-${x.turn ?? 0}`); if (!who) return { status: false, message: "Invalid refresh token" };
    Object.assign(who, { turn: (who.turn ?? 0) + 1, stopped: false }); return { status: true, message: "Token rotated successfully", data: keys(who) }; },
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
  // Set up this business (agent pulsar/cmds_ported.py), for its owner alone.
  "api.sticks.ready_plan_answers": (p, h) => { const s = planOf(h); return Number(p.brief) ? { ...s, questions: undefined } : s; },
  "api.sticks.confirm_plan_answers": (p, h) => { const s = planOf(h);
    if (Object.values(p.answers).some((v) => String(v).length > 8000)) return { status: "refused", message: "That answer is too long, please shorten it. Nothing was saved." };
    for (const [key, said] of Object.entries(p.answers)) { const q = S.setup.questions.find((x) => x.key === key), v = String(said).trim(); Object.assign(q, { suggestion: undefined, may_suggest: undefined, ready: null }); if (v && s.done) q.answer = v; else if (v) q.ready = { answer: v, look_again: null, confirmed: true }; }
    return { ...planOf(h), status: "success" }; },
  "api.sticks.keep_suggested_answers": (p, h) => { planOf(h); for (const [key, one] of Object.entries(p.answers)) { const q = S.setup.questions.find((x) => x.key === key); if (q.may_suggest && !q.answer && !q.ready) q.suggestion = one; } return planOf(h); },
  "api.sticks.finish_plan_answers": (p, h) => { if (planOf(h).still_needed.length) return { status: "refused", message: "made up: something is still needed" }; S.setup.done = true; for (const q of S.setup.questions) if (q.ready?.confirmed) Object.assign(q, { answer: q.ready.answer, ready: null }); return { ...planOf(h), status: "success" }; },
  "tenant.api.my_plan": (p, h) => { whose(h); return S.myPlan; },
  "tenant.api.change_my_plan": (p, h) => { whose(h); const o = S.myPlan.offers.find((x) => x.plan === p.plan); if (!o) throw new No(404, "not found"); if (Number(p.today) !== o.today) return { problem: "The price changed since you opened this page. Open it again to see today's." };
    return { payment: checkout({ return_url: `${process.env.SITE}/handson/plan?done=${o.starts === "now" ? "changed" : "planned"}`, cancel_url: `${process.env.SITE}/handson/plan?done=left`, m_payment_id: `plan-${++S.n}`, amount: o.today.toFixed(2), item_name: `Sunny - ${o.plan}`, billing_date: o.next_payment_on, recurring_amount: o.price.toFixed(2) }) }; },
  "tenant.api.stop_my_plan": (p, h) => { whose(h); S.myPlan = { ...S.myPlan, stops_on: S.myPlan.next_payment_on, next_payment_on: null, can_keep: true }; return { ok: true }; },
  "tenant.api.keep_my_plan": (p, h) => { whose(h); S.myPlan = MY_PLAN; return { ok: true }; },
  // Its own delivery platform (agent subscriptions/pulsar), how its apps look (corporate builder/pulsar) and its logo's name (pay erp/pulsar).
  "tenant.api.my_delivery_platform": (p, h) => { whose(h); return S.delivery; },
  "tenant.api.switch_my_delivery_platform": (p, h) => { owner(h); return (S.delivery = { shops: 0, drivers: 0, open_orders: 0, ...S.delivery, on: Number(p.on) === 1 }); },
  "api.builder.app_look.get": (p, h) => { whose(h); return S.delivery.on ? { on: true, saved: !!S.look, name: "Sunny Shop", line: "", colour: "#1565C0", text: "#FFFFFF", icon: "logo", letter: "S", longest_name: 22, longest_line: 40,
    apps: [["customer", ""], ["manager", " Manager"], ["driver", " Driver"]].map(([app, more]) => ({ app, more })), colours: ["#1565C0", "#007C89", "#2E7D32", "#5B7F2B", "#C62828", "#AD1457", "#7B3FA0", "#546E7A"].map((colour) => ({ colour, text: "#FFFFFF" })), ...S.look } : { on: false }; },
  "api.builder.app_look.save": (p, h) => { whose(h); if (/uber/i.test(p.name)) return { problem: `“${p.name}” is somebody else's name. Choose one that is yours.` }; S.look = { name: p.name, line: p.line, colour: p.colour, icon: p.icon }; return answers["api.builder.app_look.get"](p, h); },
  "api.erp.own_address.get": (p, h) => { whose(h); return { address: "12 Made Up Street\nMusina\n0900", can_change: true }; },
  "api.erp.own_logo.get": (p, h) => { whose(h); return { version: "", can_change: true }; },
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
  // works_here: false for a customer, a shop or a driver of the business (core pulsar/public_people.py stranger).
  "api.system.my_sdks": (p, h) => ({ sdks: ["agent", "crm", "wallet", "subscriptions"], personal: false, works_here: !whose(h).outside }),
};
const whose = (h) => { const who = [...S.people.values()].find((x) => !x.stopped && h.authorization === `token K${x.first}:${secret(x)}`); if (!who) throw new No(401, "login required"); return who; };
const owner = (h) => { const who = whose(h); if (who.site !== "sunny" || who.member) throw new No(403, "Only the owner manages the people of a business."); return who; };
const planOf = (h) => {
  if (!S.setup) throw new No(404, "not found"); owner(h); S.setup.questions ??= PLAN_ASKS().questions;
  const { done = false, questions } = S.setup, open = questions.filter((q) => !q.answer && !q.ready?.confirmed);
  return { done, to_confirm: open.filter((q) => q.ready).length, still_needed: open.filter((q) => q.required).map((q) => q.key), open: open.filter((q) => !q.ready).length, questions, known: { "Trading name": "Sunny Shop" } };
};
const staff = (h) => { if (whose(h).site) throw new No(403, "not permitted"); };
// The Sticks server (/sticks-engine at each address): trades that token for a session, then shows what waits and takes the answer.
function sticks(path, auth, b, since, { space, origin } = {}) {
  // The real one takes the app's lists only from a caller that names itself.
  if (path.startsWith("/rpc/") && !origin) throw new No(403, "origin");
  if (S.engineDown) throw new No(503, "away");
  if (path === "/internal/pulsar/sign-in") { if (!/^Bearer T/.test(auth)) throw new No(401, "unauthorized"); return { token: `E${auth.slice(8)}`, expiresAt: new Date(Date.now() + 432e5).toISOString() }; }
  const open = S.asks[/^Bearer E(\w+)$/.exec(auth)?.[1]]; if (!open) throw new No(401, "unauthorized");
  const credits = { total: 1268, days: [{ date: day(-1), credits: 600 }, { date: day(0), credits: 668 }] };
  if (path === "/internal/home") return { waiting: { count: open.length, first: open[0] ?? null }, credits, tasks: { open: 5, doing: 2 }, ...(auth === "Bearer EBoss" ? { platform: { credits, claude_spent_usd: S.spentSince[since] ?? 80 } } : {}) };
  const boss = auth === "Bearer EBoss";
  if (path === "/rpc/spaces/list") return { json: { current: { id: "own" }, spaces: [{ id: "own", name: boss ? "Sticks Platforms" : "Sunny Shop" }, ...(boss ? [{ id: "hub", name: "Sticks Hub" }] : [])] } };
  if (path === "/rpc/bots/list") return { json: boss && space === "hub" ? [TEAM.chief("Senior chief of staff"), TEAM.rest[1]] : boss ? [mate("s-9", "Naledi", "Chief of staff\n(She/her)", "#2F9C95", "idle"), ...TEAM.rest.filter((x) => x.id !== "s-3")] : [TEAM.chief("Chief of staff"), ...TEAM.rest] };
  if (path === "/internal/hub-space") return { space: boss ? "hub" : null };
  if (path === "/internal/last-results") return { results: ENDED };
  if (path === "/internal/stick-looks") return { needed: 20, sticks: [{ id: "s-2", v2: true, jobs: 20, ready: false, play: false }, { id: "s-3", v2: true, jobs: 31, ready: false, play: false }] };
  if (path === "/internal/assignments/mine") return { allowed: true, assignments: [{ botId: "s-2", botName: "Naledi", spaceId: "sunny", person: "sipho@made.example", personName: "Sipho Dube", kind: "pa", creditCap: null }] };
  if (path === "/internal/waiting") return { items: open };
  if (path === "/internal/waiting/answer") { const i = open.findIndex((x) => x.message === b.message); if (i < 0) throw new No(409, "not_waiting"); open.splice(i, 1); return { answered: true }; }
  // Suggested answers for Set up this business, for a question that is still open.
  if (path === "/internal/plan-suggestions") {
    if (!S.ideas) throw new No(404, "not set up"); if (S.ideasLeft-- <= 0) throw new No(429, "enough for now");
    const suggestions = Object.fromEntries(Object.entries(S.ideas).filter(([key]) => b.open.some((q) => q.key === key)));
    return new Promise((r) => setTimeout(() => r({ suggestions }), S.ideasTake));
  }
  // No credits counted: no balance in the answer and no pack on sale.
  if (path === "/internal/credits") return { state: "ok", ...S.credits };
  if (path === "/internal/credits/packs") return { packs: S.credits ? S.packs : [] };
  if (path === "/internal/credits/checkout") {
    if (!S.packOwner) throw new No(403, "owner_only");
    const pack = S.packs.find((x) => x.product_id === b.product_id && x.web_price_zar); if (!pack) throw new No(402, "unknown_pack");
    const order = `pf:order-${++S.n}`; S.orders.set(order, { ...pack, paid: false });
    return { ok: true, order, checkout: { url: "https://sandbox.payfast.co.za/eng/process", fields: { merchant_id: "10000100", m_payment_id: order.slice(3), amount: pack.web_price_zar, item_name: `Sticks credits: ${pack.credits}`, signature: "made-up" } } };
  }
  if (path === "/internal/credits/top_up") {
    const o = S.orders.get(b.purchase_token); if (!o?.paid || o.product_id !== b.product_id) throw new No(402, "purchase_not_valid");
    if (!o.added) { o.added = true; S.credits = { ...S.credits, state: "ok", balance: S.credits.balance + o.credits, percent: 10 }; }
    return { ok: true, added: o.credits, balance: S.credits.balance };
  }
  throw new No(404, "not found");
}
const steer = {
  "/__reset": () => { S = fresh(); return "ok"; }, "/__calls": () => S.calls, "/__set": (b) => Object.assign(S, b) && "ok", "/__state": (b) => S[b.key],
  "/__price": (b) => { S.plans.find((x) => x.plan_name === b.plan).cost = b.cost; return "ok"; },
  "/__code": (b) => [...S.codes.values()].filter((c) => c.email === b.email).at(-1)?.code ?? null,
  "/__reset_code": (b) => S.resets.get(b.email)?.code ?? null,
  "/__later": (b) => { [...S.codes.values()].filter((c) => c.email === b.email).at(-1).sent = 0; return "ok"; }, // a minute after the code was sent
  // So many milliseconds on: everybody's keys have stopped. ended: the sign-ins themselves too, as after a new password.
  "/__tomorrow": (b) => { S.ahead = b.ahead; for (const who of S.people.values()) Object.assign(who, { stopped: true, ended: !!b.ended }); return "ok"; },
  "/__expire": (b) => { [...S.codes.values()].filter((c) => c.email === b.email).at(-1).old = true; return "ok"; },
  // What PayFast tells the server: paid, cancelled, or that the account could not be made yet.
  "/__payfast": (b) => { if (S.orders.has(`pf:${b.id}`)) { S.orders.get(`pf:${b.id}`).paid = b.what === "paid"; return "ok"; } if (b.id.startsWith("card-")) { S.cards.delete(b.id.slice(5)); return "ok"; } const r = S.signups.get(b.id); if (b.what === "paid") make(r); else if (b.what === "cancelled") r.state = "Cancelled"; else if (b.what === "late") r.state = "Paid"; else if (b.what === "failed") Object.assign(r, { state: "Setup Failed", message: "made up" }); return "ok"; },
};
http.createServer((req, res) => {
  let raw = ""; req.on("data", (c) => (raw += c)); req.on("end", async () => {
    const send = (status, body) => { res.writeHead(status, { "Content-Type": "application/json" }); res.end(JSON.stringify(body)); };
    let b = {}; try { b = JSON.parse(raw || "{}"); } catch { /* not ours */ }
    if (steer[req.url]) return send(200, steer[req.url](b));
    if (S.down) return send(502, "away");
    if (S.slow) await new Promise((r) => setTimeout(r, S.slow));
    const engine = /^\/sticks-engine(\/[^?]*)/.exec(req.url)?.[1];
    if (engine) { S.calls.push({ cmd: engine, payload: b }); try { return send(200, await sticks(engine, req.headers.authorization ?? "", b, new URL(req.url, "http://hub").searchParams.get("since"), { space: req.headers["x-rakazo-space-id"], origin: req.headers.origin })); } catch (e) { return send(e.status ?? 500, { error: e.message }); } }
    const call = { cmd: b.cmd ?? null, host: req.headers["x-test-host"] ?? null, payload: b.payload ?? null }; S.calls.push(call);
    try { if (!answers[b.cmd]) throw new No(404, "not found"); const message = answers[b.cmd](b.payload ?? {}, req.headers); call.status = 200; send(200, { message }); }
    catch (e) { call.status = e.status ?? 500; send(call.status, { error: e.message }); }
  });
}).listen(Number(process.env.HUB_PORT ?? 8899), "127.0.0.1");
