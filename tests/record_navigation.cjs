const { loadInterface } = require("./browser.cjs");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright"),
  fs = require("fs");
(async () => {
  const b = await chromium.launch({ channel: "msedge", headless: true });
  const p = await b.newPage({ viewport: { width: 1280, height: 900 } });
  await p.goto(process.env.NRV_UI_TEST_URL || "http://127.0.0.1:18181");
  await loadInterface(p);
  await p.waitForTimeout(1000);
  await p.evaluate(() => openHubSection("nuclide_map"));
  await p.waitForSelector("#chartMini");
  const dir = "test-results/nuclide-map/navigation-frames";
  fs.mkdirSync(dir, { recursive: true });
  const c = await p.context().newCDPSession(p);
  let n = 0;
  const stamps = [];
  c.on("Page.screencastFrame", async (e) => {
    fs.writeFileSync(`${dir}/${String(n++).padStart(5, "0")}.jpg`, Buffer.from(e.data, "base64"));
    stamps.push(e.metadata.timestamp);
    await c.send("Page.screencastFrameAck", { sessionId: e.sessionId });
  });
  await c.send("Page.startScreencast", { format: "jpeg", quality: 85, maxWidth: 1280, maxHeight: 900 });
  await p.evaluate(() => {
    chartMode("mass");
    chartCoordinates("az");
  });
  await p.waitForTimeout(1200);
  await p.locator("#chartZ").fill("92");
  await p.locator("#chartA").fill("238");
  await p.evaluate(() => chartSearch());
  await p.waitForTimeout(1400);
  await c.send("Page.stopScreencast");
  fs.writeFileSync(
    dir + "/frames.txt",
    stamps
      .map(
        (t, i) =>
          `file '${String(i).padStart(5, "0")}.jpg'\nduration ${i + 1 < stamps.length ? Math.max(0.01, stamps[i + 1] - t) : 0.2}`,
      )
      .join("\n"),
  );
  console.log("recorded", n);
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
