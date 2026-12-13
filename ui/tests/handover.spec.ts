import { test, expect } from "@playwright/test";

test("one-time link opens an independent recipient view and never replays", async ({
  page,
  browser,
}) => {
  const live = process.env.TEST_OPERATOR_ORIGIN;
  if (live && live !== "https://127.0.0.1:18443")
    throw new Error("Use the disposable operator fixture");
  const origin = live ?? "http://127.0.0.1:18764";
  const recipient = await browser.newPage({
    ignoreHTTPSErrors: true,
    viewport: { width: 375, height: 760 },
  });
  let collected = false;
  const token = "a".repeat(43);
  const key = {
    name: "agent-prod",
    account: "agent",
    days: 90,
    models: ["local-chat"],
    scopes: ["models:read", "inference:generate", "inference:tokenize"],
  };
  const expires = Math.floor(Date.now() / 1000) + 900;
  let link = origin + "/collect/#" + token;
  if (!live) {
    await recipient.route("**/collect/", async (route) => {
      const response = await route.fetch({ url: origin + "/console/" });
      await route.fulfill({
        response,
        body: (await response.text()).replace(
          "<head>",
          '<head><meta name="collection-page">',
        ),
      });
    });
    await recipient.route("**/collect/{preview,claim}", async (route) => {
      const req = route.request();
      expect(req.postDataJSON().token).toBe(token);
      if (collected) return route.fulfill({ status: 404 });
      if (req.url().endsWith("/claim")) collected = true;
      return route.fulfill({
        json: {
          key,
          expires,
          collection: "public",
          daily: 10000,
          rpm: null,
          concurrent: null,
          endpoint: "https://site.test/v1",
          ...(collected ? { secret: "gw_test_only" } : {}),
        },
      });
    });
  } else {
    await page.goto(origin + "/console/");
    await page.getByText("Operator sign-in").click();
    await page.getByLabel("Operator credential").fill("fixture-operator");
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.getByText("Create service account").click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Account ID").fill(key.account);
    await dialog.getByLabel("Owner").fill("test");
    await dialog.getByLabel("Allowed models").fill("local-chat");
    for (const scope of key.scopes) await dialog.getByText(scope).click();
    await dialog
      .getByRole("button", { name: "Create service account" })
      .click();
    await page.getByRole("button", { name: "Create API key" }).click();
    await dialog.getByLabel("Name").fill(key.name);
    await dialog.getByText("Playground").click();
    await dialog.getByText("local-chat").click();
    await dialog.getByLabel("Delivery method").selectOption("link");
    await dialog.getByText("Create collection link").click();
    link = await dialog
      .getByLabel("Collection link", { exact: true })
      .inputValue();
    await dialog.getByText("Copy handover details").click();
    const summary = await page.evaluate(() => navigator.clipboard.readText());
    expect(summary).toContain(key.account);
    expect(summary.includes(link.split("#")[1]!)).toBe(false);
    await dialog.getByText("Done").click();
    await expect(page.getByText(/Pending collections/)).toBeVisible();
  }
  if (!live) await recipient.clock.install();
  await recipient.goto(link);
  await expect(recipient.getByText("Your access is ready")).toBeVisible();
  expect(new URL(recipient.url()).hash).toBe("");
  await expect(recipient.getByRole("navigation")).toHaveCount(0);
  await recipient.getByRole("button", { name: "Collect API key" }).click();
  await expect(recipient.getByLabel("New secret")).toHaveValue(/^gw_/);
  await recipient.getByText(".env", { exact: true }).click();
  await expect(recipient.locator("pre")).toContainText("<provided-separately>");
  expect(
    await recipient.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375);
  if (live) await recipient.getByText("Finish", { exact: true }).click();
  else await recipient.clock.fastForward(121000);
  await expect(recipient.getByLabel("New secret")).toHaveCount(0);
  await recipient.goto(link);
  await expect(recipient.getByText("Collection unavailable")).toBeVisible();
  await recipient.close();
  if (live) {
    await page.getByRole("button", { name: "Refresh" }).click();
    await expect(page.getByText(/Collection history/)).toBeVisible();
    await expect(
      page.locator("summary").filter({ hasText: key.name }),
    ).toBeVisible();
  }
});
test.use({ ignoreHTTPSErrors: true });
