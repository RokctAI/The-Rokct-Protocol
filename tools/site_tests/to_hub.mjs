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
// leaves this computer. Other reads (releases, funding lists) fail, as they do on a bad day.
const real = globalThis.fetch;
const HUB = process.env.TEST_HUB;
globalThis.fetch = async (input, init = {}) => {
  const url = new URL(typeof input === "string" || input instanceof URL ? input : input.url);
  if (/(^|\.)usesticks\.com$/.test(url.hostname)) {
    const headers = new Headers(init.headers ?? input.headers);
    headers.set("x-test-host", url.hostname);
    return real(HUB + url.pathname + url.search, { ...init, headers });
  }
  if (/^(localhost|127\.0\.0\.1)$/.test(url.hostname)) return real(input, init);
  throw new TypeError(`not in a test: ${url.hostname}`);
};
