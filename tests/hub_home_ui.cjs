const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

async function main() {
  const url = process.env.NRV_UI_TEST_URL;
  assert.ok(url, "Use an isolated DEV instance.");
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const failures = [];
    const posts = [];
    page.on("pageerror", (error) => failures.push(error.message));
    const deferred = () => {
      let release;
      const ready = new Promise((resolve) => {
        release = resolve;
      });
      return { ready, release };
    };
    const old = deferred(),
      upload = deferred(),
      job = deferred(),
      resizeReply = deferred();
    const fixture = {
      source_id: "test",
      energy_mev: 5,
      angle_frame: "cm",
      y_unit: "mb/sr",
      points: [
        { angle_deg: 20, value: 2 },
        { angle_deg: 40, value: 1 },
      ],
    };
    const answer =
      String.raw`### Uranium-238

The ground state is $J^\pi=0^+$.

| Quantity | Value |
|---|---|
| Proton number | 92 |

\[
T_{1/2} = 4.468 \times 10^9\text{ years}
\]

` + "This paragraph is long enough to test reading position and wrapping across viewports. ".repeat(22);
    const send = (route, json) => route.fulfill({ json }).catch(() => {});
    await page.route("**/api/hub/ask", async (route) => {
      const payload = route.request().postDataJSON();
      posts.push(payload);
      if (payload.query === "old request") {
        await old.ready;
        return send(route, { answer: "Late old answer" });
      }
      if (payload.query === "running job")
        return send(route, { answer: "Calculation started", job_id: "HUB-HOME" });
      if (payload.query === "resize request") await resizeReply.ready;
      return send(route, {
        answer,
        model_answer: true,
        response_meta: { model_elapsed_ms: 1200 },
        data: { datasets: [fixture] },
        section: { id: "elastic", title: "Elastic" },
      });
    });
    await page.route("**/api/hub/upload", async (route) => {
      await upload.ready;
      return send(route, { frame: fixture });
    });
    await page.route("**/api/jobs/HUB-HOME?summary=true", async (route) => {
      await job.ready;
      return send(route, { status: "failed", error: "Late calculation error" });
    });
    await page.goto(url);
    await loadInterface(page);
    const input = page.locator("#hubInput");
    const feed = page.locator("#hubMessages");
    const newChat = page.locator("#hubNewChat");
    await input.waitFor();
    assert.equal(await page.locator("#hubContext,.hub-chat-head").count(), 0);
    assert.equal(await page.locator(".hub-composer #hubAttach,.hub-composer #hubFileUnit").count(), 2);
    const resize = async (width, height) => {
      await page.setViewportSize({ width, height });
      return page.evaluate(async () => {
        for (let i = 0; i < 2; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
        const field = document.querySelector("#hubInput");
        const feed = document.querySelector("#hubMessages");
        return {
          feed: feed.clientHeight,
          bottom: Math.round(field.getBoundingClientRect().bottom),
          fits: document.documentElement.scrollWidth <= innerWidth,
          contentFits:
            document.querySelector(".app-content").scrollWidth <=
            document.querySelector(".app-content").clientWidth,
        };
      });
    };
    const sizes = [
      [1920, 1080],
      [1440, 1080],
      [1440, 900],
      [1440, 768],
      [1366, 768],
      [1024, 600],
      [390, 844],
    ];
    const timings = {};
    for (const [width, height] of sizes) {
      const data = (timings[width + "x" + height] = await resize(width, height));
      assert.ok(
        data.fits && data.contentFits && data.bottom <= height && data.feed > 120,
        JSON.stringify(data),
      );
    }
    assert.ok(timings["1440x1080"].feed - timings["1440x768"].feed > 240);
    assert.ok(timings["390x844"].feed > 450, "The mobile chat must use the available height.");
    const output = process.env.NRV_UI_SCREENSHOTS;
    if (output) fs.mkdirSync(output, { recursive: true });
    const shot = (name) => output && page.screenshot({ path: path.join(output, name + ".png") });
    await resize(1440, 900);
    await page.evaluate(() => {
      if (state.lang !== "ru") toggleLanguage();
    });
    await shot("desktop-empty-ru");
    assert.equal(
      await page.locator(".hub-side,.hub-quick,.hub-toolbar [aria-controls=hubDrawer]").count(),
      0,
    );
    const sections = page.locator("#tabs #nrvSectionsNavButton");
    const map = page.locator("#tabs #nrvMapNavButton");
    assert.equal(await map.evaluate((button) => button.nextElementSibling.id), "nrvAlphaNavButton");
    await page.locator("#hubDrawerScroll button").first().waitFor({ state: "attached" });
    for (const lang of ["ru", "en"]) {
      await page.evaluate((lang) => {
        if (state.lang !== lang) toggleLanguage();
      }, lang);
      await sections.click();
      assert.equal(await sections.getAttribute("aria-expanded"), "true");
      assert.deepEqual(
        await page
          .locator("#hubDrawerScroll button")
          .evaluateAll((buttons) => buttons.map((button) => button.dataset.arg)),
        [
          "nuclide_map",
          "alpha_decay",
          "beta_decay",
          "elastic",
          "inelastic",
          "transfer",
          "experimental_data",
          "agent_trace",
          "modules",
          "knowledge",
        ],
      );
      if (lang === "ru") {
        await page
          .locator("#hubDrawer")
          .evaluate((drawer) => Promise.all(drawer.getAnimations().map((a) => a.finished)));
        await shot("sections-ru");
      }
      await page.keyboard.press("Escape");
      assert.equal(await sections.getAttribute("aria-expanded"), "false");
    }
    await map.click();
    await page.locator("#hubMapViewport").waitFor();
    assert.ok(await map.evaluate((button) => button.classList.contains("active")));
    await page.locator("#nrvHomeNavButton").click();
    for (const key of ["alpha", "beta"]) {
      await page.locator(`#tabs [data-i18n="nav_${key}_decay"]`).click();
      await page.locator(`#${key}Notation`).waitFor();
      await page.locator("#nrvHomeNavButton").click();
    }
    const submit = async (text) => {
      const sent = page.waitForRequest(
        (req) => req.url().endsWith("/api/hub/ask") && req.postDataJSON().query === text,
      );
      await input.fill(text);
      await input.press("Enter");
      await sent;
    };
    const acceptReset = async () => {
      page.once("dialog", (dialog) => dialog.accept());
      await newChat.click();
      await page.locator(".hub-chat-empty").waitFor();
    };
    await input.fill("draft");
    page.once("dialog", (dialog) => dialog.dismiss());
    await newChat.click();
    assert.equal(await input.inputValue(), "draft");
    await submit("old request");
    await page.locator(".hub-thinking").waitFor();
    const uploaded = page.waitForRequest("**/api/hub/upload");
    await page
      .locator("#hubAttachment")
      .setInputFiles({ name: "old.csv", mimeType: "text/csv", buffer: Buffer.from("angle,value\n20,2") });
    await uploaded;
    await acceptReset();
    assert.equal(await page.evaluate(() => sessionStorage.getItem("nrv_hub_messages")), null);
    assert.equal(await input.evaluate((node) => node === document.activeElement), true);
    old.release();
    upload.release();
    await submit("new request");
    await page.locator(".hub-answer h3").waitFor();
    assert.deepEqual(posts.at(-1).history, []);
    assert.deepEqual(posts.at(-1).context, {});
    assert.equal(await page.getByText(/Late old answer|old.csv|Imported points/).count(), 0);
    const observedJob = page.waitForRequest("**/api/jobs/HUB-HOME?summary=true");
    await submit("running job");
    assert.deepEqual(
      posts
        .at(-1)
        .history.filter((message) => message.role === "user")
        .map((message) => message.content),
      ["new request"],
    );
    await page.getByText("Calculation started", { exact: true }).waitFor();
    await observedJob;
    await acceptReset();
    await submit("resize request");
    const pending = page.locator(".hub-thinking");
    await pending.waitFor();
    for (let i = 0; i < 20; i++) {
      const [w, h] = sizes[i % sizes.length];
      assert.ok((await resize(w, h)).contentFits);
      assert.equal(await pending.count(), 1);
    }
    // Масштаб 125% и 200%, затем экранная клавиатура
    for (const [w, h] of [
      [1152, 720],
      [720, 450],
      [390, 480],
    ]) {
      const data = await resize(w, h);
      assert.ok(data.fits && data.contentFits && data.bottom <= h, JSON.stringify(data));
    }
    const before = posts.length;
    job.release();
    resizeReply.release();
    await page.locator(".hub-answer h3").waitFor();
    await page.waitForFunction(() => state.activeOpticalJob !== "HUB-HOME");
    assert.equal(posts.length, before);
    assert.equal(await page.getByText("Late calculation error").count(), 0);
    await resize(1440, 900);
    assert.ok(await feed.evaluate((node) => node.scrollHeight - node.clientHeight - node.scrollTop < 24));
    await shot("desktop-graph-en");
    await feed.evaluate((node) => {
      node.scrollTop = 0;
    });
    await shot("desktop-chat-en");
    await resize(390, 844);
    await feed.evaluate((node) => {
      node.scrollTop = 0;
    });
    await shot("mobile-chat-en");
    await page.evaluate(() => toggleLanguage());
    await shot("mobile-chat-ru");
    await page.evaluate(() => toggleLanguage());
    await resize(1440, 768);
    await feed.evaluate((node) => {
      node.scrollTop = 0;
    });
    await resize(1440, 900);
    assert.ok(await feed.evaluate((node) => node.scrollTop < 24));
    await acceptReset();
    await page.reload();
    await loadInterface(page);
    await page.locator(".hub-chat-empty").waitFor();
    await submit("after reload");
    assert.deepEqual(posts.at(-1).history, []);
    assert.deepEqual(posts.at(-1).context, {});
    assert.deepEqual(failures, []);
    if (output) fs.writeFileSync(path.join(output, "measurements.json"), JSON.stringify(timings, null, 2));
    console.log(timings);
    console.log("Hub layout, localization and context reset passed.");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
