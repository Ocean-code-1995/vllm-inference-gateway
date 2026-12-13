import { expect, test, type Page } from "@playwright/test";
async function login(page: Page, key = "demo") {
  await page.goto("/console/");
  await page.getByLabel("API key").fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("org/test", { exact: true })).toBeVisible();
}
async function send(page: Page, prompt: string) {
  await page
    .getByRole("textbox", { name: "Message", exact: true })
    .fill(prompt);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}
test("example fills the draft, capacity warning preserves it, refresh clears the session", async ({
  page,
}) => {
  await login(page);
  await page.getByRole("button", { name: /Remember a detail/ }).click();
  const draft = page.getByRole("textbox", { name: "Message", exact: true });
  await expect(draft).toHaveValue(/Juniper/);
  await expect(page.locator(".turn")).toHaveCount(0);
  await draft.fill("oversize");
  await expect(page.getByRole("alert")).toContainText("3,950 / 4,096");
  await expect(
    page.getByRole("button", { name: "Send", exact: true }),
  ).toBeDisabled();
  await expect(draft).toHaveValue("oversize");
  await draft.fill("unavailable");
  await expect(page.getByRole("status")).toContainText("Count unavailable");
  await expect(page.locator("input[type=file]")).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel("API key")).toHaveValue("");
  await expect(draft).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: /Remember a detail/ }),
  ).toHaveCount(0);
});
test("unfinished Python and raw JSON preserve copy text", async ({ page }) => {
  await login(page);
  await send(page, "python");
  const code = page.locator(".answer pre code").first();
  await expect(code).toContainText("def greet(name):");
  await expect(
    page.getByRole("button", { name: "Stop", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Stop", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Copy code" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    'def greet(name):\n    return f"Hello, {name} ☕"',
  );
  await send(page, "json");
  await expect(page.locator(".answer figcaption").last()).toContainText("json");
  await page.getByRole("button", { name: "Copy code" }).last().click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    ' {\n  "temperature_c": 18\n}\n',
  );
});
test("Stop preserves the visible answer for follow-up and New chat clears history", async ({
  page,
}) => {
  await login(page);
  await send(page, "stop");
  await expect(page.locator(".answer")).toContainText("Partial reply");
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await expect(page.locator(".answer")).toContainText("Stopped");
  await expect(page.locator(".answer footer")).not.toContainText("tokens/s");
  await send(page, "continue");
  await expect(page.locator(".answer").last()).toContainText(
    '"role":"assistant","content":"Partial reply"',
  );
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.locator(".turn")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Return JSON/ })).toBeVisible();
});
test("show authentication, rate and interrupted-stream errors; allow a verified image", async ({
  page,
}) => {
  await page.goto("/console/");
  await page.getByLabel("API key").fill("wrong");
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("401");
  await login(page, "vision");
  await expect(page.getByLabel("Attach image")).toBeVisible();
  await send(page, "rate");
  await expect(page.getByRole("alert")).toContainText("429");
  await send(page, "interrupt");
  await expect(page.locator(".answer").last()).toContainText("Interrupted");
  await expect(page.getByRole("alert")).toContainText("before [DONE]");
});

test("completed replies show final runtime usage and end-to-end speed for their own turn", async ({
  page,
}) => {
  await login(page);
  await send(page, "metrics");
  await expect(page.locator(".answer small")).toHaveText("test");
  await expect(page.locator(".question")).toHaveText("metrics");
  const footers = page.locator(".answer footer");
  await expect(footers.first().locator("span")).toHaveText([
    /First text in [\d.]+ s/,
    "17 output tokens",
    /[\d.]+ tokens\/s end-to-end/,
  ]);
  await send(page, "missing usage");
  await expect(footers.last()).toContainText("Output usage unavailable");
  await expect(footers.last()).not.toContainText("tokens/s");
  await expect(footers.first()).toContainText("17 output tokens");
});

test("Chat distinguishes discovery failures and retries with the same key", async ({
  page,
}) => {
  await page.goto("/console/");
  await expect(page.getByRole("link", { name: /manage API keys/ })).toHaveCount(
    0,
  );
  const input = page.getByLabel("API key");
  await input.fill("demo");
  const connect = page.getByRole("button", { name: "Connect", exact: true });
  for (const [status, json, hint] of [
    [200, { data: [] }, "exact public model name"],
    [200, { data: {} }, "Invalid model list"],
    [403, { error: { message: "Access denied." } }, "models:read"],
    [
      503,
      { error: { message: "Gateway unavailable." } },
      "make start TARGET=apple",
    ],
    [
      503,
      {
        error: { message: "Model unavailable. Check /readyz before retrying." },
      },
      "model is not ready",
    ],
    [
      503,
      { error: { message: "Access policy unavailable." } },
      "Access policy unavailable",
    ],
  ] as const) {
    await page.route(
      "**/v1/models",
      (route) =>
        route.fulfill({
          status,
          json,
          headers: { "x-request-id": "example-id" },
        }),
      { times: 1 },
    );
    await connect.click();
    await expect(page.getByRole("alert")).toContainText(hint);
    if (status !== 200)
      await expect(page.getByRole("alert")).toContainText("example-id");
    await expect(input).toHaveValue("demo");
  }
  await page.route("**/v1/models", (route) => route.abort(), { times: 1 });
  await connect.click();
  await expect(page.getByRole("alert")).toContainText("Connection failed");
  await connect.click();
  await expect(page.getByText("org/test", { exact: true })).toBeVisible();
});

test("model changes explain how to reconnect during discovery, counting and generation", async ({
  page,
}) => {
  const unknown = {
    error: { reason: "unknown_model", message: "Unknown model." },
  };
  await page.goto("/console/");
  await page.getByLabel("API key").fill("demo");
  const connect = page.getByRole("button", { name: "Connect", exact: true });
  await page.route(
    "**/capabilities",
    (route) => route.fulfill({ status: 404, json: unknown }),
    { times: 1 },
  );
  await connect.click();
  await expect(page.getByRole("alert")).toContainText("Choose Connect again");
  await page.route(
    "**/capabilities",
    (route) => route.fulfill({ json: { model: "other", inputs: ["text"] } }),
    { times: 1 },
  );
  await connect.click();
  await expect(page.getByRole("alert")).toContainText(
    "settings for a different model",
  );
  await connect.click();
  await page.route(
    "**/token-count",
    (route) => route.fulfill({ status: 400, json: unknown }),
    { times: 1 },
  );
  const draft = page.getByRole("textbox", { name: "Message", exact: true });
  await draft.fill("Keep this draft");
  await expect(page.getByRole("status")).toContainText(
    "disconnect and reconnect",
  );
  await expect(draft).toHaveValue("Keep this draft");
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await page.route(
    "**/chat/completions",
    (route) => route.fulfill({ status: 400, json: unknown }),
    { times: 1 },
  );
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Disconnect clears this chat",
  );
});
