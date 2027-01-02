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
// usesticks.com as a visitor uses it: signing up, paying, signing in and out, on a phone and on a computer, against the
// made-up platform of hub.mjs. PayFast is a page the test draws. Every check has a name; known.json holds the ones that
// fail today with the place where the fix waits. A known one that passes is a failure too: take it off the list.
import fs from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(process.env.TOOLS + "/package.json")("playwright");
const { SITE, HUB, SIZE, SHOW } = process.env, OUT = `${process.env.OUT}/build/render`;
const KNOWN = JSON.parse(fs.readFileSync(new URL("./known.json", import.meta.url), "utf8")).usesticks ?? {};
const SIZES = { phone: { width: 390, height: 844 }, computer: { width: 1440, height: 900 } };
const PW = "Chosen-pass1";
// What a visitor with an account at a business where they don't work reads, and the delivery line of a plan, came together.
const outsiders = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/not-here.tsx`);
// A sign-in lasts from its last use: auth_sdk 1.21.0 (agent queue item 1265).
const lasts = fs.existsSync(`${process.env.SITE_FOLDER}/app/(auth)/keep-signed-in.ts`);
// Signing out holds also against a page that was still on its way: auth_sdk 1.20.1 (agent queue item 1245).
const holds = fs.existsSync(`${process.env.SITE_FOLDER}/app/(auth)/signed-out.ts`);
// A business's own delivery platform came on 2027-01-01.
const delivers = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/plan/delivery`);
// The panes of the signed-in pages came with agent_sdk 1.59.0.
const panes = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/panes.ts`);
// Set up this business came with agent_sdk 1.60.0 (agent queue item 1269).
const setsUp = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/setup/page.tsx`);
// A business can start from a template since agent_sdk 1.65.0.
const starts = fs.existsSync(`${process.env.SITE_FOLDER}/components/custom/landing/sticks-templates.ts`);
fs.mkdirSync(OUT, { recursive: true });

const results = [];
const check = (ok, name, extra = "") => {
  const known = Object.keys(KNOWN).find((k) => name.replace(/^(phone|computer): /, "").startsWith(k));
  const word = ok ? (known ? "FIXED" : "ok") : known ? "known" : "FAIL";
  results.push({ word, name });
  console.log(`${word.padEnd(5)} ${name}${ok ? "" : `  ${String(extra).replace(/\s+/g, " ").slice(0, 420)}`}`);
};
const hub = async (path, body = {}) => (await fetch(HUB + path, { method: "POST", body: JSON.stringify(body) })).json();
const asked = async (cmd) => (await hub("/__calls")).filter((c) => c.cmd === cmd);

const browser = await chromium.launch();
// Newer browsers than this one answer a scroll with a promise. An effect that hands it on breaks the page at its clean-up
// (Ray 2026-12-24, the second error he opened), so every window here answers the new way.
const scrollsAnswer = () => {
  for (const at of [Element.prototype, window]) for (const name of ["scrollIntoView", "scrollTo", "scrollBy", "scroll"]) {
    const was = at[name]; if (was) at[name] = function (...how) { was.apply(this, how); return Promise.resolve(); };
  }
};
async function visitor(size, country = "ZA") {
  const ctx = await browser.newContext({ viewport: SIZES[size], locale: "en-ZA", timezoneId: { GB: "Europe/London", KE: "Africa/Nairobi" }[country] ?? "Africa/Johannesburg", colorScheme: "light", reducedMotion: "reduce", extraHTTPHeaders: { "x-vercel-ip-country": country } });
  await ctx.addInitScript(scrollsAnswer); const page = await ctx.newPage(); page.setDefaultTimeout(10000);
  const v = { ctx, page, size, errors: [], payments: [] };
  page.on("pageerror", (e) => v.errors.push(e.message));
  await ctx.route((u) => !["localhost"].includes(u.hostname), async (route) => {
    const r = route.request(), u = new URL(r.url());
    if (!u.hostname.endsWith("payfast.co.za")) return route.abort();
    v.payments.push(Object.fromEntries(new URLSearchParams(r.postData() ?? "")));
    return route.fulfill({ contentType: "text/html", body: "<title>PayFast</title><h1>PayFast, played by the test</h1>" });
  });
  v.text = () => page.evaluate(() => document.body.innerText.replace(/\u00a0/g, " "));
  v.at = () => { const u = new URL(page.url()); return u.pathname + u.search; };
  v.open = (path) => page.goto(SITE + path, { waitUntil: "networkidle" });
  v.sees = async (words, name, ms = 8000) => {
    const has = (t) => (words instanceof RegExp ? words.test(t) : t.toLowerCase().includes(words.toLowerCase()));
    const end = Date.now() + ms; let t = "";
    while (Date.now() < end) { t = await v.text().catch(() => ""); if (has(t)) break; await page.waitForTimeout(100); }
    check(has(t), `${size}: ${name}`, `at ${v.at()}: ${t}`); return has(t);
  };
  v.lands = async (path, name) => { try { await page.waitForURL((u) => u.pathname === path, { timeout: 8000 }); check(true, `${size}: ${name}`); } catch { check(false, `${size}: ${name}`, `at ${v.at()}: ${await v.text()}`); } };
  v.looks = async (name) => {
    await page.waitForTimeout(250);
    const l = await page.evaluate(() => ({ wide: document.documentElement.scrollWidth - innerWidth, spin: document.querySelectorAll(".animate-spin").length }));
    check(l.wide <= 0 && !l.spin, `${size}: ${name} fits the screen and has no spinner`, JSON.stringify(l));
    await page.screenshot({ path: `${OUT}/${name.replace(/\W+/g, "-")}-${size}.png`, fullPage: true, caret: "hide" });
  };
  v.fill = async ({ kind = "Business", plan, company = "Sunny Shop", name = "Thandi Nkosi", email = "thandi@made.example", password = PW, coupon } = {}) => {
    if (kind === "Personal") await page.getByRole("radio", { name: "Personal" }).click();
    if (plan) await page.selectOption("select[name=plan]", plan);
    if (kind !== "Personal") await page.fill("input[name=company_name]", company);
    await page.fill("input[name=full_name]", name); await page.fill("input[name=email]", email); await page.fill("input[name=password]", password);
    if (coupon !== undefined) { const box = page.locator("input[name=voucher_code]"); if (!(await box.count())) await page.getByRole("button", { name: "Have a coupon?" }).click(); await box.fill(coupon); }
  };
  v.create = () => page.getByRole("button", { name: "Create account" }).click();
  v.toPayfast = async (name) => { try { await page.waitForURL(/payfast/, { timeout: 8000 }); check(true, `${size}: ${name}`); return v.payments.at(-1); } catch { check(false, `${size}: ${name}`, await v.text()); return null; } };
  v.type = async (code) => { await page.fill("input[name=code]", code); await page.getByRole("button", { name: "Verify email" }).click(); };
  v.signIn = async (email, password) => { await page.fill("input[name=email]", email); await page.fill("input[name=password]", password); await page.getByRole("button", { name: "Sign in" }).click(); };
  return v;
}
async function part(size, name, run, country) {
  await hub("/__reset"); const v = await visitor(size, country);
  try { await run(v); check(!v.errors.length, `${size}: ${name}: no error in the page`, v.errors.join("; ")); }
  catch (e) { check(false, `${size}: ${name}: ran to its end`, `${e.message} at ${v.at()}`); await v.page.screenshot({ path: `${OUT}/stopped-${name.replace(/\W+/g, "-")}-${size}.png` }).catch(() => {}); }
  await v.ctx.close();
}
const wrongFor = (code) => (code === "111111" ? "222222" : "111111");

