// Bot-check probe, browser part. Read only: it opens one public PROD page.
// The same check as the live check (frontend/live/public-pages.live.spec.ts):
// a new context, telemetry blocked, goto with waitUntil 'load', then the rows
// of spws-ranklist must arrive in 30 s.
const { chromium, webkit } = require(require.resolve("playwright", { paths: [process.cwd() + "/frontend"] }));

const PAGE = "https://weteraniszermierki.pl/ranking/";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function probe(name, type) {
  const browser = await type.launch();
  const context = await browser.newContext();
  for (const p of ["**/rest/v1/rpc/fn_telemetry_record*", "**/rest/v1/rpc/fn_telemetry_ping*"]) {
    await context.route(p, (route) => route.abort("blockedbyclient"));
  }
  const page = await context.newPage();
  const bad = [];
  let wpRequests = 0;
  page.on("response", (r) => {
    const u = new URL(r.url());
    if (u.host === "weteraniszermierki.pl") wpRequests += 1;
    if (r.status() >= 400) bad.push(`${r.status()} ${r.headers()["server"] || "-"} ${u.host}${u.pathname}`);
  });
  const t0 = Date.now();
  let status = null, server = null, error = null, rows = 0;
  try {
    const resp = await page.goto(PAGE, { waitUntil: "load", timeout: 45000 });
    status = resp && resp.status();
    server = resp && resp.headers()["server"];
    const end = Date.now() + 30000;
    while (Date.now() < end) {
      rows = await page.locator("spws-ranklist tbody tr").count();
      if (rows > 0) break;
      await sleep(1000);
    }
  } catch (e) {
    error = String(e.message || e).slice(0, 160);
  }
  const info = await page.evaluate(() => ({
    title: document.title,
    webdriver: navigator.webdriver,
    challenge: /One moment, please/i.test(document.title) || /being verified/i.test(document.body ? document.body.innerText : ""),
  })).catch(() => ({}));
  const cookies = (await context.cookies()).map((c) => c.name);
  console.log("PROBE " + JSON.stringify({ step: name, status, server, rows, dataArrived: rows > 0, ms: Date.now() - t0, ...info, cookies, wpRequests, bad: bad.slice(0, 8), error }));
  await browser.close();
}

(async () => {
  await probe("chromium", chromium);
  await sleep(20000);
  await probe("webkit", webkit);
})();
