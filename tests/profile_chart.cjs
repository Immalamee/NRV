const { loadInterface } = require("./browser.cjs");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");
(async () => {
  const b = await chromium.launch({ channel: "msedge", headless: true });
  const p = await b.newPage();
  await p.goto(process.env.NRV_UI_TEST_URL || "http://127.0.0.1:18181");
  await loadInterface(p);
  await p.waitForTimeout(1000);
  await p.evaluate(() => openHubSection("nuclide_map"));
  await p.waitForSelector("#chartMini");
  console.log(
    await p.evaluate(() => {
      let a = {};
      for (const [n, f] of [
        ["mini", chartDrawMini],
        ["motion", chartMotionFrame],
        ["apply", hubApplyMapTransform],
      ]) {
        const t = performance.now();
        for (let i = 0; i < 5; i++) f();
        a[n] = (performance.now() - t) / 5;
      }
      return a;
    }),
  );
  await b.close();
})();
