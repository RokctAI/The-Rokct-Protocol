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
// Loaded into the site's server for the tests: what it asks the platform goes to the made-up one, and nothing else
// leaves this computer. The funding list is made up: a tender, one whose name is only the buyer's number, and a letter
// about a tender that is over. Other reads (releases) fail, as they do on a bad day.
import fs from "node:fs";

const real = globalThis.fetch;
// The visits move the site's clock on by writing milliseconds into this file: ten minutes of being signed in, at once.
const now = Date.now, CLOCK = `${process.env.OUT}/clock`;
let ahead = 0;
setInterval(() => { try { ahead = Number(fs.readFileSync(CLOCK, "utf8")) || 0; } catch { ahead = 0; } }, 100).unref();
Date.now = () => now() + ahead;
const HUB = process.env.TEST_HUB;
// The issuer's address stands in every place the real list has it: the visits look that no page sends it in one piece.
const at = ["bids", "made.example.co.za"].join("@");
const TENDER = { title: "Tender Opportunity: Paint the town hall", slug: "made-tender-1", about: "Paint the town hall", tender_number: "T1/2099", institution: "Made Municipality",
  closing_date: "2099-06-30", province: "Limpopo", category: "Painting", tender_type: "RFQ", contact_person: `Thandi Nkosi (${at})`, email: at, telephone: "015 000 0000",
  conditions: `Send one copy to ${at} before noon.`, is_there_a_briefing_session: "Yes", briefing_date_and_time: "2099-06-01 10:00", briefing_venue: `Ask ${at}`, documents: [] };
const CODED = { title: "Tender Opportunity: PR2099001", slug: "made-tender-2", tender_number: "ocds-abc123-2099", institution: "Made Industry Development Centre (MIDC)", closing_date: "2099-07-08", province: "Gauteng",
  description: "REQUEST FOR POTENTIAL SERVICE PROVIDERS TO SUBMIT A QUOTATION TO MIDC FOR A SYSTEM TO MAKE AND RECEIVE CALLS, AND TO DO REPORTS FOR MONTHLY BILLING." };
CODED.about = CODED.description;
const LETTER = { title: "Tender Opportunity: E99GX - Regret letter", slug: "made-letter-1", about: "Regret letter - Supply of a compressor", institution: "Made Power", closing_date: "2099-06-30" };
globalThis.fetch = async (input, init = {}) => {
  const url = new URL(typeof input === "string" || input instanceof URL ? input : input.url);
  if (/(^|\.)usesticks\.com$/.test(url.hostname)) {
    const headers = new Headers(init.headers ?? input.headers);
    headers.set("x-test-host", url.hostname);
    return real(HUB + url.pathname + url.search, { ...init, headers });
  }
  if (url.pathname.endsWith("/published/api/tenders.json")) return Response.json([TENDER, CODED, LETTER]);
  if (/^(localhost|127\.0\.0\.1)$/.test(url.hostname)) return real(input, init);
  throw new TypeError(`not in a test: ${url.hostname}`);
};
