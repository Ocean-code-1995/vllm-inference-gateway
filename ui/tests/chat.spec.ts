import { expect, test, type Page } from "@playwright/test";
async function login(page: Page, key = "demo") {
  await page.goto("/console/");
  await page.getByLabel("Gateway key").fill(key);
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
  await expect(page.getByLabel("Gateway key")).toHaveValue("");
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
  await page.getByLabel("Gateway key").fill("wrong");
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
