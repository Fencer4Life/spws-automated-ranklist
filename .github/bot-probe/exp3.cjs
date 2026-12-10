// Bot-check experiment 3: the stable sequence, as the Page monitor will run it.
// Read only: GET of public pages; telemetry blocked. One job = one machine.
// env: N (the run number, 1-160), ATTEMPT (1 = first machine, 2-3 = fresh machine),
//      OUT (the result file).
// Sequence: github.io page that reads PROD -> gate (1 curl request) ->
// if passed: 4 WordPress pages in Chromium, random order, 10-30 s gaps, 1 page in WebKit, gate again.
const fs = require("fs");
const { execFileSync } = require("child_process");
const { chromium, webkit } = require(require.resolve("playwright", { paths: [process.cwd() + "/frontend"] }));

const WP = "https://weteraniszermierki.pl/";
const IO = "https://fencer4life.github.io/spws-automated-ranklist/";
const UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";
const frameRows = (p) => p.frameLocator("spws-document iframe").locator("tbody tr");
const PAGES = [
  { name: "ranklist", url: WP + "ranking/", content: (p) => p.locator("spws-ranklist tbody tr") },
  { name: "calendar", url: WP + "znajdz-zawody/", content: (p) => p.locator('spws-calendar [data-tm="event-card"]') },
  { name: "calculator", url: WP + "kalkulator-punktow/", content: frameRows },
  { name: "scoring", url: WP + "tabela-punktacji/", content: frameRows },
];
const REG = { name: "io-register-PROD", url: IO + "register.html", content: (p) => p.locator("spws-registration button") };

const N = Number(process.env.N || 0);
const ATTEMPT = Number(process.env.ATTEMPT || 1);
const OUT = process.env.OUT || "result.json";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rnd = (a, b) => a + Math.floor(Math.random() * (b - a + 1));
const shuffle = (xs) => xs.map((x) => [Math.random(), x]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
const isBot = (server, title) => /openresty/i.test(server || "") || /Proszę czekać|One moment, please/i.test(title || "");
const log = (o) => console.log("PROBE " + JSON.stringify({ n: N, attempt: ATTEMPT, ...o }));

function gate() {
  let out = "";
  try {
    out = execFileSync("curl", ["-s", "--compressed", "--max-time", "30", "-D", "-", "-A", UA,
      "-H", "Accept-Language: pl-PL,pl;q=0.9", PAGES[0].url], { encoding: "utf8", maxBuffer: 1 << 24 });
  } catch (e) { out = String(e.stdout || ""); }
  const status = (out.match(/^HTTP\/[\d.]+ (\d+)/m) || [])[1] || null;
  const server = ((out.match(/^server: *(.*)$/im) || [])[1] || "").trim();
  const title = ((out.match(/<title>([^<]*)/i) || [])[1] || "").trim();
  return { status, server, blocked: isBot(server, title) };
}

async function check(type, page) {
  const browser = await type.launch();
  const ctx = await browser.newContext();
  for (const p of ["**/rest/v1/rpc/fn_telemetry_record*", "**/rest/v1/rpc/fn_telemetry_ping*"]) {
    await ctx.route(p, (r) => r.abort("blockedbyclient"));
  }
  const pg = await ctx.newPage();
  const t = Date.now();
  let server = null, n = 0, err = null;
  try {
    const resp = await pg.goto(page.url, { waitUntil: "load", timeout: 45000 });
    server = resp && resp.headers()["server"];
    const end = Date.now() + 30000;
    while (Date.now() < end) {
      n = await page.content(pg).count().catch(() => 0);
      if (n > 0) break;
      await sleep(1000);
    }
  } catch (e) { err = String(e.message || e).slice(0, 100); }
  const title = await pg.title().catch(() => "");
  await browser.close();
  const blocked = isBot(server, title);
  return { page: page.name, browser: type.name(), data: n > 0, blocked, ms: Date.now() - t, err,
    verdict: n > 0 ? "ok" : blocked ? "not-seen" : "no-data" };
}

(async () => {
  await sleep(rnd(0, 30) * 1000);
  let ip = "unknown";
  try { ip = execFileSync("curl", ["-s", "--max-time", "10", "https://api.ipify.org"], { encoding: "utf8" }).trim(); } catch {}
  const r = { n: N, attempt: ATTEMPT, ip, runner: process.env.RUNNER_NAME || "", start: new Date().toISOString(), pages: [] };

  r.io = await check(chromium, REG);
  log({ step: "io", ip, ...r.io });

  const g = gate();
  r.gate = g;
  log({ step: "gate", ip, ...g });

  if (!g.blocked) {
    for (const p of shuffle(PAGES)) {
      const c = await check(chromium, p);
      r.pages.push(c);
      log({ step: "page", ...c });
      await sleep(rnd(10, 30) * 1000);
    }
    const w = await check(webkit, shuffle(PAGES)[0]);
    r.pages.push(w);
    log({ step: "page", ...w });
    r.gateEnd = gate();
    log({ step: "gate-end", ...r.gateEnd });
  }
  r.needsFresh = g.blocked || r.pages.some((p) => p.verdict !== "ok");
  fs.writeFileSync(OUT, JSON.stringify(r));
  log({ step: "done", needsFresh: r.needsFresh });
})();
