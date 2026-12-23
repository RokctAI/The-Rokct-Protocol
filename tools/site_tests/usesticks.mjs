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
async function visitor(size, country = "ZA") {
  const ctx = await browser.newContext({ viewport: SIZES[size], locale: "en-ZA", timezoneId: country === "GB" ? "Europe/London" : "Africa/Johannesburg", colorScheme: "light", reducedMotion: "reduce", extraHTTPHeaders: { "x-vercel-ip-country": country } });
  const page = await ctx.newPage(); page.setDefaultTimeout(10000);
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
  v.type = async (code) => { await page.locator("#hub-pin-0").waitFor(); for (let i = 0; i < 6; i++) await page.fill(`#hub-pin-${i}`, code[i]); await page.getByRole("button", { name: "Verify email" }).click(); };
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
  for (const kind of ["Business", "Personal"]) for (const [plan, amount] of [["Basic", "180.00"], ["Pro", "450.00"], ["Team", "720.00"], ["Ultra", "1800.00"]]) {
    if (size === "computer" && plan !== "Pro") continue;
    await part(size, `sign up ${kind} ${plan}`, async (v) => {
      await v.open("/register"); await v.fill({ kind, plan }); await v.create();
      const f = await v.toPayfast(`${kind} ${plan}: goes to PayFast`); if (!f) return;
      check(f.amount === "0.00" && f.recurring_amount === amount && f.item_name === `${kind === "Business" ? "Sunny Shop" : "Thandi Nkosi"} - ${plan} (Monthly)`, `${size}: ${kind} ${plan}: nothing today, then R${amount} a month`, JSON.stringify(f));
      const [sent] = await asked("control:provision_new_tenant"); check(sent.payload.profile_type === (kind === "Business" ? "business" : "life"), `${size}: ${kind} ${plan}: the right kind of account`);
    });
  }
  for (const [kind, plan, amount] of [["Business", "Basic", "1800.00"], ["Personal", "Pro", "4050.00"]]) await part(size, `sign up ${kind} ${plan} by the year`, async (v) => {
    await v.open("/register"); await v.fill({ kind, plan: `${plan} (Yearly)` }); await v.looks(`sign up ${kind} by the year`); await v.create();
    const f = await v.toPayfast(`${kind} ${plan} by the year: goes to PayFast`); if (!f) return;
    check(f.amount === "0.00" && f.recurring_amount === amount && f.frequency === "6" && f.item_name.endsWith(` - ${plan} (Yearly)`), `${size}: ${kind} ${plan} by the year: nothing today, then R${amount} a year`, JSON.stringify(f));
    await v.open("/register"); check(await v.page.inputValue("select[name=plan]") === `${plan} (Yearly)`, `${size}: ${kind} ${plan} by the year: back without paying, the year is still picked`);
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
    await hub("/__later", { email: "thandi@made.example" }); await v.page.getByRole("button", { name: "Send a new code" }).click(); await v.sees("New code sent", "a new code can be sent"); await v.sees(/Send again in \d:\d\d/, "and says when the next one can");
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
      ["a name of signs only", { company: "!!!" }, "We can't make a web address from !!!."], ["an unknown coupon", { coupon: "NOPE" }, "We don't know that coupon code."], ["an old coupon", { coupon: "OLD" }, "That coupon has expired."], ["a used-up coupon", { coupon: "USED" }, "That coupon has been used up."],
      ["a coupon for another plan", { coupon: "PROONLY", plan: "Basic" }, "That coupon doesn't work on the plan you picked."]];
    for (const [name, o, words] of tries) { await v.open("/register"); await v.fill(o); await v.create(); if (await v.sees(words, `${name}: says why`)) { const next = await v.page.locator(".sx-refused p").last().innerText(); check(next.length > 10, `${size}: ${name}: says what to do`); check(await v.page.inputValue("input[name=full_name]") === "Thandi Nkosi", `${size}: ${name}: keeps what was typed`); } }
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
    await v.signIn(" Ann@Made.example".trim(), "right-password"); await v.lands("/handson", "the right one opens the panel"); await v.sees("sunny.usesticks.com", "with the business's own address"); await v.looks("signed in");
    await v.open("/login"); await v.lands("/handson", "the sign-in page goes on to the panel"); await v.open("/register"); await v.lands("/handson", "the sign-up page too");
    for (const path of ["/handson/control/fleet", "/handson/control/errors", "/handson/control/feature-switches", "/admin", "/manager"]) { const r = await v.page.goto(SITE + path); check(r.status() === 404 && !/Fleet|Feature switches|Your servers/.test(await v.text()), `${size}: a customer can't open ${path}`, `${r.status()} ${await v.text()}`); }
    await v.open("/handson"); if (size === "phone") await v.page.getByRole("button", { name: "Open menu" }).click(); await v.page.getByRole("button", { name: "Sign out" }).locator("visible=true").first().click(); await v.lands("/", "signing out goes to the front page");
    await v.open("/handson"); await v.lands("/login", "and the panel is closed"); check((await asked("api.user.logout")).length === 1, `${size}: signing out tells the server`);
  });
  await part(size, "a business's home", async (v) => {
    await v.open("/login"); await v.signIn("ann@made.example", "right-password"); await v.lands("/handson", "a business owner's home opens"); await v.sees("Should I send the quote for 120 rolls?", "home: the question that waits longest");
    await v.sees(/R\s?54[,\s]400/, "home: sales this month"); await v.sees(/R\s?12[,\s]650/, "home: what is owed"); await v.sees("1,268", "home: credits used"); await v.looks("home of a business");
    check(!/suppliers|Anthropic|Servers running|Your plans|Paid by customers/.test(await v.page.content()), `${size}: home: a business sees nothing of the platform's`);
    await v.page.getByRole("link", { name: "Answer" }).click(); await v.lands("/handson/answer", "home: Answer opens the question"); await v.looks("answer a Stick");
    await v.page.getByRole("button", { name: "Send the email" }).click(); await v.sees("Your answer is sent", "answered: says that it is sent"); await v.sees("Which photo goes on Saturday's post?", "answered: the next question comes");
    check((await asked("/internal/waiting/answer")).at(-1)?.payload.message === "m-2", `${size}: answered: the answer reached the Stick`);
    await v.page.fill("textarea", "The bread rack"); await v.page.getByRole("button", { name: "Send", exact: true }).click(); await v.sees("Nothing is waiting for your answer", "answered in own words: nothing waits any more");
    check((await asked("/internal/waiting/answer")).at(-1)?.payload.text === "The bread rack", `${size}: answered in own words: the words reached the Stick`);
    await hub("/__set", { engineDown: true }); await v.open("/handson"); await v.sees("We couldn't reach your Sticks", "home: says so when the Sticks can't be reached"); check(/54[,\s]400/.test(await v.text()), `${size}: home: and still shows the other figures`);
  });
  await part(size, "buying credits", async (v) => {
    const packs = [{ product_id: "p-small", credits: 20, web_price_zar: "11.00" }, { product_id: "p-app", credits: 30 }, { product_id: "p-large", credits: 60, web_price_zar: "33.00" }], soon = new Date(Date.now() + 9 * 864e5).toISOString();
    await v.open("/handson/credits"); await v.lands("/login", "credits: signed out: asks to sign in");
    await v.signIn("ann@made.example", "right-password"); await v.lands("/handson/credits", "credits: and goes on to them"); await v.sees("aren't counted right now", "credits: nothing to buy while none are counted");
    await hub("/__set", { credits: { state: "out", balance: 0, percent: 100, renews_at: soon }, packs });
    await v.open("/handson"); await v.sees("You have used all your credits", "home: says that the credits are used up"); await v.sees("2 waiting for you", "home: and that questions wait"); await v.looks("home with no credits left");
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
  await part(size, "the platform's home", async (v) => {
    await v.open("/login"); await v.signIn("boss@made.example", "right-password"); await v.page.fill("#two_factor_code", "123456"); await v.page.getByRole("button", { name: /^sign in/i }).click(); await v.lands("/handson", "the platform's home opens");
    await v.sees("Should I restart the server tonight?", "platform home: the question"); await v.sees("Your suppliers", "platform home: the suppliers"); await v.sees(/1 of 1/, "platform home: servers running"); await v.looks("home of the platform");
    await v.sees("Paid by customers this month", "platform home: what customers paid"); await v.sees("R3,487", "platform home: this month's total"); await v.sees("from 13 payments", "platform home: the number of payments"); check(/Your plans[\s\S]*Your suppliers/.test(await v.text()), `${size}: platform home: the plans stand above the suppliers`); check(await v.page.locator(".home-plans .home-stroke").count() === 1, `${size}: platform home: a line for the months before`);
    const months = Array.from({ length: 8 }, (_, i) => ({ month: new Date(Date.UTC(new Date().getUTCFullYear(), new Date().getUTCMonth() - 7 + i, 1)).toISOString().slice(0, 7), total: 0 }));
    await hub("/__set", { paid: { this_month: [], months } }); await v.open("/handson"); await v.sees("no payments yet", "platform home: a month with nothing says so"); check(/R0\b/.test(await v.text()) && !(await v.page.locator(".home-plans .home-line").count()), `${size}: platform home: R0 and no line`); await v.looks("home of the platform nothing paid");
    await hub("/__set", { paid: { this_month: [{ currency: "ZAR", total: -199, payments: 0 }], months: [...months.slice(0, 6), { ...months[6], total: 199 }, { ...months[7], total: -199 }] } }); await v.open("/handson"); await v.sees("-R199", "platform home: more given back than paid"); await v.looks("home of the platform more given back");
    await hub("/__set", { paid: { this_month: [{ currency: "ZAR", total: 398, payments: 2 }, { currency: "USD", total: 10.99, payments: 1 }], months } }); await v.open("/handson"); await v.sees("and $10.99, from 3 payments", "platform home: other money stands beside the rand");
    await hub("/__set", { paid: null }); await v.open("/handson"); await v.sees("Your suppliers", "platform home: goes on when that can't be read"); check(!/Your plans|R0\b/.test(await v.text()), `${size}: platform home: and shows no R0 for it`);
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
  await part(size, "from another country", async (v) => { await v.open("/"); await v.sees(/Pro\s+£\s?20/, "a visitor in Britain sees pounds"); await v.open("/register"); await v.fill({ kind: "Personal", plan: "Pro" }); const t = await v.text(); check(/rand|\bZAR\b|R 450/.test(t), `${size}: from another country: says that it is charged in rand`, t); }, "GB");
}
if (SIZE === "computer") await part(SIZE, "every link", async (v) => {
  const seen = new Map(["/", "/login", "/register", "/card", "/card/done", "/credits/paid", "/register/paid", "/funding", "/blog", "/link-workspace", "/forgot-password"].map((p) => [p, "typed"])), todo = [...seen.keys()], bad = [];
  while (todo.length) { const path = todo.shift(); const r = await v.ctx.request.get(SITE + path, { maxRedirects: 0 }); if (r.status() >= 400) { bad.push(`${path} from ${seen.get(path)}: ${r.status()}`); continue; } if (r.status() >= 300 || !(r.headers()["content-type"] ?? "").includes("html")) continue;
    const html = await r.text(), ids = new Set([...html.matchAll(/ id="([^"]+)"/g)].map((m) => m[1])); for (const m of html.replace(/<script[\s\S]*?<\/script>/g, "").matchAll(/<a [^>]*href="([^"]*)"/g)) { const h = m[1].replace(/&amp;/g, "&"); if (/^(https?|mailto|tel):/.test(h)) continue; if (h === "" || h === "#") bad.push(`an empty link on ${path}`); else if (h[0] === "#") ids.has(h.slice(1)) || bad.push(`${h} on ${path}`); else { const u = h.split("#")[0] || "/"; if (!seen.has(u) && seen.size < 150) { seen.set(u, path); todo.push(u); } } } }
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
