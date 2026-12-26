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
// Uses supacharge.school as a visitor, a pupil and a parent do, in a real browser on a phone and on a computer, against the
// real server with a made-up school (school_server.py). While the front page says "Opening soon" only the open pages are
// looked at; asked for as supacharge-web-open the doors are open, and people sign up. Every check has a name that says what
// should be true.
import fs from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(process.env.TOOLS + "/package.json")("playwright");
const { SITE, HUB, SIZE: size } = process.env, OUT = `${process.env.OUT}/build/render`, OPEN = process.env.DOORS === "open";
const SCREEN = { phone: { width: 390, height: 844 }, computer: { width: 1440, height: 900 } }[size];
const PW = "right-password-1", LESSONS = "/handson/all/lms", KID = "lindiwe@example.invalid", MUM = "grace@example.invalid";
fs.mkdirSync(OUT, { recursive: true });

const results = [];
const check = (ok, name, extra = "") => {
  results.push(!!ok);
  console.log(`${ok ? "ok   " : "FAIL "} ${size}: ${name}${ok ? "" : `  ${String(extra).replace(/\s+/g, " ").slice(0, 600)}`}`);
  return !!ok;
};
const mails = async () => (await fetch(HUB + "/__mails")).json();
const codeFor = async (to) => /\b\d{6}\b/.exec((await mails()).filter((m) => String(m.to).includes(to)).at(-1)?.message ?? "")?.[0];
const born = (years) => `${new Date().getFullYear() - years}-01-01`;
const browser = await chromium.launch({ args: ["--lang=en-ZA"], env: { ...process.env, LANGUAGE: "en_ZA", LANG: "en_ZA.UTF-8" } });

async function person() {
  const ctx = await browser.newContext({ viewport: SCREEN, deviceScaleFactor: size === "phone" ? 2 : 1, locale: "en-ZA", timezoneId: "Africa/Johannesburg", colorScheme: "dark", reducedMotion: "reduce" });
  await ctx.addInitScript(() => { try { localStorage.setItem("theme", "dark"); } catch {} });
  const page = await ctx.newPage(); page.setDefaultTimeout(20000);
  const v = { ctx, page, errors: [] };
  page.on("pageerror", (e) => v.errors.push(e.message)); page.on("dialog", (d) => d.accept());
  v.text = () => page.evaluate(() => document.body.innerText.replace(/\u00a0/g, " "));
  // A page that never falls still names what it is still waiting for.
  const busy = new Set();
  page.on("request", (r) => busy.add(r)); for (const end of ["requestfinished", "requestfailed"]) page.on(end, (r) => busy.delete(r));
  v.open = async (path) => {
    try { return (await page.goto(SITE + path, { waitUntil: "networkidle" }))?.status(); }
    catch (e) { throw new Error(`${path} stays busy with ${[...busy].map((r) => `${r.method()} ${r.url()}`).slice(0, 5).join(", ") || "nothing now"}: ${String(e.message).split("\n")[0]}`); }
  };
  v.sees = async (words, name, ms = 15000) => {
    const has = (t) => (words instanceof RegExp ? words.test(t) : t.includes(words));
    const end = Date.now() + ms; let t = "";
    while (Date.now() < end) { t = await v.text().catch(() => ""); if (has(t)) break; await page.waitForTimeout(150); }
    return check(has(t), name, `at ${page.url()}: ${t}`);
  };
  v.lands = async (path, name) => { try { await page.waitForURL((u) => u.pathname === path); return check(true, name); } catch { return check(false, name, `at ${page.url()}: ${await v.text()}`); } };
  v.press = (name) => page.getByRole("button", { name }).first().click();
  // Nothing wider than the screen, no spinner; and a picture.
  v.looks = async (name) => {
    await page.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 600) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 40)); } scrollTo({ top: 0, behavior: "instant" }); await document.fonts.ready; });
    await page.waitForTimeout(1200);
    check(await page.evaluate(() => [...document.querySelectorAll("[data-back-to-top=hidden]")].every((b) => getComputedStyle(b).opacity === "0")), `${name}: no arrow up at the top of the page`);
    // The page names the address it is on; in a picture that reads as on the real site.
    await page.evaluate(() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); while (w.nextNode()) if (w.currentNode.nodeValue.includes("localhost:3000")) w.currentNode.nodeValue = w.currentNode.nodeValue.replaceAll("localhost:3000", "supacharge.school"); });
    await page.screenshot({ path: `${OUT}/${name}-${size}.png`, fullPage: true, caret: "hide" });
    for (const width of size === "phone" ? [320, 390, 430] : [768, 1024, 1440]) {
      await page.setViewportSize({ ...SCREEN, width }); await page.waitForTimeout(150);
      const l = await page.evaluate(() => ({ wide: document.documentElement.scrollWidth - innerWidth, spin: document.querySelectorAll(".animate-spin").length }));
      check(l.wide <= 0 && !l.spin, `${name} fits at ${width}`, JSON.stringify(l));
    }
    await page.setViewportSize(SCREEN);
  };
  v.links = () => page.evaluate(() => [...new Set([...document.querySelectorAll("a[href]")].filter((a) => a.offsetParent).map((a) => a.getAttribute("href")))]);
  // On a phone the menu is behind a button; on a computer it is always there.
  v.menu = async () => { const b = page.getByRole("button", { name: "Toggle menu" }); if (await b.isVisible()) { await b.click(); await page.waitForTimeout(400); } };
  v.logIn = async (email, pw = PW) => { await v.open("/login"); await page.fill("#email", email); await page.fill("#password", pw); await page.click(".sa-card button[type=submit]"); };
  v.register = async ({ who = "pupil", first, email, age, pw = PW }) => {
    await v.open("/register"); if (who === "parent") await page.getByRole("radio", { name: /parent or guardian/i }).click();
    for (const [k, x] of [["first_name", first], ["last_name", "Mokoena"], ["email", email], ["password", pw]]) await page.fill("#" + k, x);
    if (age) await page.fill("#birth_date", born(age)); await page.click(".sa-card button[type=submit]");
  };
  v.code = async (c) => { await page.fill("#verification_code", c); await page.click(".sa-card button[type=submit]"); };
  return v;
}
async function part(name, v, run) {
  try { await run(); check(!v.errors.length, `${name}: no error in the page`, v.errors.join("; ")); }
  catch (e) { check(false, `${name}: ran to its end`, `${e.message} at ${v.page.url()}: ${await v.text().catch(() => "")}`); await v.page.screenshot({ path: `${OUT}/stopped-${name.replace(/\W+/g, "-")}-${size}.png` }).catch(() => {}); }
  v.errors.length = 0;
}

