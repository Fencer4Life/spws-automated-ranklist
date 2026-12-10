// Bot-check experiment 2. Read only: GET of public pages; telemetry blocked.
// One job = one GitHub machine. It scores 5 strategies:
//   S1 fresh machine, S2 quorum      -> from the block rate over all jobs
//   S3 gate first                    -> does a machine that passes the curl gate ever fail later?
//   S4 split (github.io reads PROD)  -> does a blocked machine still check our code?
//   S5 random order + waits          -> does a blocked machine pass later, in random order?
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

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rnd = (a, b) => a + Math.floor(Math.random() * (b - a + 1));
const shuffle = (xs) => xs.map((x) => [Math.random(), x]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
const T0 = Date.now();
const log = (o) => console.log("PROBE " + JSON.stringify({ t: Math.round((Date.now() - T0) / 1000), ...o }));
const isBot = (server, title) => /openresty/i.test(server || "") || /Proszę czekać|One moment, please/i.test(title || "");

function curlGate(url) {
  let out = "";
  try {
    out = execFileSync("curl", ["-s", "--compressed", "--max-time", "30", "-D", "-", "-A", UA,
      "-H", "Accept-Language: pl-PL,pl;q=0.9", url], { encoding: "utf8", maxBuffer: 1 << 24 });
  } catch (e) { out = String(e.stdout || ""); }
  const status = (out.match(/^HTTP\/[\d.]+ (\d+)/m) || [])[1];
  const server = ((out.match(/^server: *(.*)$/im) || [])[1] || "").trim();
  const title = ((out.match(/<title>([^<]*)/i) || [])[1] || "").trim();
  return { status, server, title, blocked: isBot(server, title) };
}

async function browserCheck(type, page) {
  const browser = await type.launch();
  const ctx = await browser.newContext();
  for (const p of ["**/rest/v1/rpc/fn_telemetry_record*", "**/rest/v1/rpc/fn_telemetry_ping*"]) {
    await ctx.route(p, (r) => r.abort("blockedbyclient"));
  }
  const pg = await ctx.newPage();
  const t = Date.now();
  let status = null, server = null, n = 0, err = null;
  try {
    const resp = await pg.goto(page.url, { waitUntil: "load", timeout: 45000 });
    status = resp && resp.status();
    server = resp && resp.headers()["server"];
    const end = Date.now() + 30000;
    while (Date.now() < end) {
      n = await page.content(pg).count().catch(() => 0);
      if (n > 0) break;
      await sleep(1000);
    }
  } catch (e) { err = String(e.message || e).slice(0, 120); }
  const title = await pg.title().catch(() => "");
  await browser.close();
  const blocked = isBot(server, title);
  return { status, server, title: title.slice(0, 40), data: n > 0, blocked, ms: Date.now() - t, err,
    verdict: n > 0 ? "ok" : blocked ? "not-seen" : "BROKEN?" };
}

(async () => {
  await sleep(rnd(0, 45) * 1000); // the jobs do not start in the same second
  let ip = "unknown";
  try { ip = execFileSync("curl", ["-s", "--max-time", "10", "https://api.ipify.org"], { encoding: "utf8" }).trim(); } catch {}
  log({ step: "address", ip, runner: process.env.RUNNER_NAME });

  const gate = curlGate(PAGES[0].url);
  log({ step: "gate", ...gate });

  if (gate.blocked) {
    // S4: our code and the PROD database through github.io, on a blocked machine.
    log({ step: "S4-io", ...(await browserCheck(chromium, REG)) });
    log({ step: "confirm-wp-chromium", page: "ranklist", ...(await browserCheck(chromium, PAGES[0])) });
    // S5: the same machine later, the 4 pages in a random order, random gaps.
    for (const at of [60, 180, 360, 600]) {
      const wait = at * 1000 + rnd(-20, 20) * 1000 - (Date.now() - T0);
      if (wait > 0) await sleep(wait);
      for (const p of shuffle(PAGES)) {
        log({ step: "S5-retry", after_s: at, page: p.name, ...curlGate(p.url) });
        await sleep(rnd(3, 12) * 1000);
      }
    }
  } else {
    // S3: after a passed gate, the browsers, pages in a random order with random gaps.
    for (const p of shuffle(PAGES)) {
      log({ step: "S3-chromium", page: p.name, ...(await browserCheck(chromium, p)) });
      await sleep(rnd(10, 30) * 1000);
    }
    for (const p of shuffle(PAGES).slice(0, 2)) {
      log({ step: "S3-webkit", page: p.name, ...(await browserCheck(webkit, p)) });
      await sleep(rnd(10, 30) * 1000);
    }
    log({ step: "S4-io", ...(await browserCheck(chromium, REG)) });
    log({ step: "gate-end", ...curlGate(PAGES[0].url) });
  }
})();
