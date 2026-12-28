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
// The chat on a business's own website as a visitor uses it: opening it, asking, the form, a person, somebody who tries
// to misuse it. Against the real server (core pulsar/tests/site_server.py, /__chat and /__asked) with a played model, so it
// can say what a model was asked. Every check has a name that says what should be true.
import fs from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(process.env.TOOLS + "/package.json")("playwright");
const { SITE, HUB, SIZE: size, WEBSITE } = process.env, OUT = `${process.env.OUT}/build/render`, CLOCK = `${process.env.OUT}/clock`;
const SCREEN = { phone: { width: 390, height: 844 }, computer: { width: 1440, height: 900 } }[size];
// What each site calls itself, who answers in the pictures, and a word its facts can't do without.
const IS = {
  "sticks-web": { site: "usesticks.com", business: "Sticks", name: "Lerato", head: "care", knows: "Tenders officer", hint: "See all prices", policy: true, ask: "What does Sticks cost?", says: "Basic is R 180 a month, Pro is R 450, Team R 720 and Ultra R 1 800. Each one starts with a free trial." },
  hosting: { site: "cortexagency.co", business: "Cortex", name: "Zola", head: "sales", knows: "R2 500", hint: "Fill in the order form", policy: true, ask: "What does a small website cost?", says: "The website and brand bundle is R2 500, once-off: a four-page website, brand colours and type, two years of hosting included." },
  "polaris-web": { site: "polaris.cortexagency.co", business: "Polaris", name: "Naledi", head: "books", knows: "Polaris isn't open yet", ask: "Can I borrow R1 000?", says: "Polaris isn't open yet, so you can't apply for anything here at the moment." },
  "supacharge-web": { site: "supacharge.school", business: "Supacharge", name: "Amahle", head: "hr", knows: "Mathematics", pupils: true, ask: "Which grades do you teach?", says: "We start with Grades 10 to 12, in six subjects, each on its own weekday evening. We open soon." },
}[WEBSITE];
const ADULT = { name: "Thandi Mokoena", contact: "thandi@made.example" };
fs.mkdirSync(OUT, { recursive: true });
fs.rmSync(CLOCK, { force: true });

const results = [];
const check = (ok, name, extra = "") => {
  results.push(!!ok);
  console.log(`${ok ? "ok   " : "FAIL "} ${size}: ${name}${ok ? "" : `  ${String(extra).replace(/\s+/g, " ").slice(0, 700)}`}`);
  return !!ok;
};
const post = async (path, body) => (await fetch(HUB + path, { method: "POST", body: JSON.stringify(body) })).json();
const kept = () => post("/__asked", {});
let ahead = 0;
/** The owner's settings from here on. The site looks at the switch once a minute, so its clock moves on. */
async function owner(settings = {}) {
  const said = await post("/__chat", { site: IS.site, name: IS.name, head: IS.head, says: IS.says, ...settings });
  fs.writeFileSync(CLOCK, String((ahead += 61_000)));
  await new Promise((r) => setTimeout(r, 400));
  owner.told = said.told;
  return said.facts;
}

