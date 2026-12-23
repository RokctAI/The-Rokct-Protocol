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
// leaves this computer, whether it is asked with fetch or with Node's own http (as axios does). Other reads (releases, funding lists) fail, as they do on a bad day.
import http from "node:http";
import https from "node:https";
import { syncBuiltinESMExports } from "node:module";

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

const HERE = /^(localhost|127\.0\.0\.1|\[?::1\]?)$/, OURS = /(^|\.)usesticks\.com$/;
const plain = http.request, hub = new URL(HUB);
const asked = (args) => {
  const [first, second] = args;
  const from = typeof first === "string" || first instanceof URL ? new URL(first) : null;
  const options = { ...(from ? { protocol: from.protocol, hostname: from.hostname, port: from.port, path: from.pathname + from.search } : first), ...(from && typeof second === "object" ? second : {}) };
  return [options, args.find((a) => typeof a === "function")];
};
for (const module of [http, https]) {
  module.request = (...args) => {
    const [options, done] = asked(args), host = String(options.hostname ?? options.host ?? "localhost").replace(/:\d+$/, "");
    if (OURS.test(host)) {
      const headers = { ...options.headers, "x-test-host": host };
      return plain({ method: options.method, path: options.path, headers, protocol: "http:", hostname: hub.hostname, port: hub.port }, done);
    }
    if (HERE.test(host)) return plain(...args);
    throw new TypeError(`not in a test: ${host}`);
  };
  module.get = (...args) => { const r = module.request(...args); r.end(); return r; };
}
syncBuiltinESMExports();
