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
// Polaris's website as a visitor finds it, on a phone and on a computer. Without the lender's registration number (the
// National Credit Regulator's) it may offer nothing: no price, no way to apply, sign up or download. polaris-web-open is
// the same site with a made-up number in its backend: then the number has to stand at the foot of every page, and the
// site closes by itself when the number goes and when the backend doesn't answer.
import fs from "node:fs";
import { createRequire } from "node:module";

const { chromium } = createRequire(process.env.TOOLS + "/package.json")("playwright");
const { SITE, SIZE, LENDER, HUB } = process.env, OUT = `${process.env.OUT}/build/render`;
fs.mkdirSync(OUT, { recursive: true });
let passed = 0, failed = 0;
const check = (ok, name, extra = "") => {
  ok ? passed++ : failed++;
  console.log(`${ok ? "ok   " : "FAIL "} ${SIZE}: ${name}${ok ? "" : `  ${String(extra).replace(/\s+/g, " ").slice(0, 600)}`}`);
};
const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: SIZE === "phone" ? { width: 390, height: 844 } : { width: 1440, height: 900 }, colorScheme: "dark" })).newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(`${page.url().replace(SITE, "")}: ${e.message}`));
const open = async (path) => { const answer = await page.goto(SITE + path, { waitUntil: "load" }); await page.waitForTimeout(700); return answer.status(); };
const text = () => page.locator("body").innerText();
const at = () => new URL(page.url()).pathname;
const picture = async (name, whole = false) => {
  if (whole) { for (let y = 0; y < 30000; y += 600) { const end = await page.evaluate((to) => { window.scrollTo(0, to); return to > document.body.scrollHeight; }, y); if (end) break; await page.waitForTimeout(40); } await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(300); }
  await page.screenshot({ path: `${OUT}/${name}-${SIZE}.png`, fullPage: whole });
};
const hub = (path, body) => fetch(HUB + path, { method: "POST", body: JSON.stringify(body) }).then((r) => r.json());
const later = () => page.waitForTimeout(61e3); // the site asks again after a minute
const fits = async (name) => check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `${name} fits the screen`);
// "You can't apply for anything here" is the page saying no, so that sentence is taken out before looking for an offer.
const without = (words) => words.replaceAll("You can't apply for anything here at the moment.", "");
const OFFER = /apply now|apply for|loan|borrow|interest|\bR ?\d|per month|sign up|create an account|get the app|android/i;

try {
  check((await open("/")) === 200 && at() === "/landing", "the first page opens", page.url());
  let said = await text();
  if (LENDER) {
    check(/Apply now/.test(said) && /What it costs/i.test(said), "with a registration the offer is there", said);
    for (const path of ["/landing", "/about", "/legal", "/login"]) { await open(path); said = await text(); check(said.includes(`${LENDER}, registered credit provider NCRCP00000`), `the lender and its number stand at the foot of ${path}`, said.slice(-500)); }
    await open("/register"); check(at() === "/register", "somebody can sign up", page.url());
    await open("/landing"); await picture("landing-with-a-number", true);
    if (await page.locator("#costs").count()) { await page.locator("#costs").scrollIntoViewIfNeeded(); await page.waitForTimeout(900); await picture("costs"); }
    check(/never more than R1 050 or 15% of the loan/.test(said = await text()), "the limits of the law are named in full", said);
    const before = errors.length; fs.writeFileSync(`${process.env.OUT}/clock`, "50000"); await page.waitForTimeout(400); await open("/landing"); await open("/login"); console.log(`      look: 50 s ahead ${errors.length - before} errors`); errors.length = before; fs.writeFileSync(`${process.env.OUT}/clock`, "0");
    const kept = { open: true, company: LENDER, number: "NCRCP00000" }, isShut = async () => { await open("/landing"); said = await text(); return /Polaris isn't\s+open\s+yet\./.test(said) && !OFFER.test(without(said)); };
    await hub("/__set", { lender: { open: false, company: null, number: null } }); await later();
    check(await isShut(), "the site closes by itself when the licence is taken out", said);
    await open("/register"); check(at() === "/login", "and then nobody signs up", page.url());
    await hub("/__set", { lender: kept }); await later(); await open("/landing"); said = await text();
    check(/Apply now/.test(said) && said.includes("NCRCP00000"), "it opens by itself when the licence is put in", said);
    await hub("/__set", { down: true }); await later(); check(await isShut(), "it closes when the backend doesn't answer", said);
    await hub("/__set", { down: false }); await later();
  } else {
    check(/Polaris isn't\s+open\s+yet\./.test(said), "the first page says that Polaris isn't open yet", said);
    check(!OFFER.test(without(said)), "the first page offers nothing", without(said).match(OFFER)?.[0] + " in " + said);
    const head = without((await page.title()) + " " + (await page.locator("meta[name=description]").getAttribute("content")));
    check(!OFFER.test(head) && !/credit|lend/i.test(head), "nor does its title and description, which search engines show", head);
    check(!/registered credit provider|NCRCP/i.test(said), "it claims no registration", said);
    await fits("the first page"); await picture("landing", true);
    await open("/login"); said = await text();
    check(at() === "/login" && !/create an account|sign up/i.test(said) && /forgot/i.test(said), "signing in is there, without a way to sign up", said);
    await fits("the sign-in"); await picture("login");
    await open("/register"); check(at() === "/login", "the address for signing up leads to the sign-in", page.url());
    for (const what of ["android", "huawei"]) { const a = await page.request.get(`${SITE}/download/${what}`, { maxRedirects: 0 }); check(a.status() === 404, `no app is handed out for ${what}`, a.status()); }
    await open("/loans/apply"); check(at() === "/login", "nobody applies without signing in", page.url());
  }
  await open("/legal"); const listed = await page.locator('a[href^="/legal/"]').evaluateAll((all) => [...new Set(all.map((a) => a.getAttribute("href")))]);
  console.log(`      ${SIZE}: ${listed.length} legal pages: ${listed.join(" ")}`);
  for (const path of listed) {
    const status = await open(path); said = await text();
    check(status === 200 && said.length > 2000, `${path} opens and holds its text`, `${status} ${said}`);
    check(await page.locator("article h2, main h2").count() > 3, `${path} has its headings`, said);
    check(!/\*\*|\]\(|^#+ |\bdraft\b|TODO|\[(insert|name|number)/im.test(said), `${path} has no leftover signs or blanks`, said.match(/\*\*|\]\(|^#+ |\bdraft\b|TODO|\[(insert|name|number)/im)?.[0]);
    check(!/[\w.]+@[\w-]+\.\w/.test(await (await page.request.get(SITE + path)).text()), `${path} is sent without a plain email address`);
    await fits(path); await picture(path.slice(1).replace(/\W+/g, "-"), true); await picture(`${path.slice(1).replace(/\W+/g, "-")}-top`);
  }
  check(!errors.length, "no page has an error", errors.join("; "));
} catch (e) { check(false, "the visit ran to its end", `${e.message} at ${page.url()}`); await picture("stopped").catch(() => {}); }
await browser.close();
console.log(`RESULT ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