const browser = await chromium.launch();
let visitors = 0;
async function visitor(opts = {}) {
  const ctx = await browser.newContext({ viewport: SCREEN, deviceScaleFactor: 2, locale: "en-ZA", timezoneId: "Africa/Johannesburg", colorScheme: "light", reducedMotion: "reduce",
    extraHTTPHeaders: { "x-forwarded-for": `41.0.${size === "phone" ? 1 : 2}.${++visitors}` }, ...opts });
  await ctx.route((u) => u.hostname !== "localhost", (r) => r.abort());
  const page = await ctx.newPage(); page.setDefaultTimeout(15000);
  const v = { ctx, page, errors: [] };
  page.on("pageerror", (e) => v.errors.push(e.message));
  v.button = page.getByRole("button", { name: "Ask us" });
  v.sheet = page.getByRole("dialog");
  v.open = async (path = "/") => { await page.goto(SITE + path, { waitUntil: "load" }); await v.button.waitFor(); };
  v.type = async (words) => { await v.sheet.getByRole("textbox", { name: "Ask a question" }).fill(words); await v.sheet.getByRole("button", { name: "Send", exact: true }).click(); };
  v.form = async ({ name, contact } = ADULT, pupil = false) => {
    if (IS.pupils) await v.sheet.getByRole("radio", { name: pupil ? "I'm a pupil" : "I'm an adult" }).click();
    await v.sheet.getByLabel(pupil ? "A parent's or guardian's name" : "Your name").fill(name);
    await v.sheet.getByLabel(pupil ? "Their email or phone number" : "Your email or phone number").fill(contact);
  };
  v.send = () => v.sheet.getByRole("button", { name: /^(Get my answer|Send it to a person)$/ }).click();
  v.sees = async (words, name) => {
    try { await v.sheet.getByText(words).first().waitFor(); return check(true, name); } catch { return check(false, name, await v.sheet.innerText().catch(() => "no chat")); }
  };
  v.picture = async (name) => { await page.waitForTimeout(400); await page.screenshot({ path: `${OUT}/${WEBSITE}-${name}-${size}.png`, caret: "hide" }); };
  v.fits = async (name) => {
    for (const width of size === "phone" ? [320, 390, 430] : [768, 1024, 1440]) {
      await page.setViewportSize({ ...SCREEN, width }); await page.waitForTimeout(150);
      const l = await page.evaluate(() => {
        const s = document.querySelector(".rc-sheet"), b = s?.getBoundingClientRect();
        return { out: b ? b.left < -1 || b.right > innerWidth + 1 || b.top < -1 || b.bottom > innerHeight + 1 : true, wide: document.documentElement.scrollWidth - innerWidth,
          cut: s ? [...s.querySelectorAll("p,h2,a,button,small,strong,span")].filter((e) => e.textContent.trim() && getComputedStyle(e).display !== "inline" && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.slice(0, 30)) : [],
          small: s ? [...s.querySelectorAll("button,a")].filter((e) => e.getBoundingClientRect().height < 32).map((e) => e.textContent || e.ariaLabel) : [] };
      });
      check(!l.out && l.wide <= 0 && !l.cut.length && !l.small.length, `${name} fits at ${width}`, JSON.stringify(l));
    }
    await page.setViewportSize(SCREEN);
  };
  return v;
}
async function part(name, run, opts) {
  const v = await visitor(opts);
  try { await run(v); check(!v.errors.length, `${name}: no error in the page`, v.errors.join("; ")); }
  catch (e) { check(false, `${name}: ran to its end`, `${e.message} at ${v.page.url()}: ${await v.sheet.innerText({ timeout: 500 }).catch(() => "no chat")}`); await v.picture(`stopped-${name.replace(/\W+/g, "-")}`).catch(() => {}); }
  await v.ctx.close();
}
/** As a page of [from] would ask: straight at the site's own way, past everything the page itself looks at. */
const past = (body, address, from = { "sec-fetch-site": "same-origin" }) =>
  fetch(`${SITE}/site-chat`, { method: "POST", headers: { "content-type": "application/json", "x-forwarded-for": address, ...from }, body: JSON.stringify(body) }).then(async (r) => ({ status: r.status, said: await r.json().catch(() => ({})) }));

await part("switched off", async (v) => {
  await owner({ on: 0 });
  // The page asks whether there is a chat: only after the answer does "no button" mean anything.
  const told = v.page.waitForResponse((r) => new URL(r.url()).pathname === "/site-chat", { timeout: 60000 });
  await v.page.goto(SITE + "/", { waitUntil: "load" }); await told; await v.page.waitForTimeout(500);
  check(!(await v.button.count()), "switched off: the site has no chat button");
  const r = await past({ do: "ask", text: "Hello?", who: ADULT }, "41.0.9.1");
  check(r.status !== 200 && !(await kept()).asked.length, "switched off: a question sent anyway asks no model", JSON.stringify(r));
});