const guest = await person();
await part("the front page", guest, async () => {
  await guest.open("/"); await guest.lands("/landing", "the address opens the front page"); await guest.looks("front-page");
  const text = await guest.text(), links = await guest.links();
  check(!/Trusted by learners|From students, parents and teachers|Shireen/.test(text), "nobody is quoted who never said it");
  for (const link of links.filter((l) => /^(\/landing)?#./.test(l))) check(await guest.page.evaluate((id) => !!document.getElementById(id), link.split("#")[1]), `${link} has its place on the page`);
  if (!OPEN) {
    check(/Opening soon/.test(text), "it says Opening soon", text.slice(0, 300));
    const sold = text.match(/.{0,40}(download|get the app|\bR ?\d|per month|sign up|sign in|log in|create an account|real tutor).{0,40}/i);
    check(!sold, "nothing is sold or promised", sold?.[0]);
    check(!links.some((l) => /register|login|download|partner\/signup/.test(l)), "no way to sign up, log in or pay", links.join(" "));
    for (const [path, to] of [["/register", "/login"], ["/partner/signup", "/landing"]]) { await guest.open(path); check(new URL(guest.page.url()).pathname === to, `${path} is closed`, guest.page.url()); check(!(await guest.links()).some((l) => /register/.test(l)), `and ${to} offers no new account`); }
    await guest.open("/landing");
    check(/Both tutors are AI/.test(text), "it says that the tutors are AI");
  } else check(links.some((l) => /register/.test(l)) && links.some((l) => /login/.test(l)), "people can sign up and log in from it", links.join(" "));
});
await part("the other open pages", guest, async () => {
  for (const path of ["/about", "/team", "/legal"]) {
    check((await guest.open(path)) === 200, `${path} opens`); await guest.looks(path.slice(1));
    for (const link of (await guest.links()).filter((l) => l.startsWith("/landing#"))) { await guest.open(link); check(await guest.page.evaluate((id) => !!document.getElementById(id), link.split("#")[1]), `from ${path}, ${link} finds its place`); }
  }
  check((await guest.open("/no-such-page")) === 404, "an address that isn't there says so");
  await guest.open(LESSONS); check(/\/login/.test(guest.page.url()), "the lessons ask who you are", guest.page.url());
});
if (OPEN) {
  const kid = await person(), mum = await person(), k = kid.page, m = mum.page;
  await part("a pupil of 15 signs up", kid, async () => {
    await kid.open("/register"); await kid.looks("sign-up-pupil"); check((await k.locator("#birth_date").count()) === 1, "a pupil is asked a date of birth");
    await k.getByRole("radio", { name: /parent or guardian/i }).click(); await k.waitForTimeout(200); check((await k.locator("#birth_date").count()) === 0, "a parent isn't");
    await kid.register({ first: "Lindiwe", email: KID, age: 15 }); await kid.sees(/We emailed six numbers to/, "the emailed code is asked for"); await kid.looks("email-code");
    await kid.code("000000"); await kid.sees("Invalid or expired verification code.", "a wrong code is answered"); await kid.code(await codeFor(KID));
    await kid.lands(LESSONS, "the right one signs them in"); await kid.sees("Ask a parent or guardian", "a parent has to say yes first"); await kid.looks("ask-a-parent");
  });
  await part("asking a parent", kid, async () => {
    await k.fill("#parent-email", KID.toUpperCase()); await kid.press("Email them"); await kid.sees("That is your own email address.", "their own address is not taken");
    const before = (await mails()).length; await k.fill("#parent-email", MUM); await kid.press("Email them"); await kid.sees("Now it's their turn", "the parent is emailed");
    check((await mails()).length === before + 1, "once"); await kid.looks("their-turn"); await kid.press("They said yes"); await kid.sees("We don't have their yes yet.", "pressing too early says so");
    for (const path of ["/courses", "/courses/MATHS10", "/me/profile", ""]) { await kid.open(LESSONS + path); await kid.sees("Ask a parent or guardian", `${path || "the home"} stays closed`); }
    await kid.menu(); check((await k.getByRole("button", { name: "Log out" }).filter({ visible: true }).count()) === 1, "and even here they can log out"); await kid.looks("way-out");
  });
  await part("a parent says yes", mum, async () => {
    await mum.open("/partner/accept"); await mum.looks("parent-says-yes");
    const fill = async (code) => { for (const [id, x] of Object.entries({ code, first_name: "Grace", last_name: "Mokoena", email: MUM, password: PW })) await m.fill("#accept-" + id, x); };
    const c = await codeFor(MUM); await fill("111111"); await m.locator(".ps-opt input").check(); await m.click(".ps-submit"); await mum.sees("These six numbers don't work.", "wrong numbers are answered");
    await fill(c.slice(0, 3) + " " + c.slice(3)); await m.click(".ps-submit"); await mum.sees("Lindiwe can open their lessons now.", "the parent's own yes counts"); await mum.looks("parent-done");
  });
  await part("the lessons are open", kid, async () => {
    await kid.open(LESSONS); await kid.sees(/Hey,/, "the pupil's home opens"); await kid.looks("pupil-home");
    await kid.open(LESSONS + "/courses"); await kid.sees("Mathematics 10", "the subject is there"); await kid.looks("subjects");
    await kid.open(LESSONS + "/courses/MATHS10"); await kid.sees("Mathematics 10", "and opens"); await kid.looks("subject");
    for (const path of ["/me/profile", "/me/batches", "/jobs"]) { const status = await kid.open(LESSONS + path); check(status === 200 && !/could not|went wrong|Unauthorized/i.test(await kid.text()), `${path} opens`, (await kid.text()).slice(0, 300)); await kid.looks("pupil" + path.replaceAll("/", "-")); }
    await kid.open(LESSONS + "/me/profile"); check((await k.inputValue("#first_name")) === "Lindiwe", "My Profile shows the pupil"); await k.fill("#location", "Musina"); await kid.press("Save changes"); await kid.sees("Saved", "and saves a change");
    await kid.open(LESSONS + "/me/profile"); check((await k.inputValue("#location")) === "Musina", "which is still there afterwards");
  });
  // Ray 2026-12-23, "Yes, like Netflix": cancel any time, the paid days stay, no money back but for our own fault.
  await part("a plan and cancelling it", mum, async () => {
    await kid.open(LESSONS); await k.getByRole("link", { name: /Your plan/ }).first().click(); await kid.lands(LESSONS + "/plan", "a pupil finds Your plan on the home"); await kid.sees("No plan yet.", "and has none yet");
    await mum.logIn(MUM); await mum.lands(LESSONS + "/children", "a parent logs in"); const paid = await fetch(`${HUB}/__pays?parent=${MUM}&pupil=${KID}`); check(paid.ok, "a month is paid", await paid.text());
    await m.getByRole("link", { name: "Your plan" }).click(); await mum.lands(LESSONS + "/plan", "a parent finds Your plan on their page"); await mum.sees("The next month starts on", "it says when the next month starts");
    await mum.sees("A month already paid isn't refunded", "and the money rule"); await mum.looks("plan-parent");
    await mum.press("Cancel this plan"); await mum.sees("and the Library stays open for good.", "cancelling says what happens"); await mum.looks("plan-cancel-question");
    await mum.press("Keep the plan"); await mum.sees("The next month starts on", "keeping it changes nothing"); await mum.press("Cancel this plan"); await mum.press("Yes, cancel it");
    await mum.sees("Cancelled. Nothing more is taken", "a cancel is done at once"); await mum.looks("plan-cancelled"); await mum.press("Carry on with this plan"); await mum.sees("The next month starts on", "and can be taken back");
    await kid.open(LESSONS + "/plan"); await kid.sees("Grace pays for your plan", "the pupil reads who pays"); check((await k.getByRole("button", { name: /cancel/i }).count()) === 0, "and has nothing to cancel"); await kid.looks("plan-pupil");
    await kid.open(LESSONS + "/payments"); await kid.sees("The payments can't be shown.", "the payments are closed to a pupil"); await mum.open(LESSONS + "/payments"); await mum.sees("The payments can't be shown.", "and to a parent");
  });
  await part("the owner gives a payment back", guest, async () => {
    await guest.logIn("owner@acme.io", "a-long-secret-1"); await guest.lands(LESSONS, "the owner logs in"); await guest.page.getByRole("link", { name: /Payments/ }).first().click();
    await guest.lands(LESSONS + "/payments", "and finds Payments"); await guest.page.fill("#payment-search", MUM); await guest.press("Find"); await guest.sees("Grace Mokoena", "the parent is found"); await guest.looks("payments");
    await guest.press("Give this back"); check(await guest.page.getByRole("button", { name: /^Give back R/ }).isDisabled(), "nothing goes back without a reason"); await guest.page.getByLabel("We charged twice").check(); await guest.looks("payments-question");
    await guest.page.getByRole("button", { name: /^Give back R/ }).click(); await guest.sees("went back on", "the payment is given back"); check((await guest.page.getByRole("button", { name: "Give this back" }).count()) === 0, "and only once"); await guest.looks("payments-given-back");
    await guest.menu(); await guest.press("Log out"); await guest.lands("/login", "the owner logs out");
    await mum.open(LESSONS + "/plan"); check(!/The next month starts on/.test(await mum.text()), "and nothing more is taken from the parent", await mum.text());
  });
  // Ray 2026-12-26, "Yes, email me": a pupil asks for a person in a lesson's chat, or writes about danger.
  await part("a pupil asks for help in a lesson", guest, async () => {
    const HELP = LESSONS + "/help", before = (await mails()).length; await fetch(HUB + "/__help"); const sent = (await mails()).slice(before);
    check(sent.length === 2 && sent.every((m) => String(m.to) === "owner@acme.io"), "the owner alone gets one email for each pupil", JSON.stringify(sent.map((m) => [m.to, m.subject])));
    check(!/Thabo|thabo|uncle|Zoe|real person/.test(JSON.stringify(sent)), "and none says who it is or what they wrote");
    const post = await guest.ctx.newPage(); for (const [n, m] of sent.entries()) { await post.setContent(m.message); await post.screenshot({ path: `${OUT}/help-email-${n + 1}-${size}.png`, fullPage: true }); } await post.close();
    await kid.open(HELP); await kid.sees("This can't be shown.", "a pupil can't open the page"); check(!/uncle/.test(await kid.text()), "and reads nothing of it");
    await guest.logIn("owner@acme.io", "a-long-secret-1"); await guest.lands(LESSONS, "the owner logs in"); await guest.open(HELP);
    await guest.sees("Thabo Mokoena", "and reads who it is"); await guest.sees("my uncle hits me", "and what they wrote"); await guest.sees("10111", "and whom to call"); await guest.looks("help");
    await guest.press("I've seen to it"); await guest.sees("Seen to", "and marks it as seen to"); await guest.looks("help-seen-to");
    await guest.open(LESSONS); await guest.menu(); await guest.press("Log out"); await guest.lands("/login", "the owner logs out");
  });
  await part("the parent's page", mum, async () => {
    await mum.open(LESSONS + "/children"); await mum.sees("Lindiwe", "and sees the pupil"); await mum.sees(/sessions this week/, "and their week"); await mum.looks("parents-page");
    await mum.press("Take back my yes"); await m.getByText("Lindiwe Mokoena").waitFor({ state: "detached" }); await kid.open(LESSONS); await kid.sees("Ask a parent or guardian", "taking the yes back closes the lessons");
    await kid.sees("Nothing is lost", "and the pupil reads why, and that nothing is lost"); await kid.looks("closed-after-unlink");
  });
  await part("no other way in", guest, async () => {
    await guest.register({ first: "Some", email: KID, age: 15 }); await guest.sees(/already exists/i, "a used email is said to be used");
    await guest.register({ first: "Some", email: "short@example.invalid", age: 15, pw: "short" }); await guest.sees("Use at least 8 characters", "a short password is answered");
    await guest.logIn(KID, "wrong-password"); await guest.sees(/invalid|wrong|not right|incorrect/i, "a wrong password is answered"); await guest.looks("log-in");
  });
  await part("a forgotten password", guest, async () => {
    await guest.open("/login"); const link = guest.page.getByRole("link", { name: /forgot/i }); check((await link.count()) > 0, "the log-in has Forgot password?");
    await guest.open("/forgot-password"); await guest.looks("forgot-password"); await guest.page.locator("input[type=email], input[name=email]").first().fill(KID); await guest.page.locator("form button[type=submit]").first().click();
    await guest.page.waitForTimeout(2000); const c = await codeFor(KID); check(c, "a code is emailed"); await guest.looks("forgot-password-code");
  });
  // Ray 2026-12-23: one plan; a holiday and a single lesson are tickets, and only what can be bought today is offered.
  await part("the plan and the tickets", guest, async () => {
    // Opening day: the plan, and the lesson ticket at R99 (Ray: "R99 a lesson"). The holiday ticket waits for its holiday's dates.
    await guest.open("/landing"); const prices = guest.page.locator("#pricing"); const before = await prices.innerText();
    for (const [words, what] of [[/One clear plan\./i, "one plan"], [/Lesson ticket/i, "the lesson ticket"], [/R\s?99\b/, "its price, R99"]]) check(words.test(before), `opening day's prices have ${what}`);
    check(!/Holiday/i.test(before), "no ticket is offered that nobody can buy", before.match(/.{0,40}Holiday.{0,40}/i)?.[0]); await guest.looks("prices-opening-day");
    await fetch(HUB + "/__tickets"); await guest.open("/landing");
    for (const words of ["Or buy a ticket.", "Holiday ticket", "Lesson ticket", "in your Library forever", "A ticket isn't refunded."]) check((await prices.innerText()).includes(words) || (await prices.innerText()).toLowerCase().includes(words.toLowerCase()), `the prices say "${words}"`);
    check(!/most popular/i.test(await prices.innerText()), "and call nothing most popular");
    const cards = await prices.evaluate((el) => [...el.querySelectorAll('[data-card^="plan:"]')].map((c) => Math.min(...[...c.querySelectorAll(".rounded-3xl")].map((f) => f.clientHeight)))); check(cards.length === 3 && cards.every((h) => h > 250), "every card shows all that is on it", JSON.stringify(cards));
    await guest.looks("prices-with-tickets");
  });
  await part("somebody of 18", guest, async () => {
    const e = "sipho@example.invalid"; await guest.ctx.clearCookies(); await guest.register({ first: "Sipho", email: e, age: 19 }); await guest.sees(/We emailed six numbers to/, "gets the code too"); await guest.code(await codeFor(e));
    await guest.lands(LESSONS, "and is in"); await guest.sees(/Hey,/, "with nobody to ask");
    // Ray 2026-12-23: from every screen everybody finds the way out.
    for (const path of ["", "/courses", "/courses/MATHS10", "/me/profile", "/me/batches", "/jobs", "/children", "/plan"]) { await guest.open(LESSONS + path); await guest.menu(); check((await guest.page.getByRole("button", { name: "Log out" }).filter({ visible: true }).count()) === 1, `Log out is on ${path || "the home"}`); }
    await guest.press("Log out"); await guest.lands("/login", "logging out leads to the log-in"); await guest.open(LESSONS); check(/\/login/.test(guest.page.url()), "and the lessons are closed again", guest.page.url());
  });
}
await browser.close();
const bad = results.filter((ok) => !ok).length;
console.log(`RESULT ${results.length - bad} pass, ${bad} fail`);
process.exitCode = bad ? 1 : 0;
