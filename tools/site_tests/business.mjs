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
// usesticks.com as a business uses it to do its own work by hand: customers, quotes, invoices, products and tasks, on a
// phone and on a computer, against the real server with two made-up businesses (core pulsar/tests/site_server.py). Every
// check has a name that says what should be true.
import fs from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(process.env.TOOLS + "/package.json")("playwright");
const { SITE, HUB, SIZE: size } = process.env, OUT = `${process.env.OUT}/build/render`;
const SCREEN = { phone: { width: 390, height: 844 }, computer: { width: 1440, height: 900 } }[size];
const PW = "Made-up-pass1", THANDI = "thandi@sunny.example", ANNA = "anna@bluedoor.example";
fs.mkdirSync(OUT, { recursive: true });

const results = [];
const check = (ok, name, extra = "") => {
  results.push(!!ok);
  console.log(`${ok ? "ok   " : "FAIL "} ${size}: ${name}${ok ? "" : `  ${String(extra).replace(/\s+/g, " ").slice(0, 600)}`}`);
  return !!ok;
};
const mails = async () => (await fetch(HUB + "/__mails")).json();
const browser = await chromium.launch({ args: ["--lang=en-ZA"], env: { ...process.env, LANGUAGE: "en_ZA", LANG: "en_ZA.UTF-8" } });

async function person(opts = {}) {
  const ctx = await browser.newContext({ viewport: SCREEN, deviceScaleFactor: size === "phone" ? 3 : 2, locale: "en-ZA", timezoneId: "Africa/Johannesburg", colorScheme: "dark", acceptDownloads: true, ...opts });
  await ctx.addInitScript(() => { try { localStorage.setItem("theme", "dark"); } catch {} });
  const page = await ctx.newPage(); page.setDefaultTimeout(20000);
  const v = { ctx, page, errors: [] };
  page.on("pageerror", (e) => v.errors.push(e.message));
  v.text = () => page.evaluate(() => document.querySelector("main")?.innerText.replace(/\u00a0/g, " ") ?? document.body.innerText);
  v.open = async (path) => { const r = await page.goto(SITE + path, { waitUntil: "networkidle" }); return r?.status(); };
  v.sees = async (words, name, ms = 15000) => {
    const has = (t) => (words instanceof RegExp ? words.test(t) : t.includes(words));
    const end = Date.now() + ms; let t = "";
    while (Date.now() < end) { t = await v.text().catch(() => ""); if (has(t)) break; await page.waitForTimeout(150); }
    return check(has(t), name, `at ${page.url()}: ${t}`);
  };
  v.at = async (path, name) => { try { await page.waitForURL((u) => (path instanceof RegExp ? path.test(decodeURIComponent(u.pathname)) : u.pathname === path), { timeout: 25000 }); return check(true, name); } catch { return check(false, name, `at ${page.url()}: ${await v.text()}`); } };
  v.press = (name) => page.getByRole("button", { name, exact: true }).click();
  v.picture = async (name, whole = true) => {
    await page.mouse.move(0, 0); await page.evaluate(() => { scrollTo(0, 0); return document.fonts.ready; }); await page.waitForTimeout(350);
    await page.screenshot({ path: `${OUT}/${name}-${size}.png`, fullPage: whole, caret: "hide" });
  };
  // Nothing wider than the screen, nothing cut, no spinner, and nothing too small to press on a phone.
  v.looks = async (name) => {
    await v.picture(name);
    for (const width of size === "phone" ? [320, 390, 430] : [768, 1024, 1440, 1920]) {
      await page.setViewportSize({ ...SCREEN, width }); await page.waitForTimeout(150);
      const l = await page.evaluate(() => ({
        wide: document.documentElement.scrollWidth - innerWidth,
        cut: [...document.querySelectorAll("main :is(h1,h2,p,a,button,dt,dd,label,output,strong)")].filter((e) => { const s = getComputedStyle(e); return e.textContent.trim() && s.display !== "inline" && s.textOverflow !== "ellipsis" && e.scrollWidth > e.clientWidth + 1 && !e.closest(".work-tabs"); }).map((e) => e.textContent.slice(0, 40)),
        spin: document.querySelectorAll(".animate-spin").length,
      }));
      check(l.wide <= 0 && !l.cut.length && !l.spin, `${name} fits at ${width}`, JSON.stringify(l));
    }
    await page.setViewportSize(SCREEN);
  };
  v.signIn = async (email) => {
    await v.open("/login");
    await page.fill("input[name=email]", email); await page.fill("input[name=password]", PW);
    await page.getByRole("button", { name: "Sign in" }).click();
    return v.at("/handson", `${email.split("@")[0]} signs in and lands on their home`);
  };
  return v;
}
async function part(name, v, run) {
  try { await run(); check(!v.errors.length, `${name}: no error in the page`, v.errors.join("; ")); }
  catch (e) { check(false, `${name}: ran to its end`, `${e.message} at ${v.page.url()}: ${await v.text().catch(() => "")}`); await v.picture(`stopped-${name.replace(/\W+/g, "-")}`).catch(() => {}); }
  v.errors.length = 0;
}
const day = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);