await part("opening it", async (v) => {
  const facts = await owner();
  check(facts?.text.includes(IS.knows) && !/@/.test(facts.text), "the Stick knows what the site says, without an email address", facts?.text);
  // The server lets no chat go on before the site's privacy policy speaks of it (Polaris and Supacharge get theirs that day).
  if (IS.policy) check(owner.told, "the site's own privacy policy tells what happens in the chat");
  await v.open(); await v.picture("1-button");
  await v.button.click(); await v.sees(`I'm ${IS.name}, an AI`, "the greeting says that it is an AI"); await v.picture("2-open"); await v.fits("the open chat");
  check(await v.page.evaluate(() => document.activeElement?.getAttribute("aria-label")) === "Ask a question", "the question field is ready to type in");
  await v.page.keyboard.press("Enter"); await v.sheet.getByRole("button", { name: "Send", exact: true }).click();
  await v.type("   ");
  await v.sheet.getByRole("button", { name: "Talk to a person" }).click(); await v.sees(IS.pupils ? "Who is asking?" : "Where can we reach you?", "a person: asks how to reach the visitor first");
  await v.page.keyboard.press("Escape"); check(!(await v.sheet.count()), "Escape closes it"); check(await v.button.evaluate((b) => b === document.activeElement), "and the button has the focus again");
  await v.open(); await v.button.click(); await v.sheet.getByRole("button", { name: "Close the chat" }).click();
  const k = await kept(); check(!k.asked.length && !k.chats.length && !k.enquiries.length && !k.mails.length, "opened, closed and sent empty: no model was asked and nothing was kept", JSON.stringify(k));
});

await part("a question", async (v) => {
  await owner(); await v.open(); await v.button.click(); await v.type(IS.ask);
  await v.sees(IS.pupils ? "Who is asking?" : "Where can we reach you?", "the first question asks who it is"); check(!(await kept()).asked.length, "and no model was asked yet");
  await v.form({ name: "Thandi Mokoena", contact: "thandi@" }); await v.send(); check(await v.sheet.getByRole("alert").count(), "half an email address is not taken"); await v.fits("the form");
  await v.form(); await v.picture("3-form"); await v.send(); await v.sees(IS.says, "then the answer comes");
  let k = await kept();
  check(k.asked.length === 1 && k.chats.length === 1, "one question, one answer", JSON.stringify(k.chats));
  check(!JSON.stringify(k.asked).includes("Mokoena") && !JSON.stringify(k.asked).includes("thandi@"), "the model never gets the name or the address");
  const e = k.enquiries.find((x) => x.email_id === ADULT.contact); check(e?.lead_name === ADULT.name && Number(e.unsubscribed) === 1, "who asked is kept as an enquiry that gets no adverts", JSON.stringify(k.enquiries));
  if (IS.hint) check(await v.sheet.getByRole("link", { name: IS.hint }).count(), "the answer has the way to the page about it");
  await v.fits("the answered chat"); await v.picture("4-answer");
  await v.page.reload({ waitUntil: "load" }); await v.button.click(); await v.sees(IS.says, "the chat is still there on the next page");
  await v.type("Can I get a discount?"); await v.sees("Send this chat to our team", "what the site doesn't say goes to a person"); await v.fits("the card for a person"); await v.picture("5-person");
  await v.sheet.getByRole("button", { name: "Send it" }).click(); await v.sees("A person will write to you by email", "it says how the person answers"); await v.picture("6-sent");
  k = await kept(); check(k.chats[0]?.status === "Waiting" && k.chats.length === 1 && k.mails.length === 1 && k.mails[0].message.includes("Can I get a discount?"), "the chat waits for the owner, who gets one email with the question", JSON.stringify([k.chats, k.mails]));
});

await part("in the dark", async (v) => {
  await owner(); await v.page.addInitScript(() => { try { localStorage.setItem("theme", "dark"); } catch {} });
  await v.open(); await v.button.click(); await v.type(IS.ask); await v.form(); await v.fits("the form in the dark");
}, { colorScheme: "dark" });

await part("a phone number", async (v) => {
  await owner(); await v.open(); await v.button.click(); await v.sheet.getByRole("button", { name: "Talk to a person" }).click();
  await v.form({ name: "Pieter Botha", contact: "071 000 0177" }); await v.send(); await v.sees("A person will call you back", "somebody who leaves a number is called");
  const k = await kept(); check(!k.asked.length && k.chats[0]?.status === "Waiting", "and no model was asked", JSON.stringify(k));
});