for (const size of [SIZE]) {
  await part(size, "prices", async (v) => {
    await v.open("/"); const home = await v.text();
    for (const [plan, price] of Object.entries({ Basic: "R 180", Pro: "R 450", Team: "R 720", Ultra: "R 1 800" })) check(new RegExp(`${plan}\\s+${price.replace(/ /g, "\\s")}\\s*/pm`).test(home), `${size}: the front page shows ${plan} at ${price} a month`, home.slice(home.indexOf("Pricing"), home.indexOf("Pricing") + 900));
    check(!/Lending/.test(home), `${size}: no other plan on the front page`);
    if (outsiders) check((await v.page.locator("#pricing .plan", { hasText: "Your own delivery platform, with shops and drivers" }).locator("h3").allInnerTexts()).join() === "Team,Ultra", `${size}: Team and Ultra say that a delivery platform comes with them`);
    const plans = v.page.locator("#pricing"), shot = async (name) => { await plans.scrollIntoViewIfNeeded(); await v.page.waitForTimeout(400); await plans.screenshot({ path: `${OUT}/${name}-${size}.png` }); };
    check(!/\/year/.test(home), `${size}: the front page opens on prices by the month`); await shot("prices-by-the-month");
    await plans.getByRole("button", { name: "Yearly" }).click(); const year = await v.text();
    for (const [plan, price, months] of [["Basic", "R 1 800", 10], ["Pro", "R 4 050", 9], ["Team", "R 6 480", 9], ["Ultra", "R 14 400", 8]]) check(new RegExp(`${plan}\\s+${price.replace(/ /g, "\\s")}\\s*/year\\s+12 months for the price of ${months}\\s`).test(year), `${size}: by the year the front page shows ${plan} at ${price}`, year.slice(year.indexOf("Pricing."), year.indexOf("Pricing.") + 900));
    check(!/\d\s*\/pm\s+7-day/.test(year), `${size}: by the year no price by the month is left on a card`);
    const rows = await v.page.locator(".plan-price:visible").evaluateAll((all) => all.map((p) => { const r = document.createRange(); r.selectNodeContents(p); return Math.round(r.getBoundingClientRect().height - p.querySelector("b").getBoundingClientRect().height) < 12 && p.scrollWidth <= p.clientWidth; }));
    check(rows.length === 4 && rows.every(Boolean), `${size}: every yearly price is on one row, inside its card`, JSON.stringify(rows)); await v.looks("front page by the year"); await shot("prices-by-the-year");
    await plans.getByRole("link", { name: "Start free trial" }).locator("visible=true").nth(1).click(); await v.lands("/register", "a yearly card opens the sign-up"); check(await v.page.inputValue("select[name=plan]") === "Pro (Yearly)", `${size}: with that plan by the year picked`, v.at());
    await v.open("/register"); await v.looks("sign up business"); await v.page.getByRole("radio", { name: "Personal" }).click(); await v.looks("sign up personal");
    const options = (await v.page.locator("select[name=plan] option").allInnerTexts()).map((t) => t.replace(/\s/g, " "));
    check(JSON.stringify(options) === JSON.stringify(["Basic · R 180/pm", "Pro · R 450/pm", "Team · R 720/pm", "Ultra · R 1 800/pm", "Basic · R 1 800/year", "Pro · R 4 050/year", "Team · R 6 480/year", "Ultra · R 14 400/year"]), `${size}: the sign-up shows the same prices`, options);
    await v.open("/register?plan=Team&coupon=free30"); check(await v.page.inputValue("select[name=plan]") === "Team" && await v.page.inputValue("input[name=voucher_code]") === "FREE30", `${size}: a link picks the plan and fills the coupon`);
  });
  if (starts) await part(size, "starting from a template", async (v) => {
    const start = v.page.locator(".sx-start"), plans = v.page.locator(".sx-template li button"), gets = async () => (await plans.allInnerTexts()).map((t) => t.replace(/\s+/g, " ").trim());
    await v.open("/"); const card = v.page.locator("#templates"); await card.scrollIntoViewIfNeeded(); await v.page.waitForTimeout(900);
    const words = await card.innerText(); check(/Runs on any plan\. Operator mode is best on Team\./.test(words), `${size}: template: the front page says that any plan does and which is best`, words);
    // The line at the top stays in view on the page, and would lie over the picture.
    await v.page.addStyleTag({ content: "header,[class*=top]{visibility:hidden!important}" });
    await card.screenshot({ path: `${OUT}/template-front-page-${size}.png` });
    await card.getByRole("link", { name: "Start with this one" }).click(); await v.lands("/register", "template: its button opens the sign-up");
    check(await start.getByRole("radio", { name: /Start from a template/ }).isChecked(), `${size}: template: and the choice came along`);
    const month = ["Basic · R 180/pm about 9 stories a month You run it, your Sticks help", "Pro · R 450/pm about 25 stories a month You run it, your Sticks help", "Team · R 720/pm about 20 stories a month Your Sticks run it", "Ultra · R 1 800/pm about 30 stories a month Your Sticks run it"];
    check(JSON.stringify(await gets()) === JSON.stringify(month), `${size}: template: what each plan gets, and that Team and Ultra run it by themselves`, JSON.stringify(await gets()));
    await plans.nth(3).click(); check(await v.page.inputValue("select[name=plan]") === "Ultra" && await plans.nth(3).getAttribute("aria-pressed") === "true", `${size}: template: a press on a plan picks it`);
    await v.sees("The free days hold 100, so the website may be ready only after them.", "template: what the free days hold is said before anybody pays"); await v.page.evaluate(() => scrollTo(0, 0)); await v.looks("template sign up");
    await v.page.selectOption("select[name=plan]", "Ultra (Yearly)"); check((await gets())[3] === "Ultra · R 14 400/year about 30 stories a month Your Sticks run it", `${size}: template: paid by the year, the year's credits count`, JSON.stringify(await gets()));
    await v.page.getByRole("radio", { name: "Personal" }).click(); check(!(await start.count()) && !(await plans.count()), `${size}: template: a person is not asked`);
    // Who has a business is never held up: the form opens on that, with nothing to read in between.
    await v.open("/register"); check(await start.getByRole("radio", { name: /I have a business/ }).isChecked() && !(await plans.count()), `${size}: template: who has a business goes straight on`); await v.looks("template not chosen");
    await v.open("/register?template=blog"); await v.fill({ plan: "Pro", company: "Musina News" }); await v.create(); if (!(await v.toPayfast("template: goes to PayFast as any sign-up"))) return;
    await v.open("/register"); check(await plans.nth(1).getAttribute("aria-pressed") === "true", `${size}: template: back without paying, it is still picked`);
  });
  for (const kind of ["Business", "Personal"]) for (const [plan, amount] of [["Basic", "180.00"], ["Pro", "450.00"], ["Team", "720.00"], ["Ultra", "1800.00"]]) {
    if (size === "computer" && plan !== "Pro") continue;
    await part(size, `sign up ${kind} ${plan}`, async (v) => {
      await v.open("/register"); await v.fill({ kind, plan }); await v.create();
      const f = await v.toPayfast(`${kind} ${plan}: goes to PayFast`); if (!f) return;
      check(f.amount === "0.00" && f.recurring_amount === amount && f.item_name === `${kind === "Business" ? "Sunny Shop" : "Thandi Nkosi"} - ${plan} (Monthly)`, `${size}: ${kind} ${plan}: nothing today, then R${amount} a month`, JSON.stringify(f));
      const [sent] = await asked("control:provision_new_tenant"); check(sent.payload.profile_type === (kind === "Business" ? "business" : "life"), `${size}: ${kind} ${plan}: the right kind of account`);
      check(/^data-agreement \d{4}-\d\d-\d\d, privacy \d{4}-\d\d-\d\d, terms \d{4}-\d\d-\d\d$/.test(sent.payload.terms ?? ""), `${size}: ${kind} ${plan}: the platform hears which version of each legal text was accepted`, String(sent.payload.terms));
    });
  }
  for (const [kind, plan, amount] of [["Business", "Basic", "1800.00"], ["Personal", "Pro", "4050.00"]]) await part(size, `sign up ${kind} ${plan} by the year`, async (v) => {
    await v.open("/register"); await v.fill({ kind, plan: `${plan} (Yearly)` }); await v.looks(`sign up ${kind} by the year`); await v.create();
    const f = await v.toPayfast(`${kind} ${plan} by the year: goes to PayFast`); if (!f) return;
    check(f.amount === "0.00" && f.recurring_amount === amount && f.frequency === "6" && f.item_name.endsWith(` - ${plan} (Yearly)`), `${size}: ${kind} ${plan} by the year: nothing today, then R${amount} a year`, JSON.stringify(f));
    await v.open("/register"); check(await v.page.inputValue("select[name=plan]") === `${plan} (Yearly)`, `${size}: ${kind} ${plan} by the year: back without paying, the year is still picked`);
  });
  await part(size, "a name that is taken", async (v) => {
    const go = () => v.page.getByRole("button", { name: "Go on with this name" }).click();
    await v.open("/register"); await v.fill({ company: "Sunny Bakery", email: "thandi@sunny.example", coupon: "free30" }); await v.create();
    await v.sees("There's already a business called Sunny Bakery", "a name in use: asks first"); await v.looks("a name in use");
    await v.page.fill("input[name=company_name]", "Sunny Bread"); check(await v.page.getByRole("button", { name: "Create account" }).isVisible(), `${size}: a name in use: another name takes the question away`);
    await v.page.fill("input[name=company_name]", "Sunny Bakery"); await v.create(); await v.sees("There's already a business called Sunny Bakery", "a name in use: and asks again");
    await go(); await v.sees("6-digit code to thandi@sunny.example", "a name in use: goes on when they say so");
  });
  await part(size, "a late code and another email", async (v) => {
    const press = (name) => v.page.getByRole("button", { name }).click();
    await v.page.clock.install(); await v.open("/register"); await v.fill({ email: "thandi@suny.example", coupon: "free30" }); await v.create(); await v.sees("6-digit code to thandi@suny.example", "the code step");
    await v.sees("The code works for 15 minutes.", "how long the code works"); await v.page.clock.runFor(61000); await v.sees("Look in spam too", "a late code: says where to look");
    await hub("/__later", { email: "thandi@suny.example" }); await press("Send a new code"); await v.sees("Either code works", "a new code: says that both work"); await v.looks("the code step");
    await press("Use another email"); await v.page.fill("input[name=email]", "boss@made.example"); await press("Send me a code"); await v.sees("already exists", "another email: not one that has an account");
    await v.page.fill("input[name=email]", "thandi@sunny.example"); await v.looks("another email"); await press("Send me a code"); await v.sees("6-digit code to thandi@sunny.example", "another email: the code goes there");
    await v.type(await hub("/__code", { email: "thandi@sunny.example" })); await v.sees("Log in with the email and password you chose.", "another email: then they log in with it");
  });
  await part(size, "an email that can't be changed", async (v) => {
    await v.open("/register"); await v.fill({ email: "thandi@older.example", coupon: "free30" }); await v.create(); await v.sees("6-digit code to", "a server that can't change it: the code step");
    check(!(await v.page.getByRole("button", { name: "Use another email" }).count()), `${size}: a server that can't change it: no link for it`);
  });
  await part(size, "somebody who comes back", async (v) => {
    await v.open("/register"); await v.fill({ company: "Sunny Catering", email: "thandi@old-sunny.example" }); await v.create();
    await v.sees(/You pay R\S+ now, then R\S+ a month/, "comes back: says what they pay and when"); await v.looks("comes back");
    await v.page.getByRole("button", { name: "Go to payment" }).click(); const f = await v.toPayfast("comes back: to PayFast"); check(f && f.amount !== "0.00", `${size}: comes back: pays today`, JSON.stringify(f));
  });
  await part(size, "paying and the code", async (v) => {
    await v.open("/register"); await v.fill(); await v.create(); const f = await v.toPayfast("to PayFast"); if (!f) return;
    await v.open("/register/paid"); await v.sees("Waiting for PayFast", "back before PayFast has told us: it says so"); await v.looks("waiting for payfast");
    await hub("/__payfast", { id: f.m_payment_id, what: "paid" });
    await v.sees("Check your email", "paid: goes on to the code by itself"); await v.sees("thandi@made.example", "the code step names the address"); await v.looks("the emailed code");
    const code = await hub("/__code", { email: "thandi@made.example" });
    await v.type(wrongFor(code)); await v.sees("That code isn't right. 2 tries left.", "a wrong code says so and how many tries are left");
    await v.type(wrongFor(code)); await v.type(wrongFor(code)); await v.sees("Too many wrong codes. Send a new one.", "three wrong codes: says what to do");
    await v.page.getByRole("button", { name: "Send a new code" }).click(); await v.sees("Please wait 60 seconds before asking for a new code.", "asked too soon: says how long to wait");
    await hub("/__later", { email: "thandi@made.example" }); await v.page.getByRole("button", { name: "Send a new code" }).click(); await v.sees("sent a new code", "a new code can be sent"); await v.sees(/Send again in \d:\d\d/, "and says when the next one can");
    const next = await hub("/__code", { email: "thandi@made.example" }); await v.type(next); await v.page.waitForTimeout(1500);
    check((await asked("control:onboarding_verify_pin")).at(-1).status === 200, `${size}: the new code is right`);
    await v.page.waitForTimeout(1000); await v.looks("after the code"); await v.sees("Your account is ready", "after the code: says the account is ready");
    check(await v.page.locator('a[href="/login"]', { hasText: "Log in" }).count() === 1, `${size}: after the code: a way to the sign-in`);
    await v.open("/register/paid"); await v.sees("Nothing to finish here", "the paid page opened again says nothing is left");
    await v.open("/login"); await v.signIn("thandi@made.example", PW); await v.lands("/handson", "the new owner signs in");
  });
  await part(size, "a coupon without a card", async (v) => {
    await v.open("/register"); await v.fill({ coupon: "free30" }); await v.create(); await v.sees("Check your email", "free coupon: straight to the code, no payment");
    check(!v.payments.length, `${size}: free coupon: PayFast isn't asked`); await v.looks("the code after a free coupon"); await v.type(await hub("/__code", { email: "thandi@made.example" }));
    await v.lands("/handson", "free coupon: after the right code, on to the panel");
  });
  await part(size, "a coupon with a card", async (v) => { await v.open("/register"); await v.fill({ coupon: "CARD60" }); await v.create(); const f = await v.toPayfast("coupon that asks for a card: goes to PayFast"); if (f) check((new Date(f.billing_date) - Date.now()) / 864e5 > 58 && f.amount === "0.00", `${size}: its first charge is after the free days`, JSON.stringify(f)); });
  await part(size, "refused", async (v) => {
    const tries = [["a used email", { email: "ann@made.example" }, "That email already has an account."], ["a used email in capitals", { email: "ANN@Made.example" }, "That email already has an account."], 
      ["an unknown coupon", { coupon: "NOPE" }, "We don't know that coupon code."], ["an old coupon", { coupon: "OLD" }, "That coupon has expired."], ["a used-up coupon", { coupon: "USED" }, "That coupon has been used up."],
      ["a coupon for another plan", { coupon: "PROONLY", plan: "Basic" }, "That coupon doesn't work on the plan you picked."]];
    for (const [name, o, words] of tries) { await v.open("/register"); await v.fill(o); await v.create(); if (await v.sees(words, `${name}: says why`)) { const next = await v.page.locator(".sx-refused p").last().innerText(); check(next.length > 10, `${size}: ${name}: says what to do`); check(await v.page.inputValue("input[name=full_name]") === "Thandi Nkosi", `${size}: ${name}: keeps what was typed`); } }
    await v.open("/register"); await v.fill({ coupon: "NOPE" }); await v.create(); await v.sees("We don't know that coupon code.", "refused once: says why"); await v.fill({ coupon: "OLD" }); await v.create(); await v.sees("That coupon has expired.", "refused twice on one page: says the new reason");
    await v.looks("refused"); check(!v.payments.length, `${size}: refused: PayFast never opens`);
    await v.open("/register"); await v.fill({ company: "A".repeat(200) }); await v.create(); await v.page.waitForTimeout(1200); if (!v.payments.length) await v.looks("a very long name");
    const before = (await asked("control:provision_new_tenant")).length;
    await v.open("/register"); await v.create(); await v.fill({ password: "short" }); await v.create(); await v.page.waitForTimeout(300);
    check((await asked("control:provision_new_tenant")).length === before && await v.page.locator("input[name=password]:invalid").count() === 1, `${size}: an empty form and a short password aren't sent, the browser says why`);
  });
  await part(size, "pressing twice", async (v) => { await v.open("/register"); await v.fill(); await hub("/__set", { slow: 700 }); const b = v.page.getByRole("button", { name: "Create account" }); await b.dblclick(); await b.click({ timeout: 300 }).catch(() => {}); await v.toPayfast("pressed twice: goes to PayFast"); check((await asked("control:provision_new_tenant")).length === 1, `${size}: pressed twice: one sign-up`); });
  await part(size, "PayFast left", async (v) => {
    await v.open("/register"); await v.fill({ plan: "Team", coupon: "CARD60" }); await v.create(); const f = await v.toPayfast("Team to PayFast"); if (!f) return;
    await v.open("/register"); await v.sees("Your sign-up isn't finished", "back without paying: says so"); check(await v.page.inputValue("input[name=email]") === "thandi@made.example" && await v.page.inputValue("select[name=plan]") === "Team" && await v.page.inputValue("input[name=password]") === "", `${size}: back without paying: the form is kept, not the password`); await v.looks("back without paying");
    await v.page.fill("input[name=password]", PW); await v.create(); await v.toPayfast("and can go on to PayFast again");
    await hub("/__payfast", { id: v.payments.at(-1).m_payment_id, what: "cancelled" }); await v.open("/register/paid"); await v.sees("Payment cancelled", "cancelled at PayFast: says so"); await v.sees("Nothing was charged", "and that nothing was charged"); await v.looks("cancelled");
  });
  await part(size, "PayFast late", async (v) => {
    await v.page.clock.install(); await v.open("/register"); await v.fill(); await v.create(); const f = await v.toPayfast("to PayFast, then nothing is heard"); if (!f) return;
    await v.open("/register/paid"); await v.sees("Waiting for PayFast", "nothing heard yet"); await v.page.clock.runFor(65000); await v.sees("If you saved your card, don't sign up again", "a minute later: what to do"); await v.looks("nothing heard");
    await hub("/__payfast", { id: f.m_payment_id, what: "failed" }); await v.page.clock.runFor(20000); await v.sees("We know about it and we're working on it", "account late: we know about it");
  });
  await part(size, "signing in", async (v) => {
    await v.open("/login"); await v.looks("sign in"); await v.signIn("ann@made.example", "wrong-password"); await v.sees("That email and password don't match.", "a wrong password says so");
    check(await v.page.inputValue("input[name=email]") === "ann@made.example", `${size}: and keeps the email`);
    await v.signIn(" Ann@Made.example".trim(), "right-password"); await v.lands("/handson", "the right one opens the panel"); if (size === "phone") await v.page.getByRole("button", { name: "Open menu" }).click(); await v.sees("Sunny Shop", "with the business's own name"); check(!/Sticks Platforms/.test(await v.text()), `${size}: and not the name of the company behind Sticks`); await v.looks("signed in");
    await v.open("/login"); await v.lands("/handson", "the sign-in page goes on to the panel"); await v.open("/register"); await v.lands("/handson", "the sign-up page too");
    for (const path of ["/handson/control/fleet", "/handson/control/errors", "/handson/control/feature-switches", "/admin", "/manager"]) { const r = await v.page.goto(SITE + path); check(r.status() === 404 && !/Fleet|Feature switches|Your servers/.test(await v.text()), `${size}: a customer can't open ${path}`, `${r.status()} ${await v.text()}`); }
    await v.open("/handson"); const late = (await v.ctx.cookies()).filter((c) => c.name.includes("session-token")); if (size === "phone") await v.page.getByRole("button", { name: "Open menu" }).click(); await v.page.getByRole("button", { name: "Sign out" }).locator("visible=true").first().click(); await v.lands("/", "signing out goes to the front page");
    await v.open("/handson"); await v.lands("/login", "and the panel is closed"); check((await asked("api.user.logout")).length === 1, `${size}: signing out tells the server`);
    // A page asked for before "Sign out" that answers after it brings the sign-in cookie back (agent queue item 1245).
    if (holds) {
      check(late.length > 0, `${size}: there is a sign-in cookie to bring back`);
      await v.ctx.addCookies(late); await v.open("/handson"); await v.lands("/login", "signing out holds when a late page brings the sign-in back"); check(!(await v.ctx.cookies()).some((c) => c.name.includes("session-token")), `${size}: and that sign-in is taken away`);
      await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "whoever signs in again is in"); await v.open("/handson"); await v.lands("/handson", "and stays in");
    }
  });
  await part(size, "a business's home", async (v) => {
    await v.open("/login"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "a business owner's home opens"); await v.sees("Should I send the quote for 120 rolls?", "home: the question that waits longest");
    await v.sees(/R\s?54[,\s]400/, "home: sales this month"); await v.sees(/R\s?12[,\s]650/, "home: what is owed"); await v.sees("1,268", "home: credits used"); await v.looks("home of a business");
    check(!/suppliers|Anthropic|Servers running|Plans paid/.test(await v.page.content()), `${size}: home: a business sees nothing of the platform's`);
    await v.sees(/Good (morning|afternoon|evening)/, "home: greets"); await v.sees(/things wait for you|\d of \d busy/, "home: says how many things wait, or how many Sticks are busy"); await v.sees("3 invoices are late", "home: late invoices wait too");
    await v.page.getByRole("button", { name: "Send the email" }).click(); await v.sees("Your answer is sent", "answered on the home: says that it is sent"); await v.sees("Which photo goes on Saturday's post?", "answered on the home: the next question comes first"); check(v.at() === "/handson?sent=1", `${size}: answered on the home: still on the home`, v.at());
    check((await asked("/internal/waiting/answer")).at(-1)?.payload.message === "m-2", `${size}: answered: the answer reached the Stick`);
    await v.page.getByRole("link", { name: "Answer", exact: true }).first().click(); await v.lands("/handson/answer", "home: Answer opens the question"); await v.looks("answer a Stick"); await v.page.fill("textarea", "The bread rack"); await v.page.getByRole("button", { name: "Send", exact: true }).click(); await v.sees("Nothing is waiting for your answer", "answered in own words: nothing waits any more");
    check((await asked("/internal/waiting/answer")).at(-1)?.payload.text === "The bread rack", `${size}: answered in own words: the words reached the Stick`);
    await hub("/__set", { engineDown: true }); await v.open("/handson"); await v.sees("We couldn't reach your Sticks", "home: says so when the Sticks can't be reached"); check(/54[,\s]400/.test(await v.text()), `${size}: home: and still shows the other figures`);
  });
  await part(size, "buying credits", async (v) => {
    const packs = [{ product_id: "p-small", credits: 20, web_price_zar: "11.00" }, { product_id: "p-app", credits: 30 }, { product_id: "p-large", credits: 60, web_price_zar: "33.00" }], soon = new Date(Date.now() + 9 * 864e5).toISOString();
    await v.open("/handson/credits"); await v.lands("/login", "credits: signed out: asks to sign in");
    await v.signIn("ann@made.example", "right-password"); await v.lands("/handson/credits", "credits: and goes on to them"); await v.sees("aren't counted right now", "credits: nothing to buy while none are counted");
    // No pack on sale: nothing offers one, and the page says when new credits come.
    await hub("/__set", { credits: { state: "out", balance: 0, percent: 100, renews_at: soon }, packs: [] });
    await v.open("/handson"); await v.sees("You have used all your credits", "home: no pack on sale: says that the credits are used up"); check(!(await v.page.getByRole("link", { name: "Top up" }).count()), `${size}: home: and offers none`);
    await v.open("/handson/credits"); await v.sees(/carry on by themselves on \d/, "credits: no pack on sale: when they come by themselves"); await v.sees("aren't on sale right now", "credits: and nothing to buy"); check(!(await v.page.getByRole("button", { name: /^Pay R/ }).count()), `${size}: credits: no Pay button`); await v.looks("credits with nothing on sale");
    await hub("/__set", { packs });
    await v.open("/handson"); await v.sees("You have used all your credits", "home: says that the credits are used up"); await v.sees(/things wait for you|\d of \d busy/, "home: and that questions wait or who is busy"); await v.sees("Should I send the quote for 120 rolls?", "home: and shows them under it"); await v.looks("home with no credits left");
    await v.page.getByRole("link", { name: "Top up" }).click(); await v.lands("/handson/credits", "credits: Top up opens them"); await v.sees(/Your Sticks carry on by themselves when you top up, or on \d/, "credits: what happens next"); await v.sees("R33", "credits: the packs with their prices"); check(!/30 credits/.test(await v.text()), `${size}: credits: a pack that only the app sells isn't here`); await v.looks("top up credits");
    await v.page.getByText("60 credits").click(); await v.page.getByRole("button", { name: "Pay R33" }).dblclick(); await v.page.waitForURL(/payfast/, { timeout: 8000 }).catch(() => {});
    const f = v.payments.at(-1); check(f?.amount === "33.00" && (await asked("/internal/credits/checkout")).length === 1, `${size}: credits: pressed twice, PayFast is asked once, for the pack that was picked`, JSON.stringify(f));
    await v.open("/credits/paid?left=1"); await v.lands("/handson/credits", "credits: left PayFast: back to them"); await v.sees("Nothing was charged", "credits: and says that nothing was charged");
    await v.page.getByText("60 credits").click(); await v.page.getByRole("button", { name: "Pay R33" }).click(); await v.page.waitForURL(/payfast/, { timeout: 8000 }).catch(() => {});
    await v.open("/credits/paid"); await v.lands("/handson/credits", "credits: paid: back to them"); await v.sees("PayFast is telling us about your payment", "credits: waits for PayFast's word"); check(/You have used all your credits/.test(await v.text()), `${size}: credits: nothing is added before it`);
    await hub("/__payfast", { id: v.payments.at(-1).m_payment_id, what: "paid" }); await v.sees("Your credits are in", "credits: they are in", 12000); await v.sees(/Credits left\s+60/i, "credits: and counted"); await v.looks("credits are in");
    await v.open("/credits/paid"); await v.sees("Go back to the Sticks app", "credits: bought in the app: says where to go"); await v.looks("credits bought in the app");
    await v.open("/handson"); await v.sees("Should I send the quote for 120 rolls?", "home: the questions are first again"); await v.page.getByRole("link", { name: /Credits used/ }).click(); await v.lands("/handson/credits", "home: Credits used opens the credits");
    await hub("/__set", { packOwner: false }); await v.page.getByRole("button", { name: "Pay R11" }).click(); await v.sees("Only the owner of the business can buy credits", "credits: only the owner buys");
  });
  // Ray 2026-12-23: "Yes, build all three", and to stopping a plan "Yes, build it".
  await part(size, "a business's plan", async (v) => {
    const p = v.page, press = (name) => p.getByRole("button", { name }).click();
    await v.open("/handson/plan"); await v.lands("/login", "plan: signed out: asks to sign in"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson/plan", "plan: and goes on to it");
    await v.sees(/R\s?450\s*\/pm/, "plan: what it costs"); await v.sees("What you paid", "plan: what was paid"); await v.sees("Next payment", "plan: the next payment"); await v.looks("your plan");
    await p.getByRole("link", { name: "Change plan" }).click(); await v.lands("/handson/plan/change", "plan: Change plan opens the plans"); await v.sees("Your plan now", "plan: the plan of now is marked"); await v.looks("change plan"); await p.getByRole("link", { name: "Yearly" }).click(); await v.sees("/year", "plan: and by the year"); await v.looks("change plan by the year");
    await v.open("/handson/plan/change?to=Team%20(Monthly)"); await v.sees("Team starts today", "plan: a bigger one starts today"); await v.sees("12 days", "plan: with the paid days on it"); await v.looks("change to a bigger plan");
    await press(/^Pay R/); let f = await v.toPayfast("plan: goes to PayFast"); check(f?.amount === "720.00" && f?.recurring_amount === "720.00", `${size}: plan: PayFast gets the price on the button`, JSON.stringify(f));
    await v.open("/handson/plan?done=left"); await v.sees("Nothing was taken and your plan is the same", "plan: left PayFast: says so");
    await v.open("/handson/plan/change?to=Basic%20(Monthly)"); await v.sees(/Basic starts on \d/, "plan: a smaller one starts later"); await v.looks("change to a smaller plan"); await p.locator("main form button, main button.hub-btn").last().click(); f = await v.toPayfast("plan: the smaller one goes to PayFast too"); check(f?.amount === "0.00" && f?.recurring_amount === "180.00", `${size}: plan: and takes nothing today`, JSON.stringify(f));
    await v.open("/handson/plan"); await p.getByRole("link", { name: "Stop my plan" }).click(); await v.lands("/handson/plan/stop", "plan: Stop my plan asks first"); await v.looks("stop my plan"); await p.locator("main button").first().click(); await v.sees("Nothing more will be taken", "plan: stopped"); await v.sees(/Pro stops on \d/, "plan: and says until when"); await v.looks("a stopped plan");
    await press(/Stay on Pro/); await v.sees("You keep the plan you have", "plan: Stay on Pro takes it back"); check((await asked("tenant.api.stop_my_plan")).length === 1 && (await asked("tenant.api.keep_my_plan")).length === 1, `${size}: plan: each was asked once`);
    await hub("/__set", { myPlan: { ...(await hub("/__state", { key: "myPlan" })), can_change: false } }); await v.open("/handson/plan"); await v.sees("Only the owner of the business can change the plan", "plan: a worker can only read it"); check(!(await p.getByRole("link", { name: /Change plan|Stop my plan/ }).count()), `${size}: plan: and has no way to change it`);
  });
  // Ray 2027-01-01: "Yes. A switch bring app customize options".
  if (delivers) await part(size, "a business's delivery platform", async (v) => {
    const p = v.page, press = (name) => p.getByRole("button", { name, exact: true }).click(), set = (delivery) => hub("/__set", { delivery });
    await v.open("/login"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "delivery: signed in");
    await v.open("/handson/plan"); await v.sees("What you paid", "delivery: the plan opens"); check(!/Delivery platform/.test(await v.text()), `${size}: delivery: a plan without one says nothing of it`);
    await v.open("/handson/plan/delivery"); await v.sees("This comes with Team and Ultra", "delivery: and its page says what it comes with"); check(!(await p.getByRole("button", { name: "Turn it on" }).count()), `${size}: delivery: with nothing to turn on`);
    await set({ allowed: true, on: false, may_switch: true }); await v.open("/handson/plan"); await v.sees("Delivery platform", "delivery: Team has it on the plan"); await v.looks("your plan with a delivery platform"); await p.getByRole("link", { name: "Off", exact: true }).click(); await v.lands("/handson/plan/delivery", "delivery: and opens it");
    await v.sees("Nobody can join or order until you turn this on", "delivery: off at the start"); check(!/Your apps/.test(await v.text()), `${size}: delivery: off: nothing to choose yet`); await v.looks("delivery platform off");
    await press("Turn it on"); await v.sees("Your delivery platform is on", "delivery: turned on"); await v.sees("Sunny Shop Driver", "delivery: on: its apps by their names"); await v.sees("makes no app by itself", "delivery: on: who makes the apps"); await v.looks("delivery platform on");
    await p.fill("#app-name", "Uber Buns"); await press("Save"); await v.sees("is somebody else's name", "delivery: a name that isn't theirs is refused"); await v.looks("delivery platform name refused");
    await p.fill("#app-name", "Sunny Go"); await p.fill("#app-line", "Fresh, at your door"); await p.locator(".plan-colours label").nth(2).click(); await v.sees("Sunny Go Manager", "delivery: the apps are drawn while typing");
    await press("Save"); await v.sees("Your choices are ready", "delivery: saved"); const kept = (await asked("api.builder.app_look.save")).at(-1)?.payload; check(kept?.name === "Sunny Go" && kept?.line === "Fresh, at your door" && kept?.colour === "#2E7D32", `${size}: delivery: what was chosen is what is kept`, JSON.stringify(kept)); await v.looks("delivery platform saved");
    await set({ allowed: true, on: true, may_switch: true, shops: 3, drivers: 5, open_orders: 2 }); await v.open("/handson/plan/delivery"); await press("Turn it off"); await v.sees("Your 2 open orders are still finished", "delivery: turning it off says first what stops"); check((await asked("tenant.api.switch_my_delivery_platform")).length === 1, `${size}: delivery: and nothing has stopped yet`); await v.looks("delivery platform turn off");
    await press("Turn off the delivery platform"); await v.sees("Your delivery platform is off. Nothing was deleted", "delivery: turned off");
    await set({ allowed: true, on: true, may_switch: false, shops: 3, drivers: 5, open_orders: 2 }); await v.open("/handson/plan/delivery"); await v.sees("Only the owner of the business can turn this on or off", "delivery: who runs it beside the owner sees it and can't switch");
  });
  await part(size, "the platform's home", async (v) => {
    await v.open("/login"); await v.signIn("boss@made.example", "right-password"); await v.page.fill("#two_factor_code", "123456"); await v.page.getByRole("button", { name: /^sign in/i }).click(); await v.lands("/handson", "the platform's home opens");
    await v.sees("Should I restart the server tonight?", "platform home: the question"); await v.sees("Your suppliers", "platform home: the suppliers"); await v.sees(/1 of 1/, "platform home: servers running"); await v.looks("home of the platform");
    // The balance: what Anthropic charged up to `upto`, then what the Sticks used from that very moment on.
    const typed_at = new Date(Date.now() - 5 * 864e5).toISOString(), upto = new Date(Date.now() - 864e5).toISOString(), old = new Date(Date.now() - 4 * 864e5).toISOString();
    const shows = async (real, words, what, usd = 420) => { await hub("/__set", { balance: { usd, typed_at, ...(real && { real }) }, spentSince: { [typed_at]: 80, [upto]: 1.5, [old]: 30 } }); await v.open("/handson"); for (const w of [words].flat()) await v.sees(w, `platform home: ${what}`); };
    await shows({ state: "ok", usd: 100.25, upto }, ["$318 left", "Anthropic's own count up to"], "Anthropic's count, then the Sticks'"); await v.looks("home of the platform balance");
    await shows({ state: "refused", usd: 100.25, upto }, ["$318 left", "Anthropic refused the key."], "a refused key");
    await shows({ state: "no_answer", usd: 90, upto: old }, ["$300 left", "Anthropic didn't answer."], "no answer for days");
    await shows({ state: "no_access", usd: null, upto: null }, ["$340 left", "The key can't read what Anthropic charged.", "Only what your Sticks used, nothing else"], "an account that isn't an organization");
    await shows({ state: "none", usd: null, upto: null }, ["$340 left", "Only what your Sticks used, nothing else"], "no key"); await shows({ state: "wait", usd: null, upto: null }, ["$340 left", "until Anthropic's own count comes in"], "just typed in");
    await shows({ state: "ok", usd: 100.25, upto }, ["$0 left", "More was used than you typed in."], "more used than typed in", 50); await shows(null, "$340 left", "an older hub"); check(!/own count|Only what your Sticks/.test(await v.text()), `${size}: platform home: and an older hub says nothing of it`);
    await hub("/__set", { engineDown: true }); await shows({ state: "ok", usd: 100.25, upto }, "$320 left", "Anthropic's count alone when the Sticks can't be reached"); await hub("/__set", { engineDown: false, balance: null });
  });
  // Ray 2027-01-01: "maybe intoduce adjustable planes like we have in duet app or our dart app", "with hide side bars?".
  if (panes) await part(size, "the panes", async (v) => {
    await v.open("/login"); await v.signIn("boss@made.example", "right-password"); await v.page.fill("#two_factor_code", "123456"); await v.page.getByRole("button", { name: /^sign in/i }).click(); await v.lands("/handson", "panes: signed in");
    const seen = await browser.newContext({ storageState: await v.ctx.storageState(), viewport: size === "phone" ? SIZES.phone : { width: 1366, height: 720 }, deviceScaleFactor: 2, colorScheme: "dark", locale: "en-ZA", timezoneId: "Africa/Johannesburg", reducedMotion: "reduce" });
    await seen.addInitScript(() => localStorage.setItem("theme", "dark")); await seen.addInitScript(scrollsAnswer); const p = await seen.newPage(); p.setDefaultTimeout(8000); p.on("pageerror", (e) => v.errors.push(e.message));
    const go = async (path) => { await p.goto(SITE + path, { waitUntil: "networkidle" }); await p.evaluate(() => document.fonts.ready); }, picture = async (name) => { await p.mouse.move(700, 5); await p.waitForTimeout(250); await p.screenshot({ path: `${OUT}/panes-${name}-${size}.png` }); };
    const say = (ok, name, extra) => check(ok, `${size}: panes: ${name}`, extra), words = () => p.evaluate(() => document.body.innerText);
    const box = (sel) => p.evaluate((q) => { const e = document.querySelector(q), r = e?.getBoundingClientRect(); return r && r.width ? { left: Math.round(r.left), right: Math.round(r.right), width: Math.round(r.width) } : null; }, sel);
    await go("/handson"); await picture("home");
    const stick = () => p.getByRole("region", { name: "Kabelo" });
    if (size === "phone") {
      say(!(await box(".pane-edge.is-left")) && !(await box(".pane-toggle.is-left")), "a phone has one part at a time");
      await p.locator("main").getByRole("link", { name: "Kabelo", exact: true }).click(); await stick().waitFor(); await picture("stick"); say(/Invoices of the week/.test(await stick().innerText()), "a Stick comes up with what it did last", await stick().innerText());
      await stick().getByRole("link", { name: "Close" }).click(); await stick().waitFor({ state: "hidden" }); say(true, "and goes away again"); await seen.close(); return;
    }
    const menu = ".panel-menu", side = ".pane-side", first = { menu: await box(menu), side: await box(side) };
    say(first.menu?.width === 248 && first.side?.width === 340, "the menu, the page and its side stand beside each other", JSON.stringify(first));
    const drag = async (edge, by) => { const e = await p.locator(`.pane-edge.is-${edge}`).boundingBox(), y = e.y + 300, x = e.x + e.width / 2; await p.mouse.move(x, y); await p.mouse.down(); await p.mouse.move(x + by / 2, y, { steps: 4 }); await p.mouse.move(x + by, y, { steps: 4 }); await p.mouse.up(); };
    await drag("left", 60); await drag("right", -90); const wide = { menu: await box(menu), side: await box(side) }; say(wide.menu?.width === 308 && wide.side?.width === 430, "each edge can be dragged", JSON.stringify(wide)); await picture("home-dragged");
    await go("/handson/control/fleet"); await go("/handson"); const again = { menu: await box(menu), side: await box(side) }; say(JSON.stringify(again) === JSON.stringify(wide), "and stays where it was left, on the next visit too", JSON.stringify(again));
    await p.locator(".pane-edge.is-left").focus(); await p.keyboard.press("ArrowLeft"); say((await box(menu))?.width === 292, "an arrow key moves it too", JSON.stringify(await box(menu)));
    for (const edge of ["left", "right"]) { const e = await p.locator(`.pane-edge.is-${edge}`).boundingBox(); await p.mouse.dblclick(e.x + e.width / 2, e.y + 200); } const back = { menu: await box(menu), side: await box(side) }; say(JSON.stringify(back) === JSON.stringify(first), "a double click puts both back", JSON.stringify(back));
    await p.getByRole("button", { name: "Hide the menu" }).click(); say(!(await box(menu)), "a button hides the menu"); await picture("home-no-menu"); await p.getByRole("button", { name: "Hide the side" }).click(); say(!(await box(".pane-bar")) && /Plans paid/.test(await words()), "another the side, and its figures stand in the page then", await words()); await picture("home-both-hidden");
    await go("/handson"); say(!(await box(menu)) && !(await box(".pane-bar")), "hidden stays hidden on the next visit"); await p.keyboard.press("Control+b"); await p.keyboard.press("Control+j"); say(!!(await box(menu)) && !!(await box(".pane-bar")), "Ctrl B and Ctrl J bring them back");
    await drag("left", -130); say(!(await box(menu)), "dragged shut the menu is hidden"); await p.getByRole("button", { name: "Show the menu" }).click(); say((await box(menu))?.width === 220, "and comes back at its smallest", JSON.stringify(await box(menu))); { const e = await p.locator(".pane-edge.is-left").boundingBox(); await p.mouse.dblclick(e.x + e.width / 2, e.y + 200); }
    await p.locator(menu).getByRole("button", { name: /Sticks Platforms/ }).click(); await p.locator(menu).getByRole("link", { name: /Tumi/ }).waitFor(); await p.getByRole("button", { name: "Hide the side" }).click(); await p.locator(menu).getByRole("link", { name: /Kabelo/ }).click(); await stick().waitFor(); say(/Invoices of the week/.test(await stick().innerText()) && !!(await box(".pane-bar")), "a Stick pressed in the menu opens its side", await words()); await picture("stick");
    await p.locator(".pane-bar").getByRole("button", { name: "Close" }).click(); await p.getByText("Plans paid").waitFor(); say(new URL(p.url()).search === "", "the cross goes back to the figures"); await go("/handson"); say(await p.locator(menu).getByRole("link", { name: /Tumi/ }).isVisible(), "a business that was opened stays open");
    await go("/handson/control/errors"); await picture("errors"); const open = p.getByRole("complementary", { name: "The open error" }); say(!!(await box(".pane-bar")) && (await open.boundingBox()).width === 340 && await open.getByRole("button", { name: "Mark as seen" }).isVisible(), "the open error is the page's side");
    await p.keyboard.press("Control+j"); await picture("errors-side-hidden"); say(await open.getByRole("button", { name: "Mark as seen" }).isVisible() && !(await box(".pane-bar")), "hidden it stands beside the list"); await p.keyboard.press("Control+j"); await go("/handson/customers"); await picture("customers"); say(!(await box(".pane-toggle.is-right")) && !(await box(".pane-edge.is-right")), "a page with nothing beside it has the room");
    for (const [w, h] of [[1100, 700], [1000, 700], [1920, 1000]]) { await p.setViewportSize({ width: w, height: h }); await go("/handson"); say(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `nothing is wider than a window of ${w}`); await picture(`home-${w}`); }
    await seen.close();
  });
  // Ray 2026-12-23, using the signed-in pages: "header should be same as when logout", "no theme switch", the scrollbar, the tender, "opens at bottom of list", "opening each page kinda slow".
  await part(size, "the signed-in frame", async (v) => {
    const p = v.page, bar = () => p.evaluate(() => { const h = document.querySelector("header"), box = (e) => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.height)]; };
      return { words: [...h.querySelectorAll(".brand,.nav-links a,.menu-btn,.sign-in,.getapp button")].filter((e) => e.offsetParent).map((e) => e.innerText || e.getAttribute("aria-label")), brand: box(h.querySelector(".brand")), size: box(h)[2], scroll: getComputedStyle(document.documentElement).scrollbarColor }; }).catch((e) => ({ none: String(e).slice(0, 80) }));
    await v.open("/"); const out = await bar();
    await v.open("/login"); await v.signIn("boss@made.example", "right-password"); await p.fill("#two_factor_code", "123456"); await p.getByRole("button", { name: /^sign in/i }).click(); await v.lands("/handson", "frame: signed in"); await p.waitForTimeout(500);
    const inside = await bar(); check(!inside.none && inside.words.join() === out.words[0] && inside.size < out.size + 2 && inside.scroll === out.scroll, `${size}: frame: the header and the scrollbar are the front page's, without its buttons, and no higher`, `${JSON.stringify(out)} / ${JSON.stringify(inside)}`);
    // Back shows the page that was left, not the shimmer of the press that opened the other one.
    { const open = async (name) => { if (size === "phone") await p.getByRole("button", { name: "Open menu" }).click(); await p.getByRole("link", { name: new RegExp(`^${name}`) }).locator("visible=true").first().click(); };
      await open("Fleet"); await v.lands("/handson/control/fleet", "frame: Fleet opens"); await p.waitForTimeout(300); await p.goBack(); await v.lands("/handson", "frame: Back goes home"); await p.waitForTimeout(700);
      check(await p.locator("main h1, main h2").locator("visible=true").count() > 0 && !(await p.locator("main .panel-loading, main .shimmer").locator("visible=true").count()), `${size}: frame: and Back shows the page again`, await v.text()); }
    if (size === "phone") await p.getByRole("button", { name: "Open menu" }).click();
    for (const words of ["boss@made.example", "Sign out", "Fleet"]) await v.sees(words, `frame: ${words} is there`);
    if (size === "phone") { await p.screenshot({ path: `${OUT}/signed-in-menu-phone.png` }); await p.keyboard.press("Escape"); }
    if (size === "computer") { const foot = await p.locator("aside").innerText(); check(/Sticks Platforms\s+boss@made\.example/.test(foot) && /Errors\s+2/.test(foot), "computer: frame: the menu names the company, and says how many errors are new", foot); }
    // Search anything: by its key or its button, the arrows and Enter.
    if (size === "computer") await p.keyboard.press("/"); else await p.getByRole("button", { name: "Search", exact: true }).click();
    const finder = p.getByRole("dialog", { name: "Search anything" }); await finder.getByRole("searchbox").or(finder.locator("input")).first().fill("fea"); await p.waitForTimeout(150); const left = await finder.locator("li").allInnerTexts(); check(left[0]?.includes("Feature switches") && left.slice(1).every((w) => /^Look for/.test(w.trim())), `${size}: search: only what fits is left`, await finder.innerText()); await p.screenshot({ path: `${OUT}/look-search-${size}.png` });
    await p.keyboard.press("Enter"); await v.lands("/handson/control/feature-switches", "search: Enter opens the page"); await p.waitForTimeout(300); check(!(await finder.isVisible()), `${size}: search: and closes`); await v.sees("Voice calls", "feature switches: the table is there").catch(() => {}); await v.looks("look feature switches"); await p.getByRole("button", { name: "For one business" }).click(); await p.locator("#fs-tenant").selectOption({ index: 1 }); await p.waitForTimeout(200); await p.screenshot({ path: `${OUT}/look-switches-one-${size}.png` });
    await v.open("/handson/control/fleet"); await p.waitForTimeout(600); await v.looks("look fleet"); await v.open("/handson");
    if (size === "phone") { const b = await p.locator(".panel-bar").boundingBox(); check(b && Math.round(b.y + b.height) === SIZES.phone.height, "phone: the bar stands at the bottom", JSON.stringify(b)); await p.locator(".panel-bar").getByRole("button", { name: /Platform/ }).click(); await p.waitForTimeout(300); await p.screenshot({ path: `${OUT}/look-sheet-phone.png` }); await p.getByRole("dialog", { name: "Platform" }).getByRole("link", { name: /Errors/ }).click(); await v.lands("/handson/control/errors", "the bar's Platform opens Errors"); await v.open("/handson"); }
    { const dark = () => p.evaluate(() => document.documentElement.classList.contains("dark")), was = await dark(); await p.getByRole("button", { name: "Switch light or dark" }).click({ timeout: 2000 }).catch(() => {}); await p.waitForTimeout(300); check((await dark()) !== was, `${size}: frame: the switch turns light and dark`); await p.getByRole("button", { name: "Switch light or dark" }).click(); }
    const found = { message: "m-9", stick: { id: "s-2", name: "Mandy", role: "Chief of staff", color: "#8E6BB0", pronouns: "she" }, asked_at: new Date().toISOString(), site: null, answer_by: "2099-07-08", said: "", detail: "REQUEST FOR POTENTIAL SERVICE PROVIDERS TO SUBMIT A QUOTATION TO MIDC FOR A SYSTEM TO MAKE AND RECEIVE CALLS, AND TO DO REPORTS FOR MONTHLY BILLING.\nWhere: Gauteng\nThe documents on file cover it.", draft: null, options: [{ id: "accept", label: "Accept" }, { id: "decline", label: "Decline" }], typed: false, in_app: false };
    found.full = found.question = "I found a tender that fits you: PR2099001, from Made Industry Development Centre (MIDC). It closes on 2099-07-08. Shall I take it on?"; await hub("/__set", { asks: { Boss: [found] } });
    // Ray's own window on a computer.
    const seen = await browser.newContext({ storageState: await v.ctx.storageState(), viewport: size === "phone" ? SIZES.phone : { width: 1360, height: 617 }, deviceScaleFactor: 2, colorScheme: "dark", locale: "en-ZA", timezoneId: "Africa/Johannesburg", reducedMotion: "reduce" });
    await seen.addInitScript(() => localStorage.setItem("theme", "dark")); await seen.addInitScript(scrollsAnswer); const q = await seen.newPage(); q.setDefaultTimeout(8000); q.on("pageerror", (e) => v.errors.push(e.message)); const picture = (name) => q.screenshot({ path: `${OUT}/${name}-${size}.png` }), words = () => q.evaluate(() => document.body.innerText);
    await q.goto(SITE + "/handson", { waitUntil: "networkidle" }); await q.evaluate(() => document.fonts.ready); const home = await words(); await picture("frame-home-tender");
    check(/Mandy found a tender for you/.test(home) && /A system to make and receive calls, and to do reports for monthly billing/.test(home) && !/I found a tender/.test(home), `${size}: tender: the card says what the work is`, home);
    check(/8 Jul 2099/.test(home) && !/2099-07-08/.test(home), `${size}: tender: its closing day is written out`, home);
    const go = await q.getByRole("button", { name: "Take it on" }).boundingBox(); check(go && go.y + go.height <= q.viewportSize().height, `${size}: tender: the button is in view without scrolling`, JSON.stringify(go));
    await q.getByRole("link", { name: /A system to make and receive calls/ }).click(); await q.waitForURL(/answer/); await q.getByRole("button", { name: "Take it on" }).waitFor(); await q.waitForTimeout(400); await q.screenshot({ path: `${OUT}/frame-answer-tender-${size}.png`, fullPage: true });
    check(/Should I take it on\?/.test(await words()), `${size}: tender: the page asks whether to take it on`, await words());
    // Several of them are one row, called opportunities (Ray 2026-12-24).
    await hub("/__set", { asks: { Boss: [found, { ...found, message: "m-10", answer_by: "2099-06-01", full: found.full.replace("PR2099001", "PR2099002").replace("2099-07-08", "2099-06-01") }] } }); await q.goto(SITE + "/handson", { waitUntil: "networkidle" });
    check(/2 opportunities for you/.test(await words()) && /first closes 1 Jun 2099/.test(await words()) && !/found a tender/.test(await words()), `${size}: several finds: one row with their number`, await words()); await q.getByRole("link", { name: "Look at them" }).click(); await q.waitForURL(/answer/); await q.getByRole("button", { name: "Take it on" }).waitFor(); await picture("look-opportunities"); await hub("/__set", { asks: { Boss: [found] } });
    // Errors: each opens beside the list, on a phone over it, and the list never moves (Ray 2026-12-23 and 24: "opens at bottom of list", "click another and it breaks").
    await q.goto(SITE + "/handson/control/errors", { waitUntil: "networkidle" }); await picture("look-errors"); const row = (file) => q.locator(".board-list").getByRole("button").filter({ hasText: file }), side = q.getByRole("complementary", { name: "The open error" }), stands = () => q.evaluate(() => [scrollY, Math.round(document.querySelector(".board-list").getBoundingClientRect().top)].join()), shown = () => side.innerText().catch(() => "");
    const was = await stands(); await row("wallet/book.py").click(); await q.waitForTimeout(400); const at = await side.boundingBox();
    check(/req-102/.test(await shown()) && at && at.y >= 0 && at.y < 420 && at.x + at.width <= q.viewportSize().width && was === (await stands()), `${size}: errors: the details open in view and the list doesn't move`, JSON.stringify([at, was, await stands()])); await picture("look-errors-open");
    if (size === "phone") { await side.getByRole("button", { name: /Next error/ }).click(); await q.waitForTimeout(300); check(/req-103/.test(await shown()), "phone: errors: Next error opens the next one", await shown()); await side.getByRole("button", { name: "Close" }).click(); await q.waitForTimeout(300); check(!(await side.isVisible()), "phone: errors: Close shows the list again"); }
    await row("crm/lead.py").click(); await q.waitForTimeout(400); check(/req-101/.test(await shown()) && !/req-102/.test(await shown()) && (await row("wallet/book.py").isVisible()), `${size}: errors: a second one opens, and the first one closes`, await shown()); await picture("look-errors-second");
    await side.getByRole("button", { name: "Mark as seen" }).click(); await q.waitForTimeout(500); check(/You have seen this one/.test(await shown()) && (await asked("control:error_mark_seen")).length === 1, `${size}: errors: marked as seen, it says so at once`, await shown());
    if (size === "phone") await side.getByRole("button", { name: "Close" }).click(); await q.getByRole("button", { name: /^New/ }).first().click(); await q.waitForTimeout(200); check((await q.locator(".board-list li").count()) === 1, `${size}: errors: New shows only the new ones`); await q.getByRole("button", { name: /^All/ }).click(); await q.getByRole("searchbox", { name: "Search errors" }).fill("tenders"); await q.waitForTimeout(200); check((await q.locator(".board-list li").count()) === 1, `${size}: errors: the search finds one by its file`);
    await q.goto(SITE + "/handson", { waitUntil: "networkidle" }); check(/Good (morning|afternoon|evening)/.test(await words()), `${size}: errors: left with one open, the next page is there`, await words());
    await q.close(); await seen.close();
    // How long a pressed page leaves the old one standing, with a server that takes 400 ms over each answer. The time is in the picture's name.
    if (size === "computer") {
      await hub("/__set", { slow: 400 }); await v.open("/handson");
      for (const [name, words] of [["Errors", "What went wrong"], ["Feature switches", "Reaches each business"], ["Home", "Plans paid"]]) {
        const from = Date.now(); await p.locator("aside").getByRole("link", { name: new RegExp(`^${name}`) }).first().click();
        const first = p.waitForFunction((w) => [...document.querySelectorAll("main .shimmer")].some((e) => e.offsetParent) || document.querySelector("main").innerText.includes(w), words, { polling: 10 }).then(() => Date.now() - from), whole = p.waitForFunction((w) => document.querySelector("main").innerText.includes(w), words, { polling: 10 }).then(() => Date.now() - from);
        const [a, b] = await Promise.all([first, whole]); await p.screenshot({ path: `${OUT}/time-${name.replace(/ /g, "-")}-first-${a}ms-page-${b}ms.png` }); check(a < 250, `computer: a page pressed in the menu answers at once: ${name}`, `${a} ms, the page itself ${b} ms`); await p.waitForTimeout(1500);
      }
      const again = Date.now(); await p.locator("aside").getByRole("link", { name: /^Errors/ }).first().click(); await p.getByText("wallet/book.py").waitFor(); const ms = Date.now() - again;
      check(ms < 350, "computer: Errors opened again shows its rows before the server's new answer", `${ms} ms`);
    }
  });
  if (size === "computer") await part(size, "signed in for more than ten minutes", async (v) => {
    await v.open("/login"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "long signed in: opens"); await v.page.waitForLoadState("networkidle");
    fs.writeFileSync(`${process.env.OUT}/clock`, String(11 * 60e3)); await v.page.waitForTimeout(400); await hub("/__set", { slow: 400 }); const was = (await asked("api.system.my_sdks")).length, from = Date.now();
    await v.page.goto(SITE + "/handson", { waitUntil: "commit" }); await v.sees("Sales this month", "long signed in: the home is there", 20000); const ms = Date.now() - from, times = (await asked("api.system.my_sdks")).length - was; fs.rmSync(`${process.env.OUT}/clock`);
    await v.page.screenshot({ path: `${OUT}/time-long-signed-in-${ms}ms-asked-${times}.png` }); check(times <= 1, "computer: long signed in: a page asks for the plan's parts once", `${times} times, ${ms} ms`);
  });
  // A day on, the keys in the sign-in cookie have stopped (agent queue item 1265; Ray 2027-01-01: "Will tenants get same?").
  if (lasts) await part(size, "back after a day", async (v) => {
    let days = 0; const on = async (ms) => { fs.writeFileSync(`${process.env.OUT}/clock`, String(ms)); await v.page.waitForTimeout(400); }, next = async (ended = false) => { const ahead = ++days * 25 * 36e5; await hub("/__tomorrow", { ahead, ended }); await on(ahead); };
    try {
      await v.open("/login"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "back after a day: signs in");
      await next(); await v.open("/handson"); await v.lands("/handson", "a day later: still signed in"); await v.sees(/R\s?54[,\s]400/, "a day later: and the page has its figures"); await v.looks("a day later");
      await v.open("/handson"); await v.sees(/R\s?54[,\s]400/, "a day later: and the next page too"); check((await asked("api.auth.refresh")).length === 1, `${size}: a day later: one renewal is enough`);
      await next(); await hub("/__set", { down: true }); await v.open("/handson"); await v.lands("/handson", "the server restarts: nobody is signed out"); await hub("/__set", { down: false }); await on(days * 25 * 36e5 + 2e4); await v.open("/handson"); await v.sees(/R\s?54[,\s]400/, "the server is back: and everything goes on");
      await next(true); await v.open("/handson"); await v.lands("/login", "a sign-in that the server ended goes to sign in"); check(!(await v.ctx.cookies()).some((c) => c.name.includes("session-token")), `${size}: and its cookie is gone`);
    } finally { fs.rmSync(`${process.env.OUT}/clock`, { force: true }); await v.page.waitForTimeout(400); }
  });
  await part(size, "an ended sign-in", async (v) => {
    await v.open("/handson/control/fleet"); await v.lands("/login", "signed out: asks to sign in"); await v.signIn("boss@made.example", "right-password"); await v.sees(/code/i, "the platform's people are asked for a code"); await v.looks("two factor code");
    await v.page.fill("#two_factor_code", "000000"); await v.page.getByRole("button", { name: /^sign in/i }).click(); await v.page.waitForTimeout(800); check(await v.page.locator("[role=alert]").count() > 0, `${size}: a wrong code says so`, await v.text());
    await v.page.fill("#two_factor_code", "123456"); await v.page.getByRole("button", { name: /^sign in/i }).click(); await v.lands("/handson/control/fleet", "after an ended sign-in: back to the page they wanted");
  });
  await part(size, "too many tries", async (v) => { await v.open("/login"); for (let i = 0; i < 5; i++) { await v.signIn("ann@made.example", `wrong-${i}`); await v.page.waitForTimeout(500); } await v.signIn("ann@made.example", "right-password"); await v.sees(/too many|try again (later|in)/i, "too many tries: says to wait"); await v.looks("too many tries at sign in"); });
  await part(size, "the platform is away", async (v) => {
    await v.open("/login"); await hub("/__set", { down: true }); await v.signIn("ann@made.example", "right-password"); await v.page.waitForTimeout(1500); check(!/don't match/.test(await v.text()), `${size}: platform away: a right password isn't called wrong`, await v.text()); await v.looks("platform away at sign in");
    await v.open("/register"); await v.fill(); await v.create(); await v.sees("We can't tell if your sign-up went through", "platform away: the sign-up says so"); await v.open("/card?t=good-card"); await v.sees("We can't open this right now", "platform away: the card page says so");
  });
  await part(size, "the card page", async (v) => {
    await v.open("/card?t=good-card"); await v.sees("Nothing is charged", "card: nothing today"); await v.sees(/R 450\/pm · \d+ \w+ \d{4}/, "card: the price and the first day"); await v.looks("card");
    const b = v.page.getByRole("button", { name: "Save my card" }); await hub("/__set", { slow: 500 }); await b.dblclick(); const f = await v.toPayfast("card: goes to PayFast"); check(f?.amount === "0.00" && f?.recurring_amount === "450.00", `${size}: card: what PayFast gets is what the page said`, JSON.stringify(f)); check((await asked("control:coupon_card_checkout")).length === 1, `${size}: card: pressed twice, asked once`); await hub("/__set", { slow: 0 });
    await v.open("/card/done"); await v.sees("Thanks, that's done", "card: thanks"); await v.looks("card done");
    for (const [t, words] of [["ended-card", "Bring your Sticks back"], ["saved-card", "Your card is already saved"], ["closed-card", "This account is closed"], ["nobody", "This link no longer works"], ["", "This link no longer works"]]) { await v.open(`/card?t=${t}`); await v.sees(words, `card ${t || "with no link"}: ${words}`); }
  });
  // Somebody whose plan is no longer paid. What they used meanwhile is out of the first number, and the page doesn't say so (Ray 2026-12-23).
  await part(size, "paying again", async (v) => {
    await v.open("/card?t=again-card"); await v.sees("Bring your Sticks back", "paying again: the page opens");
    await v.sees("Pro, R 450 for a full month. You start with 80 credits today, and 100 every month after.", "paying again: what they get for the price"); await v.looks("paying again");
    check(!/minus|debt|\bowe|(come|taken) off/i.test(await v.text()), `${size}: paying again: nothing sounds like a debt`, await v.text());
    await v.page.getByRole("button", { name: /^Pay R/ }).click(); const f = await v.toPayfast("paying again: goes to PayFast"); check(f?.amount === "450.00" && f?.recurring_amount === "450.00", `${size}: paying again: PayFast gets the price on the page`, JSON.stringify(f));
    await v.open("/card?t=again-year"); await v.sees("Pro, R 450 for a full year. You start with 100 credits today, and 100 every month after.", "paying again: a plan by the year, nothing used");
    await v.open("/card?t=again-uncounted"); await v.sees("Pay R 450", "paying again: opens while credits aren't counted"); check(!/credits/.test(await v.text()), `${size}: paying again: says nothing of credits while they aren't counted`, await v.text());
  });
  if (SHOW && size === "phone") await part(size, "pictures for the owner", async (v) => {
    for (const name of fs.readdirSync(SHOW).filter((n) => n.endsWith(".html"))) { await v.page.setContent(fs.readFileSync(`${SHOW}/${name}`, "utf8")); await v.looks(`shown ${name.slice(0, -5)}`); }
    if (fs.existsSync(`${SHOW}/card.json`)) { await v.open("/card?t=shown"); await v.looks("shown card"); }
  });
  await part(size, "a forgotten password", async (v) => {
    const box = (name) => v.page.locator(`input[name=${name}]`).locator("visible=true"), press = (name) => v.page.getByRole("button", { name }).click();
    const code = () => hub("/__reset_code", { email: "ann@made.example" });
    await v.open("/login"); await v.page.getByRole("link", { name: "Forgot password?" }).click(); await v.lands("/forgot-password", "forgotten password opens"); await v.page.waitForTimeout(500);
    const there = await v.page.locator("input[type=email], input[name=email]").count() > 0 && !/placeholder/i.test(await v.text());
    check(there, `${size}: forgotten password: can be set again`, await v.text()); if (!there) return;
    await v.looks("forgotten password"); await box("email").fill("ann@made.example"); await press("Send me a code"); await v.sees("Check your email", "forgotten password: goes on to the code"); await v.looks("forgotten password code");
    const first = await code(); await box("code").fill(wrongFor(first)); await box("password").fill("New-pass-22"); await press("Save new password"); await v.sees("That code didn't work", "forgotten password: a wrong code says so");
    await press("Send a new code"); await v.sees("Only the newest one works", "forgotten password: a new code can be sent"); await box("code").fill(first); await press("Save new password"); await v.sees("That code didn't work", "forgotten password: the older code no longer works");
    const next = await code(), sent = (await asked("api.user.forgot_password_confirm")).length; await box("password").fill("short"); await box("code").fill(next); await press("Save new password"); await v.page.waitForTimeout(300); check((await asked("api.user.forgot_password_confirm")).length === sent, `${size}: forgotten password: a short new one isn't sent`);
    await box("password").fill("New-pass-22"); await box("code").fill(`${next.slice(0, 3)} ${next.slice(3)}`); await press("Save new password"); await v.sees("Your new password is saved", "forgotten password: a code typed with a space is right"); await v.looks("forgotten password saved");
    await v.page.locator("a.sx-reset-done").click(); await v.lands("/login", "forgotten password: on to the sign-in, not signed in by itself"); await v.signIn("ann@made.example", "right-password"); await v.sees("That email and password don't match.", "forgotten password: the old one no longer works");
    await v.signIn("ann@made.example", "New-pass-22"); await v.lands("/handson", "forgotten password: the new one signs in");
  });
  // The questions of the plan, as in the app: nothing counts before the owner says so, and nothing waits for a suggestion on its way.
  if (setsUp) await part(size, "setting up a business", async (v) => {
    const press = (name) => v.page.getByRole("button", { name, exact: true }).click(), sent = async (cmd) => (await asked(`api.sticks.${cmd}`)).length;
    const card = (name) => v.page.getByRole("article", { name, exact: true }), line = (name) => v.page.locator("button.setup-line", { hasText: name });
    const menu = v.page.locator(size === "phone" ? ".panel-sheet" : "aside").getByRole("link", { name: "Set up this business" }), opensMenu = async () => { if (size === "phone") await v.page.locator(".panel-bar").getByRole("button", { name: "Business" }).click(); };
    await hub("/__set", { setup: {} }); await v.open("/login"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "set up: the owner signs in");
    await v.sees(/Set up this business\s+3 answers to confirm/, "set up: the home says that answers wait"); await v.looks("home of a new business"); await opensMenu(); await menu.first().waitFor(); check(true, `${size}: set up: and the menu has it`); await menu.first().click(); await v.lands("/handson/setup", "set up: the menu opens the page");
    await v.sees("Sunny Shop", "set up: it names the business"); await v.sees("You wrote this in 2024, so count again.", "set up: an answer that may be old stands first"); await v.sees("0 of 4 answered", "set up: a suggestion is no answer"); await v.sees("Suggestion, from your business details", "set up: the record's own answer says where it comes from");
    await v.sees("Suggestion, from your chats with your Sticks", "set up: suggestions come by themselves"); check(await v.page.getByRole("button", { name: "Finish", exact: true }).isDisabled(), `${size}: set up: Finish waits for what is needed`); await v.looks("set up this business");
    check(await sent("confirm_plan_answers") === 0, `${size}: set up: nothing was confirmed by itself`); const raw = await v.page.content(); check(!/may_suggest|"known"/.test(raw), `${size}: set up: what goes to the Sticks server isn't in the page`);
    await card("Headcount").getByRole("button", { name: "Change" }).click(); await v.page.fill("textarea[name=answer]", "  "); await press("Save"); await v.sees("Write your answer first.", "set up: an empty answer isn't sent"); check(await sent("confirm_plan_answers") === 0, `${size}: set up: and the server isn't asked`); await v.looks("set up changing an answer");
    await v.page.fill("textarea[name=answer]", "5 bakers and a driver"); await press("Save"); await v.sees("1 of 4 answered", "set up: a changed answer counts"); check(!(await v.text()).includes("You wrote this in 2024"), `${size}: set up: and no longer waits`);
    await v.page.locator("summary", { hasText: "People" }).click(); await v.sees("Ann Botha, all of it", "set up: ready answers open by their section"); await v.looks("set up ready answers"); await press("These are all right"); await v.page.locator("summary", { hasText: "People" }).waitFor({ state: "detached" }); check(true, `${size}: set up: all of a section at one press`);
    // A suggestion that takes long holds nothing up, and doesn't come over what was typed meanwhile.
    await v.page.locator("summary", { hasText: "For later" }).click(); await card("Growth").getByRole("button", { name: "Leave out" }).click(); await card("Growth").waitFor({ state: "detached" }); check(true, `${size}: set up: a suggestion is left out`);
    await hub("/__set", { ideasTake: 5000, ideas: { vision_statement: { answer: "A made-up idea", from: "idea" }, key_competitors: { answer: "The mill on Main Road", from: "chat" } } }); await v.page.waitForTimeout(600); await press("Suggest answers"); const from = Date.now();
    await line("Vision").click(); await v.page.fill("textarea[name=answer]", "The bakery of every school in town"); await press("Save"); await v.sees("2 of 4 answered", "set up: an answer goes through while suggestions are on their way"); check(Date.now() - from < 4500, `${size}: set up: without waiting for them`, `${Date.now() - from} ms`);
    await v.sees("The mill on Main Road", "set up: and they still come"); check(!(await v.text()).includes("A made-up idea"), `${size}: set up: none of them over the owner's own words`); await v.looks("set up for later");
    await hub("/__set", { ideasTake: 0, ideasLeft: 0 }); await press("Suggest answers"); await v.sees("That's enough suggestions for today.", "set up: a day has an end to them");
    await press("These suggestions are all right"); await v.sees("What you confirmed becomes your plan", "set up: with the last needed answer it can be finished"); await v.looks("set up ready to finish");
    await press("Finish"); await v.sees("Your plan stands. You can change an answer here.", "set up: the plan stands"); check(!(await v.page.getByRole("button", { name: "Finish", exact: true }).count()), `${size}: set up: and Finish is gone`); await v.looks("set up finished");
    await v.page.locator("summary", { hasText: "In your plan" }).click(); await line("Headcount").click(); await v.page.fill("textarea[name=answer]", "6 bakers"); await press("Save"); await v.sees("6 bakers", "set up: an answer of the plan can be changed"); check((await hub("/__state", { key: "setup" })).questions.find((q) => q.key === "headcount").answer === "6 bakers", `${size}: set up: and goes straight into it`);
    await v.open("/handson"); await v.page.waitForTimeout(600); check(!/Set up this business\s+\d/.test(await v.page.locator(".home-team").first().innerText()), `${size}: set up: the home no longer asks`);
    await v.open("/handson/setup"); await v.page.locator("summary", { hasText: "For later" }).click(); await card("Competitors").getByRole("button", { name: "That's right" }).click(); await card("Competitors").waitFor({ state: "detached" });
    await line("Growth").click(); await v.page.fill("textarea[name=answer]", "One more van"); await press("Save"); await v.page.locator("summary", { hasText: "For later" }).waitFor({ state: "detached" }); await v.page.waitForTimeout(600); await opensMenu(); check(!(await menu.count()), `${size}: set up: with every answer there it leaves the menu`);
    await v.ctx.clearCookies(); await v.open("/handson/setup"); await v.lands("/login", "set up: signed out: asks to sign in"); const no = await v.page.evaluate(async () => (await fetch("/handson/setup/suggestions", { method: "POST", headers: { "content-type": "application/json" }, body: "{}", redirect: "manual" })).status); check([0, 307, 401].includes(no), `${size}: set up: signed out, nobody asks for suggestions`, no);
  });
  if (setsUp) await part(size, "setting up a business, for somebody who isn't the owner", async (v) => {
    await hub("/__set", { setup: {} }); await hub("/", { cmd: "api.user.accept_invite", payload: { key: "sunny.made-up-secret", name: "Lerato Moloi", password: "Lerato-pass-1" } });
    await v.open("/login"); await v.signIn("lerato@made.example", "Lerato-pass-1"); await v.lands("/handson", "set up: a member signs in"); await v.page.waitForTimeout(800); check(await v.page.locator("a[href='/handson/setup']").count() === 0, `${size}: set up: a member has none of it on the home or in the menu`);
    await v.open("/handson/setup"); await v.sees("Only the owner of a business sets it up.", "set up: a member who types the address reads why"); check(!/Ann Botha, all of it|4 bakers/.test(await v.page.content()), `${size}: set up: and reads no answer`); const before = (await asked("/internal/plan-suggestions")).length;
    await v.page.evaluate(() => fetch("/handson/setup/suggestions", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" })); check((await asked("/internal/plan-suggestions")).length === before, `${size}: set up: a member uses up no suggestions`);
  });
  if (setsUp) await part(size, "setting up a business, on an older server", async (v) => {
    await v.open("/login"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "set up: signs in at an older server"); await v.page.waitForTimeout(800); check(await v.page.locator("a[href='/handson/setup']").count() === 0, `${size}: set up: nothing of it shows there`);
  });
  await part(size, "the people of a business", async (v) => {
    const press = (name) => v.page.getByRole("button", { name, exact: true }).click(), sent = async (cmd) => (await asked(`api.sticks.${cmd}`)).length;
    await v.open("/login"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "people: the owner signs in");
    if (size === "phone") { await v.page.locator(".panel-bar").getByRole("button", { name: "Business" }).click(); await v.page.getByRole("dialog", { name: "Business" }).getByRole("link", { name: "People" }).click(); } else await v.page.locator("aside").getByRole("link", { name: "People" }).click(); await v.lands("/handson/people", "people: the menu opens the page"); await v.sees("Who can sign in to Sunny", "people: it names the business");
    await v.sees("You, the owner", "people: the owner"); await v.sees("Works with Naledi", "people: a person and their Stick"); await v.sees(/lerato@made\.example\s+Hasn't answered\. The link stops on \d+ \w+\./, "people: who was invited"); await v.looks("people of a business");
    await press("Add a person"); await v.looks("add a person"); await press("Send the link"); await v.sees("Type their email first.", "people: no email, nothing sent"); check(await sent("invite_person") === 0, `${size}: people: and the server isn't asked`);
    await v.page.fill("input[name=email]", "sipho"); await press("Send the link"); await v.sees("That doesn't look like an email address.", "people: a wrong email says so"); await v.page.fill("input[name=email]", "ann@made.example"); await press("Send the link"); await v.sees("Somebody already signs in with this email", "people: a taken email says so");
    await v.page.fill("input[name=email]", "zola@made.example"); await press("Send the link"); await v.sees("The link is on its way to zola@made.example.", "people: a link goes out"); await v.sees(/zola@made\.example\s+Hasn't answered/, "people: and stands under Invited"); check(!(await v.page.locator("input[name=email]").count()), `${size}: people: the form is closed again`);
    await v.page.locator(".people-row", { hasText: "zola@made.example" }).getByRole("button", { name: "Take back" }).click(); await v.sees("The link to zola@made.example no longer works.", "people: an invite is taken back"); check(await v.page.locator(".people-row", { hasText: "zola@made.example" }).count() === 0, `${size}: people: and is gone from the list`);
    await v.page.locator("button.people-row", { hasText: "Sipho Dube" }).click(); await v.sees("Take Sipho Dube off Sunny?", "people: a tap on a person asks first"); await v.sees("Naledi stops working with them. Everything they did stays.", "people: and says what happens"); await v.looks("take a person off");
    await press("Keep Sipho"); check(await sent("take_off_person") === 0, `${size}: people: Keep changes nothing`); await v.page.locator("button.people-row", { hasText: "Sipho Dube" }).click(); await press("Take Sipho off"); await v.sees("Sipho can no longer sign in to Sunny.", "people: taken off"); check(await v.page.locator(".people-row", { hasText: "Sipho Dube" }).count() === 0, `${size}: people: and is gone from the list`);
    await v.ctx.clearCookies(); await v.open("/handson/people"); await v.lands("/login", "people: signed out: asks to sign in");
  });
  await part(size, "people, for somebody who isn't the owner", async (v) => {
    await hub("/", { cmd: "api.user.accept_invite", payload: { key: "sunny.made-up-secret", name: "Lerato Moloi", password: "Lerato-pass-1" } });
    await v.open("/login"); await v.signIn("lerato@made.example", "Lerato-pass-1"); await v.lands("/handson", "a member signs in"); await v.page.waitForTimeout(800); check(await v.page.locator("a[href='/handson/people']").count() === 0, `${size}: a member has no People in the menu`);
    await v.open("/handson/people"); await v.sees("Only the owner of a business manages its people.", "a member who types the address reads why"); check(!/Sipho|ann@made/.test(await v.text()), `${size}: and sees nobody`);
  });
  // The made-up platform has one account of a shop at Sunny: a shop, a driver and a customer get the same answer there.
  if (outsiders) await part(size, "somebody with an account at a business who doesn't work there", async (v) => {
    await v.open("/login"); await v.signIn("corner@made.example", "right-password"); await v.lands("/handson", "a shop signs in");
    await v.sees("Nothing here for this account", "a shop reads that there is nothing here for it"); await v.sees(/These pages are for the people who run Sunny Shop\./, "a shop: whose pages these are"); await v.looks("nothing here for a shop");
    for (const path of ["/handson", "/handson/credits", "/handson/plan", "/handson/people"]) { await v.open(path); await v.page.waitForTimeout(300); const t = await v.text(); check(/Nothing here for this account/.test(t) && !/Search anything|54[,\s]400|Kabelo|credits|R 450/.test(t), `${size}: a shop at ${path}: no menu, no figures, no Sticks`, t); }
    await v.page.locator("main").getByRole("button", { name: "Sign out" }).click(); await v.lands("/", "a shop: Sign out goes to the front page");
  });
  await part(size, "a new person's link", async (v) => {
    const link = "/join?key=sunny.made-up-secret", box = (n) => v.page.locator(`input[name=${n}]`), save = () => v.page.getByRole("button", { name: "Save and sign in" }).click(), sent = async () => (await asked("api.user.accept_invite")).length;
    await v.open(link); await v.sees("Choose your password", "new person: the link opens"); await v.sees("You sign in to Sunny with lerato@made.example and this password.", "new person: it names the business and the email");
    check(await v.page.locator("meta[name=referrer]").getAttribute("content") === "no-referrer", `${size}: new person: the link is told to no other site`);
    await box("name").fill("Lerato Moloi"); await box("password").fill("short"); await save(); await v.page.waitForTimeout(300); check(await sent() === 0, `${size}: new person: a short password isn't sent`);
    await box("password").fill("Lerato-pass-1"); await v.looks("a new person chooses a password"); await hub("/__set", { slow: 500 }); await v.page.getByRole("button", { name: "Save and sign in" }).dblclick(); await v.lands("/handson", "new person: signed in at once");
    await hub("/__set", { slow: 0 }); check(await sent() === 1, `${size}: new person: pressed twice, let in once`);
    await v.ctx.clearCookies(); await v.open(link); await v.sees("This link opens nothing", "new person: the same link a second time opens nothing"); await v.looks("a used link");
    await v.page.locator("a.sx-reset-done").click(); await v.lands("/login", "new person: and it leads to the sign-in"); await v.signIn("lerato@made.example", "Lerato-pass-1"); await v.lands("/handson", "new person: signs in with the chosen password");
    await v.ctx.clearCookies(); await v.open("/join?key=sunny.guessed"); await v.sees("This link opens nothing", "new person: a guessed link opens nothing"); await v.open("/join"); await v.sees("This link opens nothing", "new person: no key opens nothing");
    await hub("/__set", { down: true }); await v.open(link); await v.sees("Something went wrong on our side", "new person: platform away says so");
  });
  await part(size, "a forgotten password, the platform's own people", async (v) => {
    await v.open("/forgot-password"); if (!(await v.page.locator("input[name=email]").count())) return;
    await v.page.fill("input[name=email]", "nobody@made.example"); await v.page.getByRole("button", { name: "Send me a code" }).click(); await v.sees("If that email has an account", "forgotten password: an email nobody has gets the same answer");
    await v.open("/forgot-password"); await v.page.fill("input[name=email]", "boss@made.example"); await v.page.getByRole("button", { name: "Send me a code" }).click(); await v.page.locator("input[name=code]").waitFor();
    await v.page.fill("input[name=code]", await hub("/__reset_code", { email: "boss@made.example" })); await v.page.fill("input[name=password]", "New-pass-22"); await v.page.getByRole("button", { name: "Save new password" }).click(); await v.sees("Your new password is saved", "forgotten password: the platform's people can too");
    await v.open("/login"); await v.signIn("boss@made.example", "New-pass-22"); await v.page.locator("#two_factor_code").waitFor(); check(true, `${size}: forgotten password: and are still asked for their second code`);
    await v.open("/forgot-password"); await v.page.fill("input[name=email]", "ann@made.example"); for (let i = 0; i < 5; i++) await hub("/", { cmd: "api.user.forgot_password", payload: { user: "ann@made.example" } });
    await v.page.getByRole("button", { name: "Send me a code" }).click(); await v.sees("Too many tries. Wait a few minutes", "forgotten password: asked too often says to wait");
    await hub("/__set", { down: true }); await v.page.getByRole("button", { name: "Send me a code" }).click(); await v.sees("Something went wrong on our side", "forgotten password: platform away says so");
  });
  // A button for the Chrome extension only when it opens the extension's own page in the Chrome store, never our code (Ray 2026-12-23).
  await part(size, "get the app", async (v) => {
    const to = (await v.ctx.request.get(SITE + "/download/chrome", { maxRedirects: 0 })).headers().location ?? "", out = to.startsWith("https://chromewebstore.google.com/detail/");
    check(out || to === "/", `${size}: the Chrome link opens the Chrome store, or the front page while it isn't there`, to);
    for (const path of ["/", "/login", "/register", "/funding"]) {
      await v.open(path); await v.page.locator(".getapp > button").click(); await v.page.locator(".getapp-menu [data-download=windows]").waitFor();
      check(await v.page.locator(".getapp-menu [data-download=android]").count() === 1 && (await v.page.locator("[data-download=chrome]").count() > 0) === out, `${size}: Get the app on ${path}: Android, Windows, and Chrome only once it is in the store`, await v.page.locator(".getapp-menu").innerText());
      if (path === "/" || path === "/login") await v.looks(path === "/" ? "get the app front page" : "get the app sign in");
    }
  });
  // A new person's phone or computer warns about a file from outside its own store: the page says so before the download does.
  await part(size, "the download pages", async (v) => {
    // Until its next refresh the site stands on older commits, where this address gave the file at once.
    const old = await v.ctx.request.get(`${SITE}/download/android`, { maxRedirects: 0 });
    if (old.status() === 302 && (old.headers().location ?? "").startsWith("https://github.com/")) return;
    // At phone size it is an Android phone, at computer size a Windows computer: the page tells the one from the other.
    const phone = size === "phone", other = "This one is for your";
    await v.ctx.setExtraHTTPHeaders({ "user-agent": phone ? "Mozilla/5.0 (Linux; Android 15) Chrome/140 Mobile" : "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140" });
    for (const [platform, word, warns] of [["android", "Android", "This file might be harmful"], ["windows", "Windows", "Windows protected your PC"]]) {
      await v.open("/"); await v.page.locator(".getapp > button").click(); await v.page.locator(`.getapp-menu [data-download=${platform}]`).click();
      await v.lands(`/download/${platform}`, `Get the app opens the ${word} page`);
      await v.sees(warns, `the ${word} page names the warning`); await v.sees("Then open Sticks and sign in", `the ${word} page says what comes after`);
      check((await v.text()).includes(other) === (phone !== (platform === "android")), `${size}: the ${word} page says so when it is opened on the wrong device`, await v.text());
      check(await v.page.locator(`[data-download-file=${platform}]`).getAttribute("href") === `/download/${platform}/file`, `${size}: the ${word} button is the file`);
      const file = await v.ctx.request.get(`${SITE}/download/${platform}/file`, { maxRedirects: 0 }), to = file.headers().location ?? "";
      check(file.status() === 302 && to.startsWith("https://github.com/RokctAI/sticks/releases"), `${size}: the ${word} file is the newest release, or the list of them`, `${file.status()} ${to}`);
      const early = await v.ctx.request.get(`${SITE}/download/${platform}/file`, { maxRedirects: 0, headers: { purpose: "prefetch" } });
      check(early.status() === 204, `${size}: ${word}: nothing downloads before somebody presses`, String(early.status()));
      await v.looks(`download ${platform}`);
    }
    check((await v.ctx.request.get(`${SITE}/download/fridge/file`, { maxRedirects: 0 })).status() === 404, `${size}: no download for a device we have no app for`);
  });
  // Ray 2026-12-23: "Can email be protected?" Programs that collect addresses for spam read the pages and the scripts we send.
  // So the address is in neither, and isn't written out here either: only the visitor's browser puts it together.
  // The build brings the app's screens and names them in index.json; a site from before that has no such file.
  const brought = `${process.env.SITE_FOLDER}/public/screens/index.json`;
  if (fs.existsSync(brought)) await part(size, "the app's pictures", async (v) => {
    const { screens } = JSON.parse(fs.readFileSync(brought, "utf8")), asked = [];
    v.page.on("request", (r) => /raw\.githubusercontent|\/screens\//.test(r.url()) && asked.push(r.url()));
    await v.open("/"); for (const img of await v.page.locator(".phone img").all()) await img.scrollIntoViewIfNeeded(); await v.page.waitForTimeout(600);
    const shown = await v.page.locator(".phone img").evaluateAll((all) => all.map((i) => ({ src: i.getAttribute("src"), drawn: i.complete && i.naturalWidth > 0 })));
    check(shown.length >= 6 && shown.every((i) => i.drawn), `${size}: every picture of the app is drawn`, JSON.stringify(shown));
    check(shown.every((i) => { const [, step, print] = /^\/screens\/([a-z-]+)\.svg\?v=([a-f0-9]+)$/.exec(i.src) ?? []; return step && screens[step.replace(/-/g, "_")] === print; }), `${size}: each is the one this build brought, under its own address`, JSON.stringify(shown));
    check(!asked.some((u) => !u.startsWith(SITE)), `${size}: none is asked from GitHub`, asked.join(" "));
    await v.page.locator(".phone").last().scrollIntoViewIfNeeded(); await v.page.waitForTimeout(400); await v.page.screenshot({ path: `${OUT}/app-pictures-${size}.png` });
  });
  await part(size, "the help address", async (v) => {
    const mail = ["help", "usesticks.com"].join("@"), whole = /help(@|%40|&#0*64;|&#x0*40;|&commat;|\\u0040|\\x40)usesticks/i, sent = new Set(), bad = [];
    v.page.on("response", (r) => r.url().startsWith(SITE) && /script/.test(r.headers()["content-type"] ?? "") && sent.add(r.url()));
    const shown = async (where, link) => { const l = v.page.locator(link); await l.waitFor().catch(() => {}); check(await l.count() === 1 && await l.innerText() === mail && await l.getAttribute("href") === `mailto:${mail}` && await l.isVisible(), `${size}: ${where}: the help address, and a tap opens a mail`, await v.text()); };
    await v.open("/"); await shown("the foot of the front page", ".foot a[href^=mailto]"); await v.page.locator(".foot").scrollIntoViewIfNeeded(); await v.page.waitForTimeout(400); await v.page.locator(".foot").screenshot({ path: `${OUT}/help-address-front-page-${size}.png` });
    await v.open("/register"); await v.fill({ email: "ann@made.example" }); await v.create(); await shown("a refused sign-up", ".sx-refused a[href^=mailto]"); await v.looks("help address refused");
    await v.open("/register/paid"); await shown("the page after PayFast", ".sx-help a[href^=mailto]"); await v.looks("help address after payfast");
    for (const path of ["/", "/register", "/register/paid", "/login", "/funding"]) { const html = await (await v.ctx.request.get(SITE + path)).text(); if (whole.test(html)) bad.push(path); for (const m of html.matchAll(/\/_next\/static\/[^"'\\ ]+\.js/g)) sent.add(SITE + m[0]); }
    for (const url of sent) if (whole.test(await (await v.ctx.request.get(url)).text())) bad.push(url);
    check(!bad.length && sent.size > 5, `${size}: the help address isn't in one piece in the pages or the ${sent.size > 5 ? "" : "few "}scripts we send`, bad.join(" ") || String(sent.size));
    const plain = await browser.newContext({ viewport: SIZES[size], javaScriptEnabled: false }), page = await plain.newPage(); await page.goto(SITE + "/"); const foot = await page.locator(".foot").innerText(); await page.locator(".foot").screenshot({ path: `${OUT}/help-address-without-scripts-${size}.png` }); await plain.close();
    check(foot.includes("help at usesticks.com"), `${size}: without scripts the foot says "help at usesticks.com"`, foot);
  });
  // Two routes draw /funding, and Next asked twice when it was asked by the address people see (agent queue item 556).
  for (const lang of ["en", "af"]) await part(size, `the funding filters, ${lang}`, async (v) => {
    if (lang !== "en") await v.ctx.addCookies([{ name: "rk-lang", value: lang, url: SITE }]);
    const p = v.page, cards = p.locator("#tenders .fund-card"), where = `${size}: funding filters, ${lang}`, twice = [];
    p.on("request", (r) => { const u = new URL(r.url()); if (u.searchParams.has("_rsc") && u.pathname === "/funding") twice.push(u.search); });
    const bar = async () => { if (!(await p.locator("#tenders .fund-filter button").isVisible())) await p.locator("label[for=fund-f-tenders]").click(); };
    const after = async (name, button, count, address) => {
      await button.scrollIntoViewIfNeeded(); await p.waitForTimeout(200); twice.length = 0; const far = await p.evaluate(() => scrollY); await button.click();
      await p.waitForFunction((n) => document.querySelectorAll("#tenders .fund-card").length === n, count, { timeout: 8000 }).catch(() => {}); await p.waitForTimeout(500);
      const [n, at, moved] = [await cards.count(), v.at() + new URL(p.url()).hash, Math.abs(await p.evaluate(() => scrollY) - far)];
      check(n === count, `${where}: ${name}: the right cards at the first press`, `${n}, not ${count}`);
      check(at === `/funding${address}#tenders`, `${where}: ${name}: the address people see`, at);
      check(!twice.length, `${where}: ${name}: the page is asked for once`, twice.join(" "));
      check(moved < 200, `${where}: ${name}: the page doesn't jump`, String(moved));
    };
    // The plain page is made while the site is built, with the real list; with anything in the address it has the made-up one.
    await v.open("/funding?tenders=7"); const all = await cards.count(), go = p.locator("#tenders .fund-filter button");
    const limpopo = async () => { await bar(); await p.selectOption("select[name=tenders_place]", "Limpopo"); };
    check(all > 1, `${where}: there is something to filter`, String(all)); await v.open("/funding");
    await limpopo(); await after("Apply", go, 1, "?tenders_place=Limpopo"); await bar(); await after("Apply again", go, 1, "?tenders_place=Limpopo");
    await after("the chip", p.locator("#tenders .fund-pick"), all, "");
    await limpopo(); await after("Apply once more", go, 1, "?tenders_place=Limpopo"); await bar(); await after("Clear", p.locator("#tenders .fund-clear"), all, "");
    await p.goBack(); await p.locator("#tenders .fund-pick").waitFor(); check(await cards.count() === 1 && v.at() === "/funding?tenders_place=Limpopo", `${where}: Back brings the filter back`, v.at());
  });
  await part(size, "from another country", async (v) => { await v.open("/"); await v.sees(/Pro\s+£\s?20/, "a visitor in Britain sees pounds"); await v.open("/register"); await v.fill({ kind: "Personal", plan: "Pro" }); const t = await v.text(); check(/rand|\bZAR\b|R 450/.test(t), `${size}: from another country: says that it is charged in rand`, t); }, "GB");
  await part(size, "a business in another country", async (v) => {
    await v.open("/register"); check(await v.page.inputValue("select[name=country_code]") === "KE", `${size}: a visitor in Kenya finds Kenya picked`); await v.looks("sign up from Kenya");
    await v.fill({ coupon: "FREE30", plan: "Pro" }); await v.create(); await v.sees("Check your email", "a business in Kenya: made, and asked for the code");
    const [sent] = await asked("control:provision_new_tenant"); check(sent?.payload.country === "Kenya" && sent.payload.currency === "KES", `${size}: a business in Kenya is made there, in its own money`, JSON.stringify([sent?.payload.country, sent?.payload.currency]));
    await v.ctx.clearCookies(); await v.open("/register"); await v.page.selectOption("select[name=country_code]", "ZA"); await v.fill({ company: "Musina Shop", email: "musina@made.example", coupon: "FREE30", plan: "Pro" }); await v.create(); await v.sees("Check your email", "another country picked: made too");
    const last = (await asked("control:provision_new_tenant")).at(-1); check(last.payload.country === "South Africa" && last.payload.currency === "ZAR", `${size}: the country that was picked counts, not where the visitor is`, JSON.stringify([last.payload.country, last.payload.currency]));
  }, "KE");
}
// Ray 2026-12-23: "Hide emails everywhere then so all sites have it hidden to bots". A program that collects addresses for
// spam reads the pages and scripts as they are sent, and runs none of them. A person sees the address all the same.
const ADDRESS = /[\w.+%'-]+(?:@|%40|&#0*64;|&#x0*40;|&commat;|\\u0040|\\x40)(?:[a-z\d-]+\.)+[a-z]{2,}(?![\w-])|["'`=]mailto:\w/gi;
// The hint in an empty field, a picture's name, a package: nobody's address.
const nobodys = (a) => /placeholder|(?:user@acme|colleague@company|name@company|(?:you|john|ann)@example)\.com?$|\.(?:png|webp|svg|js|css|pdf)$/i.test(a);
const plain = (text) => [...text.matchAll(ADDRESS)].map((m) => m[0]).filter((a) => !nobodys(a));
await part(SIZE, "a tender's contact", async (v) => {
  const mail = ["bids", "made.example.co.za"].join("@");
  await v.open("/funding/tenders/made-tender-1"); await v.sees(mail, "a tender's page shows who to write to"); await v.looks("a tender");
  const said = await v.page.locator(".fund-facts").innerText(); check(said.split(mail).length === 5, `${SIZE}: the contact, the venue and how to submit all read as the tender has them`, said);
  const sent = await (await v.ctx.request.get(SITE + "/funding/tenders/made-tender-1")).text(); check(!plain(sent).length, `${SIZE}: a tender's page sends no address in one piece`, plain(sent).join(" "));
});
// Ray 2026-12-26: "Give sticks legal docs too". The front page and the sign-up lead to them; the texts are agent_sdk's.
await part(SIZE, "the terms and the privacy policy", async (v) => {
  const ways = (path) => v.page.locator(`a[href="${path}"]`).evaluateAll((all) => all.filter((a) => a.getClientRects().length).length);
  for (const from of ["/", "/funding", "/register"]) { await v.open(from); for (const to of ["/legal/terms", "/legal/privacy"]) check((await ways(to)) > 0, `${SIZE}: ${from} leads to ${to}`); }
  for (const path of ["/legal/terms", "/legal/privacy", "/legal/data-agreement"]) {
    await v.open("/legal"); check((await ways(path)) > 0, `${SIZE}: the Legal page leads to ${path}`);
    const r = await v.open(path); check(r.status() === 200, `${SIZE}: ${path} opens`, r.status());
    const text = await v.text(), raw = await (await fetch(SITE + path)).text();
    check(/Version of \d+ \w+ 20\d\d/.test(text), `${SIZE}: ${path} says which version it is`);
    check(!/\[|\]|\*\*|##|\{\{/.test(text), `${SIZE}: ${path} has no gaps and no marks`, text.match(/.{0,40}(\[|\]|\*\*|##|\{\{).{0,40}/)?.[0]);
    check((await v.page.locator("main h2, article h2").count()) > 5, `${SIZE}: ${path} has headings`);
    check(/help@usesticks\.com/.test(text) && !/help@usesticks\.com/.test(raw), `${SIZE}: ${path} shows our address to people only`);
    await v.looks(path.slice(1).replace("/", " "));
  }
  await v.open("/legal"); await v.looks("legal");
});
// Ray 2026-12-28: the site goes live with its chat built in, and no visitor sees it until he switches it on in the app. The
// made-up platform knows no chat, which a page must take for "off", as it must a platform that is away. chat.mjs has the rest.
await part(SIZE, "the chat stays hidden", async (v) => {
  const told = await v.ctx.request.get(SITE + "/site-chat"), built = told.status() !== 404;
  if (built) check((await told.json()).on === false, `${SIZE}: the site itself says that the chat is off`, await told.text());
  for (const path of ["/", "/funding", "/blog", "/login", "/register", "/forgot-password", "/join", "/legal", "/legal/privacy", "/download/android", "/download/windows"]) {
    // Before its next refresh the site has no download pages: the address gives the file at once, and there is nothing to look at.
    if (((await v.ctx.request.get(SITE + path, { maxRedirects: 0 })).headers().location ?? "").startsWith("https://")) continue;
    // A page asks once whether there is a chat; only after the answer does "no button" mean anything.
    const answer = built ? v.page.waitForResponse((r) => new URL(r.url()).pathname === "/site-chat", { timeout: 4000 }).catch(() => null) : null;
    await v.open(path); await answer; await v.page.waitForTimeout(300);
    const seen = await v.page.locator(".rc-chat, .rc-sheet").or(v.page.getByRole("button", { name: "Ask us" })).count();
    check(!seen, `${SIZE}: no chat is seen on ${path}`, String(seen));
  }
});
if (SIZE === "computer") await part(SIZE, "every link", async (v) => {
  const shown = [], scripts = new Set();
  const seen = new Map(["/", "/login", "/register", "/card", "/card/done", "/credits/paid", "/register/paid", "/funding", "/blog", "/legal", "/link-workspace", "/forgot-password", "/join"].map((p) => [p, "typed"])), todo = [...seen.keys()], bad = [];
  while (todo.length) { const path = todo.shift(); const r = await v.ctx.request.get(SITE + path, { maxRedirects: 0 }); if (r.status() >= 400) { bad.push(`${path} from ${seen.get(path)}: ${r.status()}`); continue; } if (r.status() >= 300 || !(r.headers()["content-type"] ?? "").includes("html")) continue;
    const html = await r.text(); for (const a of plain(html)) shown.push(`${path}: ${a}`); for (const m of html.matchAll(/\/_next\/static\/[^"'\\ ]+\.js/g)) scripts.add(m[0]);
    const ids = new Set([...html.matchAll(/ id="([^"]+)"/g)].map((m) => m[1])); for (const m of html.replace(/<script[\s\S]*?<\/script>/g, "").matchAll(/<a [^>]*href="([^"]*)"/g)) { const h = m[1].replace(/&amp;/g, "&"); if (/^(https?|mailto|tel):/.test(h)) continue; if (h === "" || h === "#") bad.push(`an empty link on ${path}`); else if (h[0] === "#") ids.has(h.slice(1)) || bad.push(`${h} on ${path}`); else { const u = h.split("#")[0] || "/"; if (!seen.has(u) && seen.size < 150) { seen.set(u, path); todo.push(u); } } } }
  for (const path of scripts) for (const a of plain(await (await v.ctx.request.get(SITE + path)).text())) shown.push(`${path}: ${a}`);
  check(!shown.length && scripts.size > 5, `${SIZE}: no page and no script sends an email address in one piece`, shown.join("; "));
  check(!bad.length, `${SIZE}: every link leads somewhere (${seen.size} addresses)`, bad.join("; "));
});
// Last, because the site keeps the prices it has read for a while: an hour on the front page, a minute at the sign-up.
if (SIZE === "computer") await part(SIZE, "a price that changed", async (v) => {
  await hub("/__price", { plan: "Pro (Monthly)", cost: 30 }); let t = "";
  for (const end = Date.now() + 75e3; Date.now() < end && !/Pro · R 540/.test(t); await v.page.waitForTimeout(3000)) { await v.open("/register"); await v.page.getByRole("radio", { name: "Personal" }).click(); t = (await v.text()); }
  check(/Pro · R 540/.test(t), "computer: a price that changed is on the sign-up page within a minute", t);
});
await browser.close();
const count = (w) => results.filter((r) => r.word === w).length;
const stale = SIZE === "computer" ? Object.keys(KNOWN).filter((k) => !results.some((r) => r.name.slice(10).startsWith(k))) : [];
const line = `RESULT ${count("ok")} passed, ${count("known")} known, ${count("FAIL")} failed${count("FIXED") ? `, ${count("FIXED")} known ones pass now: take them off known.json` : ""}${stale.length ? `, ${stale.length} known ones were never checked` : ""}`;
console.log(line);
// Only the nightly run on main insists that known.json is up to date: a change that mends one can't edit it.
process.exit(count("FAIL") || (process.env.STRICT && (count("FIXED") || stale.length)) ? 1 : 0);
