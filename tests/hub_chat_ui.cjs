const { loadInterface } = require("./browser.cjs");
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require(process.env.NRV_PLAYWRIGHT_MODULE || "playwright");

const answer = String.raw`### Свойства урана-238

**Изотоп:** $^{238}\text{U}$. Его атомный номер \(Z=92\).

1. **Период полураспада:** $T_{1/2}\approx 4{,}468\times 10^9\text{ лет}$.
2. **Распад:** $\alpha$-распад.

| Величина | Значение |
|---|---|
| Доля | $\approx 99{,}2745\%$ |

$$
\lambda=\frac{\ln 2}{T_{1/2}}
$$

\[
E = mc^2
\]
`;

async function main() {
  assert.ok(process.env.NRV_UI_TEST_URL, "Use an isolated DEV instance.");
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
    const errors = [];
    let posts = 0;
    let allowReply;
    const delayed = new Promise((resolve) => {
      allowReply = resolve;
    });
    let finishJob;
    const jobFinished = new Promise((resolve) => {
      finishJob = resolve;
    });
    let releaseLateReply;
    const lateReply = new Promise((resolve) => {
      releaseLateReply = resolve;
    });
    const frame = {
      source_id: "fixture",
      energy_mev: 5,
      angle_frame: "cm",
      y_unit: "mb/sr",
      points: [
        { angle_deg: 20, value: 2, uncertainty: null, uncertainty_percent: 5 },
        { angle_deg: 40, value: 1 },
      ],
    };
    page.on("pageerror", (error) => errors.push(error.message));
    await page.route("**/api/jobs/HUB-FIXTURE?summary=true", async (route) => {
      await jobFinished;
      return route.fulfill({ json: { status: "failed", error: "Calculation fixture failed" } });
    });
    await page.route("**/api/hub/upload", (route) => route.fulfill({ json: { frame } }));
    await page.route("**/api/hub/ask", async (route) => {
      posts++;
      const request = route.request().postDataJSON();
      assert.ok(request.history.every((m) => typeof m.content === "string"));
      if (request.query === "network failure") return route.abort();
      if (request.query === "server failure")
        return route.fulfill({ status: 500, json: { detail: "Server fixture failed" } });
      if (request.query === "late result") {
        await lateReply;
        return route.fulfill({ json: { answer: "Stale fixture response" } }).catch(() => {});
      }
      if (request.query === "background result")
        return route.fulfill({
          json: {
            answer: "Model answer before calculation",
            model_answer: true,
            response_meta: { model_elapsed_ms: 700 },
            job_id: "HUB-FIXTURE",
          },
        });
      if (request.query === "reference result")
        return route.fulfill({
          json: {
            answer: "Reference data",
            section: { id: "elastic", title: "Elastic" },
            data: { datasets: [frame] },
          },
        });
      await delayed;
      return route.fulfill({
        json: { answer, model_answer: true, response_meta: { model_elapsed_ms: 3200 } },
      });
    });
    await page.goto(process.env.NRV_UI_TEST_URL);
    await loadInterface(page);
    await page.locator("#hubInput").waitFor();
    await page.evaluate(() => {
      if (state.lang !== "ru") toggleLanguage();
    });
    const input = page.locator("#hubInput");
    await input.fill("Свойства U-238");
    await input.press("Enter");
    await page.locator(".hub-thinking").waitFor();
    assert.equal(await page.locator(".hub-thinking").innerText(), "Думаю…");
    assert.equal(
      await page.locator(".hub-thinking").evaluate((node) => getComputedStyle(node).animationName),
      "none",
    );
    const slot = await page.locator(".hub-thinking").evaluateHandle((node) => node.parentElement);
    await input.fill("duplicate");
    await input.press("Enter");
    assert.equal(posts, 1);
    await input.fill("");
    assert.ok(!(await page.evaluate(() => sessionStorage.getItem("nrv_hub_messages"))).includes("pending"));
    if (process.env.NRV_UI_SCREENSHOTS) {
      await page
        .locator(".hub-chat")
        .screenshot({ path: path.join(process.env.NRV_UI_SCREENSHOTS, "thinking.png") });
    }
    allowReply();
    await page.locator(".hub-response-divider").waitFor();
    assert.equal(
      await slot.evaluate((node) => node.querySelector(".hub-response-time").textContent),
      "Время ответа модели: 3,2 с",
    );
    assert.equal(await page.locator(".hub-answer h3").innerText(), "Свойства урана-238");
    assert.equal(await page.locator(".hub-answer .katex").count(), 7);
    assert.equal(await page.locator(".hub-answer math").count(), 7);
    assert.equal(await page.locator(".hub-answer table").count(), 1);
    assert.equal(await page.locator(".hub-math-fallback").count(), 0);
    await page.evaluate(() => document.fonts.ready);
    if (process.env.NRV_UI_SCREENSHOTS) {
      await page
        .locator(".hub-chat")
        .screenshot({ path: path.join(process.env.NRV_UI_SCREENSHOTS, "answer.png") });
    }
    await page.evaluate(() => toggleLanguage());
    assert.equal(await page.locator(".hub-response-time").innerText(), "Model response time: 3.2 s");
    await input.fill("network failure");
    await input.press("Enter");
    await page.waitForFunction(() => !document.querySelector("#hubSend").disabled);
    assert.equal(await page.locator(".hub-thinking").count(), 0);
    await input.fill("server failure");
    await input.press("Enter");
    await page.getByText("Server fixture failed", { exact: true }).waitFor();
    await page.waitForFunction(() => !document.querySelector("#hubSend").disabled);
    await page.clock.install();
    await input.fill("late result");
    await Promise.all([
      page.waitForRequest((request) => request.url().endsWith("/api/hub/ask")),
      input.press("Enter"),
    ]);
    await page.clock.fastForward(181000);
    await page.getByText("Request cancelled or timed out.", { exact: true }).waitFor();
    await input.fill("reference result");
    await input.press("Enter");
    const preview = page.locator(".hub-msg details .chart");
    await preview.waitFor();
    assert.equal(await preview.locator(".chart-error-bar").count(), 1);
    assert.match(await preview.locator("circle title").first().textContent(), /± 0\.1/);
    assert.match(await preview.locator("circle title").last().textContent(), /uncertainty not reported/);
    await preview.click();
    await page.locator("#chartModalContent .chart-error-bar").waitFor();
    await page.keyboard.press("Escape");
    releaseLateReply();
    assert.equal(await page.getByText("Stale fixture response", { exact: true }).count(), 0);
    assert.equal(await page.locator(".hub-msg").last().locator(".hub-response-time").count(), 0);
    await page.locator(".hub-msg details summary").click();
    await page.evaluate(() => renderHubMessages());
    assert.equal(await page.locator(".hub-msg details").evaluate((node) => node.open), false);
    assert.equal(await page.locator(".hub-msg button[data-hub-action=section]").count(), 1);
    await input.fill("background result");
    await input.press("Enter");
    const calculation = page.locator(".hub-msg").filter({ hasText: "Model answer before calculation" });
    await calculation.waitFor();
    assert.equal(await calculation.locator(".hub-response-time").innerText(), "Model response time: 0.7 s");
    await page
      .locator("#hubAttachment")
      .setInputFiles({ name: "fixture.csv", mimeType: "text/csv", buffer: Buffer.from("angle,value\n20,2") });
    await page.getByText("Imported points: 2 · mb/sr", { exact: true }).waitFor();
    finishJob();
    await calculation.getByText("Calculation fixture failed", { exact: true }).waitFor();
    await page.waitForFunction(() => !document.querySelector("#hubSend").disabled);
    assert.equal(await calculation.locator(".hub-response-time").innerText(), "Model response time: 0.7 s");
    await page.reload();
    await loadInterface(page);
    await page.locator(".hub-response-time").first().waitFor();
    assert.equal(await page.locator(".hub-answer math").count(), 7);
    assert.equal(await page.locator(".hub-thinking").count(), 0);

    const safe = await page.evaluate(() => {
      const div = document.createElement("div");
      div.innerHTML = nrvRenderHubAnswer(
        [
          "Prices $5 and $10, escaped \\$4.",
          "Code: \x60$x$\x60",
          "\\[\\unknownCommand{x}\\]",
          "<img src=x onerror=alert(1)> [unsafe](javascript:alert(1))",
          "![remote](https://example.invalid/image.png)",
        ].join("\n\n"),
      );
      const katex = globalThis.katex;
      globalThis.katex = null;
      const fallback = nrvRenderHubAnswer("**original**\n$z$");
      globalThis.katex = katex;
      return {
        text: div.textContent,
        math: div.querySelectorAll("math").length,
        code: div.querySelector("p code").textContent,
        malformed: div.querySelector(".hub-math-fallback").textContent,
        dangerous: !!div.querySelector("img,[onerror],a"),
        fallback,
      };
    });
    assert.equal(safe.math, 0);
    assert.equal(safe.code, "$x$");
    assert.match(safe.text, /Prices \$5 and \$10, escaped \$4/);
    assert.match(safe.malformed, /unknownCommand/);
    assert.equal(safe.dangerous, false);
    assert.match(safe.fallback, /\*\*original\*\*\n\$z\$/);
    await page.setViewportSize({ width: 480, height: 900 });
    await page.evaluate(() => document.fonts.ready);
    assert.ok(
      await page.locator(".hub-messages").evaluate((node) => node.scrollWidth <= node.clientWidth + 1),
    );
    assert.ok(
      await page.evaluate(() => {
        const bubble = document.createElement("div");
        bubble.className = "hub-msg";
        const body = document.createElement("div");
        body.className = "hub-answer hub-answer--rich";
        body.innerHTML = nrvRenderHubAnswer(
          `$$${Array(60).fill("x^2").join("+")}$$\n\n| ${"Header | ".repeat(20)}\n| ${"--- | ".repeat(20)}\n| ${"Value | ".repeat(20)}`,
        );
        bubble.append(body);
        document.querySelector(".hub-messages").append(bubble);
        const scrollers = [body.querySelector(".katex-display"), body.querySelector("table")];
        const bounded = scrollers.every(
          (node) => node.scrollWidth > node.clientWidth && getComputedStyle(node).overflowX === "auto",
        );
        bubble.remove();
        return bounded;
      }),
    );
    if (process.env.NRV_UI_SCREENSHOTS) {
      await page.locator(".hub-answer h3").scrollIntoViewIfNeeded();
      await page
        .locator(".hub-chat")
        .screenshot({ path: path.join(process.env.NRV_UI_SCREENSHOTS, "narrow.png") });
    }
    assert.deepEqual(errors, []);
    for (const blocked of [/\/katex\.min\.css\?/, /\/fonts\/KaTeX_.*\.(woff2?|ttf)$/]) {
      const fallbackPage = await browser.newPage();
      await fallbackPage.addInitScript(
        (source) =>
          sessionStorage.setItem(
            "nrv_hub_messages",
            JSON.stringify([{ role: "assistant", content: source }]),
          ),
        answer,
      );
      await fallbackPage.route(blocked, (route) => route.abort());
      await fallbackPage.goto(process.env.NRV_UI_TEST_URL);
      await loadInterface(fallbackPage);
      const original = fallbackPage.locator(".hub-answer-plain");
      await original.waitFor();
      assert.equal(await original.textContent(), answer);
      await fallbackPage.close();
    }
    console.log(
      "Hub chat passed: render, pending, timing, errors, history, datasets, upload, background job and narrow layout.",
    );
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