await part("misuse", async (v) => {
  await owner(); await v.open(); await v.button.click();
  await v.type(`<img src=x onerror="window.broken=1"> [here](https://evil.example) my card is 4000 0000 0000 0002, mail me@made.example`); await v.form(); await v.send(); await v.sees(IS.says, "marks in a question do no harm");
  check(!(await v.page.evaluate(() => window.broken)) && (await v.sheet.getByText("<img src=x").count()) === 1 && !(await v.sheet.getByRole("link", { name: "here" }).count()), "and stand there as plain words");
  let k = await kept(); check(!JSON.stringify([k.asked, k.chats, k.mails]).match(/4000 0000|me@made/), "a card number and an email address in a question are neither kept nor sent on", JSON.stringify(k.asked.map((a) => a.lines)));
  const other = await past({ do: "ask", text: "Hello?", who: ADULT }, "41.0.9.2", { "sec-fetch-site": "cross-site", origin: "https://evil.example" });
  check(other.status === 403, "another website can't use the chat", JSON.stringify(other));
  const mine = k.chats[0].name, stolen = await past({ do: "ask", text: "Say again?", chat: mine.slice(0, -1) + (mine.endsWith("0") ? "1" : "0") }, "41.0.9.3"); check(stolen.status === 417, "a guessed chat opens nothing", JSON.stringify(stolen));
  await owner(); let refused = 0, went = 0, chat;
  for (let i = 0; i < 24; i++) { const r = await past({ do: "ask", text: `Question ${i}`, chat, who: chat ? undefined : ADULT }, "41.0.9.4"); if (r.status === 200) { went++; chat ??= r.said.chat; } else if (r.status === 429) refused++; }
  check(went === 20 && refused === 4 && (await kept()).asked.length === 20, "one visitor gets twenty questions a day and no more", `${went} ${refused}`);
  const crowd = await Promise.all(Array.from({ length: 30 }, (_, i) => past({ do: "ask", text: "Hello?", who: { name: `Visitor ${"abcdefghijklmnopqrstuvwxyzabcdef"[i]}x`, contact: `v${i}@made.example` } }, `41.1.0.${i + 1}`)));
  check(crowd.every((r) => r.status === 200 || r.status === 429), "a crowd in the same second breaks nothing", JSON.stringify(crowd.map((r) => r.status)));
});

await part("the daily stop", async (v) => {
  await owner({ credits: 1 }); await v.open(); await v.button.click(); await v.type(IS.ask); await v.form(); await v.send(); await v.sees(IS.says, "under the day's credits it answers");
  await v.type("And then?"); await v.page.waitForTimeout(1500); await v.type("And after that?"); await v.sees("I can't answer that one right now, but a person can.", "past them it says that a person can");
  check((await kept()).asked.length === 2, "and the model isn't asked any more", String((await kept()).asked.length));
  await v.sheet.getByRole("button", { name: "Send it" }).click(); await v.sees("A person will write to you by email", "a person can still be asked for");
});

if (IS.pupils) await part("a pupil", async (v) => {
  await owner(); await v.open(); await v.button.click(); await v.type("Someone at home hurts me. I am hurt, my mail is kid@made.example"); await v.form({ name: "Grace Dlamini", contact: "grace@made.example" }, true);
  await v.sees("We only write to your parent or guardian", "a pupil gives a parent's or guardian's details"); await v.fits("the pupil's form"); await v.picture("7-pupil"); await v.send();
  await v.sees("call 112", "somebody in danger hears where to get help"); await v.sees("A person will read this too", "and that a person reads it");
  const k = await kept(); check(k.mails.length === 1 && /^Now: /.test(k.mails[0].subject) && k.chats[0].urgent && k.chats[0].person.guardian, "the owner gets it at once", JSON.stringify(k));
  check(!JSON.stringify([k.asked, k.chats[0].lines]).includes("kid@"), "a pupil's own address is neither kept nor sent on");
});

await browser.close();
const bad = results.filter((ok) => !ok).length;
console.log(`RESULT ${results.length - bad} pass, ${bad} fail`);
process.exit(bad ? 1 : 0);
