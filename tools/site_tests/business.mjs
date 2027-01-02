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
// phone and on a computer, against the real server with three made-up businesses (core pulsar/tests/site_server.py). Every
// check has a name that says what should be true.
import fs from "node:fs";
import { execFileSync } from "node:child_process";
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
const records = (process.env.SITE_SDKS ?? "").split(" ").includes("hrms_sdk") ? ["bills", "bookings", "enquiries", "problems", "stock", "websites"] : [];
const bank = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/business/bank-account.tsx`);
const logos = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/business/logo.tsx`); // and for its logo
const addresses = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/business/address.tsx`); // and for its address and its customers'
const paperLine = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/business/paper-line.tsx`); // and for the line at the foot of its papers
const undo = fs.readFileSync(`${process.env.SITE_FOLDER}/app/handson/books/kinds.ts`, "utf8").includes("take_back"); // and for what was written down by mistake on an invoice
const setsUp = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/setup/page.tsx`); // and for the questions of its plan
const bring = fs.existsSync(`${process.env.SITE_FOLDER}/app/handson/bring`); // the same, for the lists of another system
// The day n days from now in South Africa, where the made-up businesses are.
const day = (n) => new Date(Date.now() + n * 864e5 + 72e5).toISOString().slice(0, 10);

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
    await p.fill("#email", "front@baobab.example"); await p.fill("#phone", "072 000 0111");
    const vat = await p.locator("#vat_number").count(); if (vat) await p.fill("#vat_number", "4987 654 321"); // with erp_sdk's website part 1.10.0
    await t.looks("new-customer"); await t.press("Save");
    await t.at(/^\/handson\/customers\/Baobab Lodge$/, "the customer is saved and opens"); await t.sees("front@baobab.example", "with their email address"); if (vat) { await t.sees("4987654321", "and their VAT number"); await t.looks("customer-vat"); }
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
    const got = p.waitForEvent("download", { timeout: 60000 }); await t.press("Download the PDF"); const file = await got;
    check(file.suggestedFilename() === `${invoice}.pdf` && fs.readFileSync(await file.path()).subarray(0, 5).toString() === "%PDF-", "the invoice downloads as a PDF", file.suggestedFilename());
    const drawn = p.waitForEvent("download", { timeout: 60000 }); await t.press("Download a picture"); const png = await drawn;
    check(png.suggestedFilename() === `${invoice}.png` && fs.readFileSync(await png.path()).subarray(1, 4).toString() === "PNG", "and as a picture", png.suggestedFilename());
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
  if (undo) await part("an invoice marked as paid by mistake", t, async () => {
    await t.open("/handson/invoices/new"); await p.getByRole("combobox", { name: "Customer" }).fill("Wrong Name"); await p.getByRole("option", { name: /new customer/ }).click(); await p.getByRole("combobox", { name: "What for" }).fill("Tart"); await p.fill("#price-0", "80"); await t.press("Save as a draft");
    await t.at(/^\/handson\/invoices\/SINV/, "an invoice is made"); const draft = await t.text(); check(!/Take it back|Take off the payment/.test(draft), "a draft has nothing to take back");
    await t.press("Confirm without sending"); await t.press("Confirm"); await t.sees("Unpaid", "confirmed, it waits for its money"); await t.press("Mark as paid"); await t.press("Save the payment"); await t.sees(/\bPaid\b/, "it is marked as paid");
    const ask = p.locator(".work-ask"); await t.press("Take off the payment"); await t.sees(/The payment of R\s?80.00 comes off/, "it asks first, and names the payment"); await t.picture("invoice-payment-off"); await ask.getByRole("button", { name: "Take it off" }).click();
    await t.sees("Unpaid", "then it is owed again"); await t.sees("The payment is off. It is owed again.", "and it says so");
    await t.press("Mark as paid"); await t.press("Save the payment"); await t.sees(/\bPaid\b/, "paid once more"); await t.press("Take it back"); await t.sees("No money moves", "taking all of it back asks first, and says that no money moves"); await t.picture("invoice-take-back"); await ask.getByRole("button", { name: "Take it back" }).click();
    await t.sees("Taken back. It stays in your books as cancelled.", "it is taken back"); await t.sees("Cancelled", "and stays as cancelled"); check(!(await p.getByRole("button", { name: /Mark as paid|Take it back/ }).count()), "with nothing left to press"); await t.looks("invoice-taken-back");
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
  // The pages behind the records Sticks keep (agent queue items 346, 347 and 896; Ray 2026-12-27: "Yes"), once the site
  // is built with the SDK that came with them: until its next refresh a site stands on older commits.
  if (records.length) {
  await part("enquiries", t, async () => {
    await t.open("/handson/enquiries"); await t.sees("Nobody is waiting for an answer.", "no enquiries yet"); await p.getByRole("link", { name: "New enquiry" }).click(); await t.at("/handson/enquiries/new", "New enquiry opens");
    await p.fill("#new-title", "Rose Mudau"); await p.fill("#new-phone", "071 000 0177"); await p.fill("#new-email", "rose@home.example"); await p.fill("#new-asked", "Do you make <b>wedding</b> cakes?"); await p.getByText("Walked in", { exact: true }).click(); await t.looks("enquiry-new"); await t.press("Save");
    await t.at(/^\/handson\/enquiries\/(?!new)./, "the enquiry is saved and opens"); const one = new URL(p.url()).pathname; await t.sees("Do you make <b>wedding</b> cakes?", "what they asked is only text"); await t.sees("Walked in, today", "with how and when they came");
    await t.press("Add a note"); await p.fill("#note-note", "Wants vanilla"); await t.press("Keep the note"); await t.sees("Wants vanilla", "a note is kept"); await t.press("We are talking"); await t.sees("Talking", "it moves on"); await t.looks("enquiry");
    await t.open("/handson/enquiries?show=new"); await t.sees("Nothing here fits that.", "and isn't new any more"); await t.open("/handson/enquiries"); await t.sees("Rose Mudau", "but still open"); await t.looks("enquiries");
    await t.open(one); await p.getByRole("link", { name: "Make a quote" }).click(); await t.at("/handson/quotes/new", "a quote for them opens"); await t.sees("Rose Mudau", "with their name");
    await p.getByRole("combobox", { name: "What for" }).fill("Wedding cake"); await p.fill("#price-0", "2400"); await p.keyboard.press("Tab"); await t.press("Save as a draft"); await t.at(/^\/handson\/quotes\/SAL-QTN/, "the quote is saved"); await t.sees("Rose Mudau", "for them");
    await t.open("/handson/customers?search=rose"); await t.sees("Nothing here fits that.", "and they are no customer yet");
    await t.open(one); await t.press("Make them a customer"); await p.locator(".work-ask").getByRole("button", { name: "Make them a customer" }).click(); await t.at(/^\/handson\/customers\//, "an enquiry becomes a customer"); await t.sees("rose@home.example", "with their email address");
  });
  await part("bookings", t, async () => {
    await t.open("/handson/bookings/new"); await p.fill("#new-title", "Baobab Lodge"); await p.fill("#new-what", "Tastes three cakes"); await p.fill("#new-day", day(2)); await p.fill("#new-time", "10:30"); await t.looks("booking-new"); await t.press("Save the booking");
    await t.at("/handson/bookings", "a booking is saved"); await t.sees("Baobab Lodge", "and on the list"); await t.sees("10:30", "with its time"); await t.looks("bookings");
    await p.getByRole("link", { name: /Baobab Lodge/ }).click(); await t.at(/^\/handson\/bookings\/.+/, "it opens"); await t.press("Another day or time"); await p.fill("#move-time", "14:00"); await t.looks("booking-move"); await t.press("Save"); await t.at("/handson/bookings", "it moves"); await t.sees("14:00", "to its new time");
    await p.getByRole("link", { name: /Baobab Lodge/ }).click(); await t.press("Cancel it"); await t.press("Cancel the booking"); await t.at("/handson/bookings", "it is cancelled");
  });
  await part("bills to pay", t, async () => {
    await t.open("/handson/bills"); await t.sees("You have no bills to pay.", "no bills yet"); await p.getByRole("link", { name: "New bill" }).click(); await p.waitForSelector("#new-who");
    await p.locator("input[type=file]").setInputFiles({ name: "slip.png", mimeType: "image/png", buffer: await p.screenshot() }); await p.waitForSelector(".work-photo img"); await p.fill("#new-who", "Limpopo Flour Mill"); await p.fill("#new-amount", "lots"); await p.fill("#new-what", "Flour, 20 bags"); await t.press("Save the bill");
    await t.sees("The amount is not a number we can use.", "a wrong amount is refused"); check(!!(await p.inputValue("input[name=photo]")), "and the photo stays"); await p.fill("#new-amount", "3 420,00"); await t.picture("bill-new"); await t.press("Save the bill");
    await t.at(/^\/handson\/bills\/(?!new)./, "the bill is saved"); await t.sees("R3,420.00", "with its amount"); await p.waitForSelector(".work-slip"); check(await p.locator(".work-slip").evaluate((i) => i.naturalWidth > 100), "and the photo of the slip"); await t.looks("bill");
    await t.press("Mark as paid"); await p.fill("#paid-amount", "5000"); await t.press("Save the payment"); await t.sees("more than what is still owed on this bill", "more than is owed is refused"); await p.fill("#paid-amount", "1420"); await t.press("Save the payment"); await t.sees("Part paid", "a part can be paid"); await t.sees("R2,000.00", "and the rest is still owed");
    await t.open("/handson/bills"); await t.sees("R2,000.00 to pay", "the list adds up what is owed"); await t.looks("bills");
  });
  await part("customer problems", t, async () => {
    await t.open("/handson/problems/new"); await p.fill("#new-title", "The cake came without candles"); await p.fill("#new-who", "Lerato Mokoena"); await t.looks("problem-new"); await t.press("Save"); await t.at(/^\/handson\/problems\/(?!new)./, "a problem is saved"); await t.sees("Lerato Mokoena", "with whose it is");
    await t.press("Add a note"); await p.fill("#note-note", "Candles are on their way"); await t.press("Keep the note"); await t.sees("Candles are on their way", "a note is kept"); await t.looks("problem"); await t.press("It is solved"); await t.sees("Solved", "it is solved"); await t.open("/handson/problems"); await t.sees(/solved this month/i, "and moves down the list"); await t.looks("problems");
  });
  await part("stock count", t, async () => {
    await t.open("/handson/stock/new"); await p.fill("#new-title", "Cake boxes"); await p.fill("#new-qty", "6"); await p.fill("#new-want", "20"); await t.press("Save the count"); await t.at("/handson/stock", "a count is saved"); await t.sees("6 left", "with what is left"); await t.sees("Low", "and says that it runs low"); await t.looks("stock");
    await p.getByRole("link", { name: /Cake boxes/ }).click(); await t.sees("The count says 6.", "it opens to be counted again"); await p.fill("#new-qty", "two"); await t.press("Save the count"); await t.sees("Check the numbers", "words are no count"); await p.fill("#new-qty", "24"); await t.looks("stock-count"); await t.press("Save the count"); await t.sees("24 left", "and changes"); await t.sees(/enough/i, "to enough");
  });
  await part("websites", t, async () => {
    await t.open("/handson/websites/new"); await p.fill("#new-domain", "sunny"); await t.press("Add it"); await p.waitForSelector(".work-problem"); check(p.url().endsWith("/new"), "a word is no address"); await p.fill("#new-domain", "sunnybakery.example"); await t.looks("website-new"); await t.press("Add it");
    await t.at("/handson/websites", "a website is added"); await t.sees("sunnybakery.example", "and on the list"); await t.looks("websites"); await p.getByRole("link", { name: /sunnybakery/ }).click(); await t.sees("Safe lock (https)", "it opens"); await t.looks("website"); await t.press("Take it off the list"); await p.locator(".work-ask").getByRole("button").click(); await t.at("/handson/websites", "it is taken off"); await t.sees("You have no websites here yet.", "and gone");
  });
  const w = await person();
  await part("leave", w, async () => {
    if (!(await w.signIn("sipho@sunny.example"))) return; const q = w.page;
    await w.open("/handson/leave"); check((await q.locator("h1").innerText()) === "Your leave", "somebody of the staff has their own leave"); await w.sees("You have 15 days left this year.", "and reads what is left"); await q.getByRole("link", { name: "Ask for days off" }).click(); await q.waitForSelector("#new-from");
    await q.fill("#new-from", day(8)); await q.fill("#new-to", day(9)); await q.fill("#new-why", "A wedding in Durban"); await w.looks("leave-ask"); await w.press("Ask for these days"); await w.sees("Asked. You see the answer here.", "days are asked for"); await w.looks("leave-own");
    for (const path of ["bills", "enquiries", "problems", "stock"]) { await w.open(`/handson/${path}`); await w.sees("You don't have the rights for this page.", `but no ${path}`); }
  });
  await part("answering leave", t, async () => {
    await t.open("/handson/leave"); await t.sees("Sipho Dube", "the owner sees who asks"); await t.looks("leave"); await p.getByRole("link", { name: /Sipho Dube/ }).first().click(); await t.sees("A wedding in Durban", "and why"); await t.press("Say no"); await p.fill("#no-reason", "We are short that week, sorry"); await t.looks("leave-no"); await t.press("Send the answer");
    await t.at("/handson/leave", "the answer goes"); await t.sees("Nobody is asking for days off.", "and nobody waits any more"); await w.open("/handson/leave"); await w.sees("We are short that week, sorry", "Sipho reads the reason");
  });
  await w.ctx.close();
  }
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
    await t.open("/handson/business");
    if (await p.getByRole("button", { name: "Change the number or the day", exact: true }).count()) { // with erp_sdk's website part 1.16.0
      await t.press("Change the number or the day"); await p.fill("#vat-from", new Date(Date.now() + 2 * 864e5).toISOString().slice(0, 10)); await t.looks("business-vat-day"); await t.press("Save");
      await t.sees("go by it from now on", "the day of the registration is saved"); await t.sees("Registered for VAT since", "and shown"); await t.looks("business-vat-since");
      await t.open(old); await t.sees("isn't registered for VAT for that day", "a draft of before that day says that it has VAT"); await t.looks("quote-before-vat-day");
      await p.getByRole("link", { name: "Change", exact: true }).click(); await t.at(/edit$/, "it opens to be changed"); check(!/Before VAT/.test(await t.text()), "no VAT is added for a day before it"); await t.press("Save");
      await t.sees("Saved.", "it is saved again"); check(!/Before VAT/.test(await t.text()) && /Total\s+R2,000\.00/.test(await t.text()), "and has no VAT any more"); check(!/isn't registered for VAT for that day/.test(await t.text()), "and the warning is gone");
      await t.open("/handson/business"); await t.press("Change the number or the day"); await p.fill("#vat-from", ""); await t.press("Save"); await t.sees("go by it from now on", "the day can be taken off again"); check(!/Registered for VAT since/.test(await t.text()), "and is gone");
    }
    await t.press("We're not registered any more"); await t.picture("business-off"); await t.press("Take the number off"); await t.sees("have no VAT on them from now on", "the number can be taken off"); await t.sees("none yet", "and is gone");
  });
  if (addresses) await part("its address and a customer's", t, async () => {
    const alert = p.locator("p.work-problem");
    await t.open("/handson/customers/new"); await p.fill("#title", "Wide Veld Farm"); await p.fill("#address", "Farm 12, Louis Trichardt, 0920"); await t.looks("new-customer-address"); await t.press("Save");
    await t.at(/^\/handson\/customers\/Wide Veld Farm$/, "a new customer takes an address"); await t.sees("Louis Trichardt", "and their page shows it"); await t.press("Remove"); await p.locator(".work-ask").getByRole("button", { name: "Remove" }).click(); await t.at("/handson/customers", "and goes again with its customer");
    await t.open("/handson/business"); await p.fill("#vat-number", "4123456789"); await t.press("Save the number"); await t.sees("have VAT on them from now on", "the bakery has VAT again");
    await t.open("/handson/invoices/new?customer=Baobab%20Lodge"); await p.getByRole("combobox", { name: "What for" }).fill("Wedding cake"); await p.fill("#price-0", "6000"); await p.keyboard.press("Tab"); await t.press("Save as a draft"); await t.at(/^\/handson\/invoices\/SINV/, "a tax invoice above R5,000 is written"); const big = new URL(p.url()).pathname;
    await t.sees("has to show your address and your customer's", "and says that both addresses are missing"); await t.looks("invoice-no-address");
    await alert.getByRole("link", { name: "Your address" }).click(); await t.at("/handson/business", "from there the owner finds the box for their own"); await t.sees("Customers see it on your quotes and invoices.", "which says what it is for"); await t.looks("business-address-none");
    await p.fill("#own-address", "12 Bakery Lane\nMusina\n0900"); await t.press("Save the address"); await t.sees("show your address from now on", "it is saved"); check((await p.inputValue("#own-address")) === "12 Bakery Lane\nMusina\n0900", "a line each, as it was typed", await p.inputValue("#own-address")); await t.looks("business-address");
    await t.open(big); await t.sees("has to show your customer's address", "the invoice asks only for the customer's now"); await alert.getByRole("link", { name: "Their address" }).click(); await t.at(/^\/handson\/customers\/Baobab Lodge\/edit$/, "the way to it opens the customer"); await p.fill("#address", "4 River Road\nLouis Trichardt\n0920"); await t.looks("customer-change-address"); await t.press("Save");
    await t.sees("4 River Road", "the customer's page shows it"); await t.looks("customer-address"); await t.open(big); check(!/A tax invoice above/.test(await t.text()), "and nothing is missing any more");
    const drawn = p.waitForEvent("download", { timeout: 60000 }); await t.press("Download a picture"); fs.copyFileSync(await (await drawn).path(), `${OUT}/paper-with-addresses-${size}.png`);
    await t.press("Remove"); await p.locator(".work-ask").getByRole("button", { name: "Remove" }).click(); await t.at("/handson/invoices", "the draft goes");
    await t.open("/handson/business"); await t.press("We're not registered any more"); await t.press("Take the number off"); await t.sees("have no VAT on them from now on", "and so does the VAT number");
  });
  if (bank) await part("where customers pay", t, async () => {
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
  if (logos) await part("its logo", t, async () => {
    const file = p.locator("input[type=file]"), shown = p.getByRole("main").getByAltText("Your logo"), foot = () => p.locator("aside .has-logo img").count();
    const wide = (at) => at.evaluate((i) => i.decode().then(() => i.naturalWidth, () => 0)), png = fs.readFileSync(new URL("logo.png", import.meta.url));
    await t.open("/handson/business"); await t.sees("Add a logo and they see that.", "a business without a logo reads what customers see now"); check(!(await shown.count()), "and there is no picture"); await t.looks("business-logo-none");
    await file.setInputFiles({ name: "logo.png", mimeType: "image/png", buffer: Buffer.from("no picture at all") }); await t.sees("That picture couldn't be opened.", "a file that is no picture is refused");
    await file.setInputFiles({ name: "logo.png", mimeType: "image/png", buffer: png }); await shown.waitFor(); check((await wide(shown)) === 480, "a chosen logo is looked at first"); await t.looks("business-logo-chosen");
    await t.press("Use this logo"); await t.sees("show your logo from now on", "then it is the logo"); check((await wide(shown)) === 480, "and stands on the page", await wide(shown)); await t.looks("business-logo");
    if (size === "computer") { await p.locator("aside .has-logo img").waitFor(); await t.open("/handson/invoices"); await p.locator("aside .has-logo img").waitFor(); check(true, "the menu shows it beside the name, on every page"); await t.picture("business-logo-menu"); await t.open("/handson/business"); }
    await file.setInputFiles({ name: "word.svg", mimeType: "image/svg+xml", buffer: Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100" width="300" height="100"><circle cx="50" cy="50" r="48" fill="teal"/><rect x="120" y="30" width="170" height="40" fill="teal"/></svg>') });
    await p.getByRole("button", { name: "Use this logo", exact: true }).waitFor(); await t.press("Use this logo"); await p.waitForFunction(() => { const i = document.querySelector('main img[alt="Your logo"]'); return i && i.complete && i.naturalWidth === 1200; }, null, { timeout: 15000 }); check(!/svg/.test(await shown.evaluate((i) => fetch(i.src).then((r) => r.headers.get("content-type")))), "a drawing (SVG) is kept as a plain picture, in place of the one before");
    await t.press("Take it off"); await t.sees("show your business name instead", "taking it off says what customers see then"); await t.picture("business-logo-off"); await t.press("Take the logo off"); await t.sees("show your business name.", "and then it is off"); check(!(await shown.count()) && !(await foot()), "here and in the menu");
    if (paperLine) check(!/Powered by Sticks/.test(await t.text()), "and where the plan has no switch for the line on its papers, there is none");
  });
  if (bring) await part("the lists of another system", t, async () => {
    const work = async () => { await fetch(HUB + "/__work"); };
    const list = "Customer list 27 Dec\n\nCustomer;Contact Name;E-mail;Telephone;VAT No;Address;City;Balance\nMopane Guest Rooms;Lerato Molefe;stay@mopane.example;015 555 0120;4123456789;12 Made Up Street;Musina;1204,50\n"
      + "Greengate Guest House (Pty) Ltd;;stay@greengate.example;;;;;0\n;;nameless@made.example;;;;;0\nHilltop Crèche;;not an address;015 555 0144;;;;0\nTotal;;;;;;;1204,50\n";
    const file = (name, words) => p.setInputFiles("input[type=file]", { name, mimeType: "text/csv", buffer: Buffer.from(words) });
    await t.open("/handson/business"); await p.getByRole("link", { name: "Bring your lists over" }).click(); await t.at("/handson/bring", "Your business leads to where lists are brought over");
    await t.sees("Pick the file", "and it asks for a file"); await t.looks("bring");
    await t.press("Look it over"); await t.sees("Pick the file first.", "nothing goes without one");
    await file("old.pdf", "%PDF-1.4"); await t.press("Look it over"); await t.sees("isn't an Excel file or a CSV", "another kind of file is refused in plain words");
    await file("Customer list.csv", list); await t.press("Look it over"); await t.at(/^\/handson\/bring\/\w+$/, "a list opens to be looked over");
    await t.sees("Looks like Green Gate Guesthouse", "it says which one looks like a customer they have"); await t.sees("Name is missing.", "and what can't be read"); await t.sees("isn't an address, so it stays out", "and what stays out"); await t.looks("bring-look-over");
    check((await p.getByRole("button", { name: "Add these 2" }).boundingBox()).y < SCREEN.height, "the yes is in view without scrolling");
    await p.getByText("Is each column right?").click(); check(await p.locator("#column-email").isVisible(), "a press shows which column was taken for what"); await t.looks("bring-columns"); await p.getByText("Is each column right?").click();
    const brought = new URL(p.url()).pathname;
    await t.press("Add these 2"); await t.picture("bring-yes"); await t.open("/handson/customers"); check(!/Mopane Guest Rooms/.test(await t.text()), "nothing is added before the yes");
    await t.open(brought); await p.getByRole("checkbox", { name: /Greengate Guest House/ }).click(); await p.getByRole("button", { name: "Add these 3" }).waitFor(); await p.getByRole("checkbox", { name: /Greengate Guest House/ }).click(); await p.getByRole("button", { name: "Add these 2" }).waitFor();
    await t.press("Add these 2"); await t.press("Yes, add them"); await t.sees("Adding them now", "after the yes they are being added"); await work(); await t.sees("Undo all of it", "and then they are there"); await t.looks("bring-added");
    await t.open("/handson/customers"); await t.sees("Mopane Guest Rooms", "as customers"); await t.open(brought);
    await t.press("Undo all of it"); await t.picture("bring-undo"); await t.press("Yes, undo it"); await t.sees("It is all taken out again.", "one press takes them all out again");
    await t.open("/handson/customers"); check(!/Mopane Guest Rooms/.test(await t.text()), "and they are gone"); await t.open(brought);
    await t.press("Take this file away"); await p.locator("form.work-ask button[type=submit]").click(); await t.at("/handson/bring", "the file is taken away"); await t.sees("The file is gone.", "and that is said");
    await file("odd.csv", "Omskrywing;Plek\nMopane Guest Rooms;Musina\n"); await t.press("Look it over"); await t.sees("We couldn't tell which column this is.", "an odd heading is asked about"); await t.looks("bring-which-column");
    await p.selectOption("#column-name", "0"); await t.sees("Mopane Guest Rooms", "and with the column picked its lines are there"); await t.press("Take this file away"); await p.locator("form.work-ask button[type=submit]").click(); await t.at("/handson/bring", "that one goes too");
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
  if (records.length) for (const [path, words] of [["bills", "You have no bills to pay."], ["enquiries", "Nobody is waiting for an answer."], ["problems", "No customer waits for you."], ["stock", "Nothing is counted yet."], ["websites", "You have no websites here yet."], ["bookings", "Nobody is booked in these two weeks."]]) { await a.open(`/handson/${path}`); await a.sees(words, `Anna's ${path} are empty`); check(!/Limpopo|Rose Mudau|Cake boxes|candles/.test(await a.page.content()), `and nothing of Thandi's ${path} is in the page`); }
  // A business's first quote asks which number to start at (agent queue item 1080). The words are looked for only once pay has them.
  const q = a.page;
  await a.open("/handson/quotes/new"); await q.getByRole("combobox", { name: "Customer" }).fill("Harbour Hotel"); await q.getByRole("option", { name: /new customer/ }).click();
  await q.getByRole("combobox", { name: "What for" }).fill("Coffee beans"); await q.fill("#price-0", "240"); await q.keyboard.press("Tab");
  if (await q.getByText("Which number should your quotes start at?").count()) {
    await q.getByText("Start at 1", { exact: true }).click(); await a.sees("Your first one is QUO-0001.", "the first quote can start at 1"); await a.looks("first-number-one");
    await q.getByText("Choose my own number", { exact: true }).click(); await q.fill("#number", "Q/17"); await a.press("Save as a draft"); await a.at("/handson/quotes/new", "a number that can't be one is refused");
    await q.fill("#number", "Q-0417"); await a.looks("first-number"); await a.press("Save as a draft");
    await a.at("/handson/quotes/Q-0417", "the first quote gets the number they chose");
    await a.open("/handson/quotes/new"); check(!(await q.getByText("Which number should your quotes start at?").count()), "and it is asked once");
  }
});
await a.ctx.close();
const s = await person();
await part("a shopper", s, async () => { if (!(await s.signIn("shopper@sunny.example"))) return; for (const path of ["customers", "invoices", "business", ...records]) { await s.open(`/handson/${path}`); await s.sees(/You don't have the rights for this page\.|Nothing here for this account/, `a shopper can't open the ${path}`); check(!/Riverside|Green Gate/.test(await s.page.content()), `and nothing of the ${path} is in the page`); } });
await s.ctx.close();
const b = await person();
await part("a bookkeeper", b, async () => { if (!(await b.signIn("books@sunny.example"))) return; await b.open("/handson/invoices"); await b.sees("Riverside Coffee", "a bookkeeper works with the invoices"); await b.open("/handson/business"); await b.sees("Only the owner of the business can change the VAT number.", "but doesn't change the VAT number"); check(!(await b.page.locator("#vat-number").count()), "and finds no box for it"); if (!bank) return; await b.sees("ends in 2223", "sees which bank account customers pay into"); check(!/0001112223/.test(await b.page.content()) && !(await b.page.getByRole("button", { name: "Change the bank account" }).count()), "but not its number, and can't change it"); });
await b.ctx.close();
const n = await person();
await part("nobody", n, async () => { for (const path of ["customers", "quotes/new", "tasks", "business", ...records, ...(records.length ? ["leave"] : []), `invoices/${encodeURIComponent(invoice)}`]) { await n.open(`/handson/${path}`); check(new URL(n.page.url()).pathname === "/login", `signed out, /handson/${path.split("/")[0]} asks to sign in`, n.page.url()); } });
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
// A business whose plan isn't paid: it reads everything, makes two quotes and no invoice, and an export is the way to leave.
const u = await person(), q = u.page;
if (await u.signIn("sam@cornerdeli.example")) {
  await part("an unpaid business", u, async () => {
    await u.sees("Your plan isn't paid", "a card says that the plan isn't paid"); check(/^\/card\?t=/.test(new URL(await q.getByRole("link", { name: "Pay again" }).first().getAttribute("href"), SITE).pathname + new URL(await q.getByRole("link", { name: "Pay again" }).first().getAttribute("href"), SITE).search), "and leads to the page where it is paid again");
    await q.getByRole("button", { name: "New", exact: true }).click(); const offers = q.locator(".home-new-list, dialog[open]"); // on a phone a sheet from the bar
    await offers.getByText("2 left").waitFor({ timeout: 15000 }).catch(() => {}); const offered = await offers.innerText().catch(() => "");
    check(/New quote\s+2 left/.test(offered), "New on the home offers two quotes", offered); check(/New invoice\s+Pay again first/.test(offered), "and no invoice", offered); await u.looks("unpaid-home");
    await u.open("/handson/invoices"); await u.sees("Hillside Hotel", "its invoices are there to read"); check(!(await q.getByRole("link", { name: "New invoice" }).count()), "with no way to make one"); await u.looks("unpaid-invoices");
    await q.getByRole("link", { name: /Hillside Hotel/ }).click(); await u.at(/^\/handson\/invoices\/SINV/, "an invoice opens"); await u.sees("Pay again to send, download or change this invoice.", "and says what paying gives"); check(!(await q.getByRole("button", { name: /Download|Share|Send|Mark as paid|Cancel it/ }).count()), "with no Download and no other step"); await u.looks("unpaid-invoice");
    await u.open("/handson/invoices/new"); await u.sees("Pay again to make invoices.", "a new invoice asks to pay first"); check(!(await q.locator("form.work-form").count()), "and there is no form"); await u.looks("unpaid-new-invoice");
    await u.open("/handson/customers/new"); await u.sees("Pay again to add a customer.", "a new customer too");
    await u.open("/handson/tasks"); await u.sees("Pay again to add tasks or tick them off.", "and tasks");
  });
  await part("its two quotes", u, async () => {
    await u.open("/handson/quotes"); await u.sees("You can make 2 quotes until you pay.", "the quotes say how many can still be made"); await u.looks("unpaid-quotes");
    for (const n of [1, 2]) {
      await u.open("/handson/quotes/new"); await q.getByRole("combobox", { name: "Customer" }).fill(`Guest ${n}`); await q.getByRole("option", { name: /new customer/ }).click();
      await q.getByRole("combobox", { name: "What for" }).fill("Sandwich platters"); await q.fill("#qty-0", String(n * 2)); await q.fill("#price-0", "420"); await q.keyboard.press("Tab"); await u.press("Save as a draft");
      await u.at(/^\/handson\/quotes\/SAL-QTN/, `quote ${n} is saved, for a new customer`);
      await u.press("Send"); await q.fill("#send-to", `guest${n}@made.example`); await u.press("Send it now"); await u.sees(`Sent to guest${n}@made.example.`, `quote ${n} is sent`, 60000);
      check(!(await q.getByRole("button", { name: "Make the invoice" }).count()), "it can't become an invoice"); await u.sees("Pay again to turn this quote into an invoice.", "and says so");
      if (n === 1) { await u.looks("unpaid-quote"); await u.open("/handson/quotes"); await u.sees("You can make 1 more quote until you pay.", "one more is left"); }
    }
    await u.open("/handson/quotes"); await u.sees("You've made your 2 quotes. Pay again to make more.", "after two it is over"); check(!(await q.getByRole("link", { name: "New quote" }).count()), "with no New quote any more"); await u.looks("unpaid-quotes-used");
    await u.open("/handson/quotes/new"); await u.sees("You've made your 2 quotes. Pay again to make more.", "nor at its own address");
  });
  await part("the export that closes the account", u, async () => {
    await u.open("/handson"); await q.getByRole("link", { name: "Export your data" }).click(); await u.at("/handson/export", "Export your data opens from the card"); await u.sees("your Sticks and their chats too", "it warns what goes"); await u.looks("unpaid-export");
    const go = q.getByRole("button", { name: "Export and close my account" }); check(await go.isDisabled(), "nothing can be pressed before the name is typed"); await q.fill("#business", "Corner"); check(await go.isDisabled(), "nor with half of it");
    await q.fill("#business", "Corner Deli"); await u.picture("unpaid-export-typed"); await go.click(); await u.sees("Your export is on its way", "with the whole name it is asked for"); await u.sees("sam@cornerdeli.example", "and goes to its owner"); check(/closes on \d+ \w+/.test(await q.evaluate(() => document.body.innerText)), "the card above has the last day at once"); await u.looks("unpaid-export-asked");
    await u.open("/handson"); await u.sees(/Your account closes on \d+ \w+/, "the card has the last day"); check(await q.getByRole("link", { name: "Pay again" }).first().isVisible(), "and paying is still possible"); check(!/Nothing is waiting for your answer|no Stick is busy/.test(await u.text()), "and it says that the Sticks have stopped"); await u.looks("unpaid-home-closing"); await u.open("/handson/answer"); await u.at("/handson", "a stopped Stick takes no answer");
  });
}
await u.ctx.close();
// The emails of that business, as the server's own code words them (control's draw_unpaid_mails.py), in a phone's mail app.
const words = process.env.OUT + "/../control/fleet/pulsar/cmds_tests/draw_unpaid_mails.py";
if (size === "phone" && fs.existsSync(words)) {
  const m = await person({ deviceScaleFactor: 2 });
  await part("the emails of an unpaid business", m, async () => {
    const all = JSON.parse(execFileSync("python3", [words], { encoding: "utf8", env: { ...process.env, PULSAR_SDK_ROOT: process.env.OUT + "/.." }, stdio: ["ignore", "pipe", "ignore"] }));
    for (const [i, [, subject, html]] of all.entries()) { await m.page.setContent(html); check((await m.text()).includes(subject), `${subject}: the email says so itself`); await m.picture(`unpaid-email-${i + 1}`); }
  });
  await m.ctx.close();
}
{ const c = await person(); await part("a paid business", c, async () => { if (!(await c.signIn(ANNA))) return; check(!/isn't paid|Export your data/.test(await c.text()), "has none of it"); await c.open("/handson/export"); await c.at("/handson", "and no export page"); });
  if (paperLine) await part("the line at the foot of its papers", c, async () => {
    const it = c.page.getByRole("switch", { name: "Powered by Sticks" }), on = async (want) => { await c.page.waitForFunction((w) => document.querySelector('main [role="switch"]')?.getAttribute("aria-checked") === w, String(want), { timeout: 15000 }); };
    await c.open("/handson/business"); await it.waitFor(); await on(true); check(true, "a bigger plan has a switch for it, and it starts on"); await c.looks("business-line");
    await it.click(); await c.sees("no longer say Powered by Sticks", "switched off, the page says so"); await on(false); await c.open("/handson/business"); await on(false); check(true, "and it stays off"); await c.picture("business-line-off");
    await it.click(); await c.sees("say Powered by Sticks.", "and it goes on again"); await on(true);
  });
  // No Sticks server here, so no suggestions of its own: the record's answers, the questions and Finish, on the real server.
  if (setsUp) await part("setting up the business", c, async () => {
    const q = c.page, save = () => c.press("Save"), line = (name) => q.locator("button.setup-line").filter({ has: q.getByText(name, { exact: true }) });
    await c.open("/handson"); await c.sees(/Set up this business\s+9 needed answers are left/, "the home says what the plan still needs"); await q.getByRole("link", { name: "Set up", exact: true }).click(); await c.at("/handson/setup", "and opens the questions");
    await c.sees("0 of 9 answered", "nothing is answered yet"); await c.sees("Blue Door", "its own name is suggested"); await c.sees("Suggestion, from your business details", "and says where that comes from"); await c.looks("set-up");
    await c.press("These suggestions are all right"); await c.sees("2 of 9 answered", "what its record knows is confirmed at one press");
    await c.sees("How do new customers find you, and how will you get more of them?", "the questions are in plain words"); check(!/acquisition|value statement|jurisdiction|venture/i.test(await c.text()), "and none in words that nobody uses"); await c.looks("set-up-plain-questions");
    for (const [i, name] of ["Where you work from", "Kind of business", "Your dream", "Why people buy from you", "What you sell", "Your customers", "How customers find you"].entries()) { await line(name).click(); await q.fill("textarea[name=answer]", `Made up words on ${name}`); await save(); if (i < 6) await c.sees(`${i + 3} of 9 answered`, `${name} is answered`); }
    await c.sees("What you confirmed becomes your plan", "with the last one it can be finished"); await c.open("/handson/setup"); await c.sees("What you confirmed becomes your plan", "what was confirmed is kept by the server"); await c.looks("set-up-answered");
    await c.press("Finish"); await c.sees("Your plan stands. You can change an answer here.", "the plan stands"); await c.open("/handson/setup"); await c.sees("Your plan stands.", "and still stands when the page is opened again");
    await q.locator("summary", { hasText: "In your plan" }).click(); await line("Kind of business").click(); await c.sees("For example: Baking and catering", "each question has an example"); await q.fill("textarea[name=answer]", "Coffee and cake"); await save(); await c.sees("Coffee and cake", "an answer of the plan is changed"); await c.looks("set-up-done");
    await c.ctx.addCookies([{ name: "rk-lang", value: "af", url: q.url() }]); await c.open("/handson/setup"); await q.locator("summary", { hasText: "In jou plan" }).click(); await c.sees("Hoe kliënte jou vind", "who reads Afrikaans gets the questions in it"); await c.sees("Coffee and cake", "with the same answers under them");
    await line("Soort besigheid").click(); await q.fill("textarea[name=answer]", "Koffie en koek"); await q.getByRole("button", { name: "Stoor", exact: true }).click(); await c.sees("Koffie en koek", "and can answer there"); check(!/Kind of business|About your business/.test(await c.text()), "the page stays in Afrikaans after that");
    await c.ctx.addCookies([{ name: "rk-lang", value: "en", url: q.url() }]);
    await c.open("/handson"); await q.waitForTimeout(800); check(!/needed answers? (is|are) left/.test(await c.text()), "and the home asks no more");
  });
  await c.ctx.close(); }
await browser.close();
const bad = results.filter((ok) => !ok).length;
console.log(`RESULT ${results.length - bad} pass, ${bad} fail`);
process.exitCode = bad ? 1 : 0;