const t = await person(), p = t.page;
let quote = "", invoice = "";
if (await t.signIn(THANDI)) {
  await part("home", t, async () => {
    if (size === "phone") await p.getByRole("button", { name: "Open menu" }).click();
    for (const label of ["Customers", "Quotes", "Invoices", "Products", "Tasks"]) check(await p.getByRole("link", { name: label, exact: true }).locator("visible=true").first().isVisible(), `the menu has ${label}`);
    await t.picture("menu", false);
    if (size === "phone") await p.getByRole("button", { name: "Close menu" }).click();
    await t.sees(/Good (morning|afternoon|evening)/, "the home greets"); if (size === "computer") { const foot = await p.locator("aside").innerText(); check(/Sunny Bakery/.test(foot), "the menu's foot names the business", foot); } if (size === "computer") { await p.getByRole("button", { name: "New", exact: true }).click(); await t.sees("New quote", "New starts work done by hand"); await p.keyboard.press("Escape"); } await t.sees("Owed to you", "and shows what customers owe");
    await t.looks("home");
  });
  await part("lists", t, async () => {
    for (const [path, title, words] of [["customers", "Customers", "Green Gate Guesthouse"], ["quotes", "Quotes", "Musina Primary School"], ["invoices", "Invoices", "Riverside Coffee"], ["products", "Products", "Chocolate cake"], ["tasks", "Tasks", "Order flour for January"]]) {
      await t.open(`/handson/${path}`); await t.sees(words, `the ${path} are there`);
      check((await p.locator("h1").innerText()) === title, `${path} has its heading`);
      await t.looks(path);
    }
    await t.open("/handson/invoices"); await p.getByRole("link", { name: "Late", exact: true }).click();
    await p.waitForURL(/show=late/); await t.sees("Musina Primary School", "late invoices show the school's");
    check(!/Lerato/.test(await t.text()), "and not one that is paid");
    await t.open("/handson/customers"); await p.fill("input[name=search]", "lerato"); await p.keyboard.press("Enter");
    await p.waitForURL(/search=lerato/); await t.sees("Lerato Mokoena", "a search finds a customer"); check(!/Green Gate/.test(await t.text()), "and only that one");
  });
  await part("a new customer", t, async () => {
    await t.open("/handson/customers/new"); await p.fill("#title", "Baobab Lodge"); await p.fill("#email", "not an address");
    await t.press("Save"); check(p.url().endsWith("/new"), "a wrong email address is not taken");
    await p.fill("#email", "front@baobab.example"); await p.fill("#phone", "072 000 0111"); await t.looks("new-customer"); await t.press("Save");
    await t.at(/^\/handson\/customers\/Baobab Lodge$/, "the customer is saved and opens"); await t.sees("front@baobab.example", "with their email address");
    await p.getByRole("link", { name: "Change", exact: true }).click(); await t.at(/edit$/, "Change opens the form"); await p.fill("#phone", "072 000 0222"); await t.press("Save");
    await t.sees("072 000 0222", "a changed phone number is kept");
  });
  await part("a quote", t, async () => {
    await p.getByRole("link", { name: "New quote" }).click(); await t.at("/handson/quotes/new", "New quote opens from the customer");
    check((await p.getByRole("combobox", { name: "Customer" }).inputValue()) === "Baobab Lodge", "with their name filled in");
    const what = () => p.getByRole("combobox", { name: "What for" });
    await what().first().fill("bread"); await p.getByRole("option", { name: /Bread rolls/ }).click();
    check((await p.locator("#price-0").inputValue()) === "9", "a product brings its price", await p.locator("#price-0").inputValue());
    await p.fill("#qty-0", "120"); await t.press("Add a line"); await what().nth(1).fill("Delivery"); await p.fill("#price-1", "150,50"); await p.keyboard.press("Tab");
    await t.sees("R1,230.50", "it adds up while typing"); await p.fill("#note", "Baked the same morning."); await t.looks("new-quote"); await t.press("Save as a draft");
    await t.at(/^\/handson\/quotes\/SAL-QTN/, "the quote is saved and opens"); quote = decodeURIComponent(new URL(p.url()).pathname.split("/").pop());
    await t.sees("Draft", "as a draft"); await t.sees("R1,230.50", "with the same total from the server"); await t.looks("quote-draft");
    await t.press("Send"); await t.picture("quote-send"); check((await p.inputValue("#send-to")) === "front@baobab.example", "Send knows the address"); await t.press("Send it now");
    await t.sees("Sent to front@baobab.example.", "it is sent", 60000);
    const mail = (await mails()).at(-1);
    check(mail?.to?.[0] === "front@baobab.example" && mail.from === "Sunny Bakery" && mail.answers_to === THANDI && mail.files?.[0]?.[0] === `${quote}.pdf` && mail.files[0][1] > 5000, "the customer gets a PDF from Sunny Bakery, and answers to its owner", JSON.stringify(mail));
    await t.sees("Waiting", "and it waits for an answer"); await t.looks("quote-sent");
  });
  await part("the invoice of a quote", t, async () => {
    await t.press("Make the invoice"); await t.at(/^\/handson\/invoices\/SINV/, "the quote becomes an invoice"); invoice = decodeURIComponent(new URL(p.url()).pathname.split("/").pop());
    await t.sees("Delivery", "with the quote's lines"); await p.getByRole("link", { name: "Change", exact: true }).click(); await t.at(/edit$/, "a draft can be changed");
    await p.fill("#qty-0", "100"); await t.press("Save"); await t.sees("R1,050.50", "and the change is kept");
    await t.press("Confirm without sending"); await t.press("Confirm"); await t.sees("Unpaid", "confirmed, it waits for its money");
    check(!(await p.getByRole("link", { name: "Change", exact: true }).count()), "and can't be changed any more");
    await t.press("Mark as paid"); await p.fill("#paid-amount", "5000"); await t.press("Save the payment"); await t.sees("more than what is still owed", "more than is owed is refused");
    await p.fill("#paid-amount", "500"); check(!/more than what is still owed/.test(await t.text()), "and the warning goes when another amount is typed"); await t.picture("invoice-paid-form"); await t.press("Save the payment"); await t.sees("Part paid", "a part can be paid"); await t.sees("R550.50", "and the rest is still owed"); await t.looks("invoice-part-paid");
    await t.press("Mark as paid"); await p.getByText("Cash", { exact: true }).click(); await t.press("Save the payment"); await t.sees(/\bPaid\b/, "then all of it");
    const got = p.waitForEvent("download", { timeout: 60000 }); await t.press("Download"); const file = await got;
    check(file.suggestedFilename() === `${invoice}.pdf` && fs.readFileSync(await file.path()).subarray(0, 5).toString() === "%PDF-", "the invoice downloads as a PDF", file.suggestedFilename());
    await t.open(`/handson/quotes/${encodeURIComponent(quote)}`); await t.sees(/Accepted|Waiting/, "the quote is still there");
  });
  await part("an invoice for somebody new", t, async () => {
    await t.open("/handson/invoices/new"); await t.press("Save as a draft"); await t.sees("Choose a customer first.", "an empty invoice says what is missing");
    await p.getByRole("combobox", { name: "Customer" }).fill("Zanele Dube"); await p.getByRole("option", { name: /new customer/ }).click();
    await p.getByRole("combobox", { name: "What for" }).fill("Cupcakes"); await p.fill("#qty-0", "24"); await p.fill("#price-0", "12.5"); await p.keyboard.press("Tab"); await t.press("Save as a draft");
    await t.at(/^\/handson\/invoices\/SINV/, "an invoice for a new name is saved"); await t.sees("Zanele Dube", "and the customer with it"); await t.sees("R300.00", "with its total");
    await t.press("Send"); await p.fill("#send-to", "zanele@made.example"); await t.press("Send it now"); await t.sees("Sent to zanele@made.example.", "an address typed while sending is used", 60000);
    await t.open("/handson/customers/Zanele%20Dube"); await t.sees("zanele@made.example", "and kept with the customer"); await t.looks("customer");
    await t.open("/handson/invoices/new"); await p.getByRole("combobox", { name: "Customer" }).fill("Gone Again"); await p.getByRole("option", { name: /new customer/ }).click(); await p.getByRole("combobox", { name: "What for" }).fill("Tart"); await p.fill("#price-0", "80"); await t.press("Save as a draft");
    await t.at(/^\/handson\/invoices\/SINV/, "a mistake can be made"); await t.press("Remove"); await p.locator(".work-ask").getByRole("button", { name: "Remove" }).click(); await t.at("/handson/invoices", "and a draft can be removed"); await t.sees("Removed.", "it says so");
  });
  await part("products", t, async () => {
    await t.open("/handson/products/new"); await p.fill("#title", "Rusks"); await p.fill("#price", "45"); await t.press("Save"); await t.sees("R45.00", "a product is saved with its price");
    await p.getByRole("link", { name: "Change", exact: true }).click(); await p.fill("#price", "49,90"); await t.press("Save"); await t.sees("R49.90", "and its price can change");
    await t.open("/handson/products/Bread%20rolls"); await t.press("Remove"); await p.locator(".work-ask").getByRole("button", { name: "Remove" }).click(); await t.at("/handson/products", "a product that was sold can be taken off the list"); check(!/Bread rolls/.test(await t.text()), "and is gone from it");
    await t.open(`/handson/invoices/${encodeURIComponent(invoice)}`); await t.sees("Bread rolls", "while the invoice keeps it");
  });
  await part("tasks", t, async () => {
    await t.open("/handson/tasks"); await p.fill("#new-task", "Buy boxes for the cakes"); await p.fill("#new-due", day(1)); await t.press("Add task"); await t.sees("Buy boxes for the cakes", "a task is added");
    await p.getByRole("checkbox", { name: "Done: Think of a cake for Heritage Day" }).click(); await t.sees("Done (2)", "a task is ticked off"); await p.reload({ waitUntil: "networkidle" }); await t.sees("Done (2)", "and stays so");
    await p.getByRole("link", { name: /Buy boxes/ }).click(); await t.at(/^\/handson\/tasks\/web-/, "a task opens"); await p.fill("#note", "The white ones"); await p.getByText("Important", { exact: true }).click(); await t.looks("task"); await t.press("Save"); await t.at("/handson/tasks", "a change is saved");
    await p.getByRole("link", { name: /Buy boxes/ }).click(); await p.waitForSelector("#note"); check((await p.inputValue("#note")) === "The white ones" && (await p.isChecked("input[value=High]")), "with its note and how important it is");
    await t.press("Remove"); await t.press("Yes, remove it for good"); await t.at("/handson/tasks", "a task is removed"); check(!/Buy boxes/.test(await t.text()), "and gone");
  });
  await part("your business and VAT", t, async () => {
    await t.open("/handson/quotes/new"); await p.getByRole("combobox", { name: "Customer" }).fill("Baobab"); await p.getByRole("option", { name: /Baobab Lodge/ }).click();
    await p.getByRole("combobox", { name: "What for" }).fill("Wedding cake"); await p.fill("#price-0", "2000"); await p.keyboard.press("Tab"); await t.press("Save as a draft");
    await t.at(/^\/handson\/quotes\/SAL-QTN/, "a quote without VAT is written"); const old = new URL(p.url()).pathname; await t.sees("There is no VAT on this.", "and says so"); await t.looks("quote-no-vat");
    await p.getByRole("link", { name: "Registered for VAT? Add your number" }).click(); await t.at("/handson/business", "from there the owner finds Your business"); await t.sees("none yet", "which has no VAT number yet");
    if (size === "phone") await p.getByRole("button", { name: "Open menu" }).click();
    check(await p.getByRole("link", { name: "Your business", exact: true }).locator("visible=true").first().isVisible(), "the menu has Your business"); await t.picture("menu-business", false);
    if (size === "phone") await p.getByRole("button", { name: "Close menu" }).click();
    await t.press("Save the number"); await t.sees("Type your VAT number first.", "an empty number says what is missing");
    await p.fill("#vat-number", "1234567890"); await t.press("Save the number"); await t.sees("10 digits and starts with 4", "a number that can't be one is refused"); await t.looks("business-refused");
    await p.fill("#vat-number", "4123 456 789"); check(!/starts with 4\./.test(await t.text()), "and the warning goes when another is typed"); await t.picture("business-typing"); await t.press("Save the number");
    await t.sees("have VAT on them from now on", "a right one is saved"); await t.sees("4123456789", "and shown"); await t.sees("15%", "with what VAT adds"); await t.looks("business-vat");
    await t.open(old); await t.sees("before you added your VAT number", "the older draft says that it has no VAT"); await t.looks("quote-old-draft");
    await p.getByRole("link", { name: "Change", exact: true }).click(); await t.at(/edit$/, "it opens to be changed"); await t.sees("R300.00", "VAT shows while it adds up"); await t.sees("R2,300.00", "and is in the total"); await t.looks("quote-with-vat"); await t.press("Save");
    await t.sees("R2,300.00", "saved again, the server says the same total"); await t.sees("Before VAT", "with the VAT apart"); check(!/before you added your VAT number/.test(await t.text()), "and the warning is gone");
    await t.open("/handson/business"); await t.press("We're not registered any more"); await t.picture("business-off"); await t.press("Take the number off"); await t.sees("have no VAT on them from now on", "the number can be taken off"); await t.sees("none yet", "and is gone");
  });
  await part("where customers pay", t, async () => {
    await t.open("/handson/business"); await t.sees("Without it your invoices can't say how to pay.", "a business without a bank account reads what that means"); await t.looks("business-bank-none");
    check((await p.inputValue("#bank-name")) === "Sunny Bakery", "the business's own name is filled in");
    await t.press("Send me a code"); await t.sees("Fill in the name on the account", "an empty form says what is missing");
    await p.fill("#bank-bank", "Made Up Bank"); await p.fill("#bank-number", "123"); await t.press("Send me a code"); await t.sees("That isn't an account number.", "a number that can't be one is refused");
    await p.fill("#bank-number", "0001 112 223"); await p.fill("#bank-branch", "100200"); await t.press("Send me a code");
    await t.sees("Is this number right?", "the number is shown once more"); await t.sees(THANDI, "with where the code went"); await t.looks("business-bank-code");
    const code = /<b>(\d{6})<\/b>/.exec((await mails()).at(-1).message)[1];
    await p.fill("#bank-code", code === "111111" ? "222222" : "111111"); await t.press("Put it on my invoices"); await t.sees("That isn't the code we sent you.", "a wrong code changes nothing");
    await p.fill("#bank-code", code); await t.press("Put it on my invoices"); await t.sees("say to pay into this account from now on", "the right one puts it on the invoices");
    await t.sees("0001112223", "and the owner sees the whole number"); await t.looks("business-bank");
    check(/There was none before\./.test((await mails()).at(-1).message), "the owner hears about it by email");
  });
}
// Somebody else's: the other business, a shopper, a bookkeeper, and nobody.
const a = await person();
await part("the other business", a, async () => {
  if (!(await a.signIn(ANNA))) return;
  await a.open("/handson/customers"); await a.sees("You have no customers here yet.", "Anna sees none of Thandi's customers");
  await a.open(`/handson/invoices/${encodeURIComponent(invoice)}`); await a.sees("It isn't there any more.", "nor her invoice at its own address"); check(!/Baobab|R1,050/.test(await a.page.content()), "and nothing of it in the page");
  await a.open("/handson/customers/Baobab%20Lodge/edit"); await a.sees("It isn't there any more.", "nor a customer's form");
  await a.open("/handson/tasks"); await a.sees("You have no tasks here yet.", "nor her tasks"); await a.looks("empty-tasks");
  await a.open("/handson/invoices"); await a.sees("You have no invoices here yet.", "an empty list says so"); await a.looks("empty-invoices");
});
await a.ctx.close();
const s = await person();
await part("a shopper", s, async () => { if (!(await s.signIn("shopper@sunny.example"))) return; for (const path of ["customers", "invoices", "business"]) { await s.open(`/handson/${path}`); await s.sees("You don't have the rights for this page.", `a shopper can't open the ${path}`); check(!/Riverside|Green Gate/.test(await s.page.content()), `and nothing of the ${path} is in the page`); } });
await s.ctx.close();
const b = await person();
await part("a bookkeeper", b, async () => { if (!(await b.signIn("books@sunny.example"))) return; await b.open("/handson/invoices"); await b.sees("Riverside Coffee", "a bookkeeper works with the invoices"); await b.open("/handson/business"); await b.sees("Only the owner of the business can change the VAT number.", "but doesn't change the VAT number"); check(!(await b.page.locator("#vat-number").count()), "and finds no box for it"); await b.sees("ends in 2223", "sees which bank account customers pay into"); check(!/0001112223/.test(await b.page.content()) && !(await b.page.getByRole("button", { name: "Change the bank account" }).count()), "but not its number, and can't change it"); });
await b.ctx.close();
const n = await person();
await part("nobody", n, async () => { for (const path of ["customers", "quotes/new", "tasks", "business", `invoices/${encodeURIComponent(invoice)}`]) { await n.open(`/handson/${path}`); check(new URL(n.page.url()).pathname === "/login", `signed out, /handson/${path.split("/")[0]} asks to sign in`, n.page.url()); } });
await n.ctx.close();
// Who runs the platform signs in outside every business and works in its own (Ray 2026-12-24, after the move to the one
// site: Customers and Your business were gone from the menu, and answered "not found").
const o = await person();
await part("who runs the platform", o, async () => {
  const q = o.page, PAGES = ["Customers", "Quotes", "Invoices", "Products", "Your business", "Tasks"];
  await o.open("/login"); await q.fill("input[name=email]", "boss@made.example"); await q.fill("input[name=password]", PW); await q.getByRole("button", { name: "Sign in" }).click();
  await q.waitForSelector("#two_factor_code"); await q.fill("#two_factor_code", await (await fetch(HUB + "/__code")).json()); await q.getByRole("button", { name: /^sign in/i }).click();
  if (!(await o.at("/handson", "the platform's administrator signs in"))) return;
  if (size === "phone") await q.getByRole("button", { name: "Open menu" }).click();
  for (const label of [...PAGES, "Fleet", "Feature switches", "Errors"]) check(await q.getByRole("link", { name: label, exact: true }).locator("visible=true").first().isVisible(), `their menu has ${label}`);
  await o.picture("platform-menu", false);
  if (size === "phone") await q.getByRole("button", { name: "Close menu" }).click();
  await q.keyboard.press("/"); await q.waitForSelector("dialog[open] input");
  const found = await q.locator("dialog[open] ul").innerText(); for (const label of PAGES) check(found.includes(label), `their search finds ${label}`, found);
  await q.keyboard.press("Escape");
  await o.open("/handson/customers"); await o.sees("Mopani Traders", "the customers from before the one site are there"); check(!/Green Gate|Baobab/.test(await o.text()), "and none of another business"); await o.looks("platform-customers");
  await o.open("/handson/customers/new"); await q.fill("#title", "Tshipise Lodge"); await o.press("Save"); await o.at(/^\/handson\/customers\/Tshipise Lodge$/, "they add a customer");
  for (const [path, words] of [["quotes", /no quotes here yet/i], ["invoices", /no invoices here yet/i], ["products", /no products here yet/i], ["tasks", /no tasks here yet/i]]) { await o.open(`/handson/${path}`); await o.sees(words, `their ${path} open`); }
  await o.open("/handson/business"); await o.sees("Sticks Platforms", "Your business is the platform's own"); await q.fill("#vat-number", "4123456789"); await o.press("Save the number"); await o.sees("have VAT on them from now on", "and they save its VAT number"); await o.looks("platform-business");
});
await o.ctx.close();
await browser.close();
const bad = results.filter((ok) => !ok).length;
console.log(`RESULT ${results.length - bad} pass, ${bad} fail`);
process.exitCode = bad ? 1 : 0;
