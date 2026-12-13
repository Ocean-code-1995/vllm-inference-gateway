import { test, expect } from "@playwright/test";

test.use({ ignoreHTTPSErrors: !!process.env.TEST_OPERATOR_ORIGIN });
test("operator creates and revokes an app key outside Chat", async ({
  page,
  context,
}) => {
  const live = process.env.TEST_OPERATOR_ORIGIN;
  if (live && live !== "https://127.0.0.1:18443")
    throw new Error("Use the disposable loopback test fixture");
  const origin = live ?? "http://127.0.0.1:18764";
  if (!live) {
    await context.route("**/console/gateway-status", (route) =>
      route.fulfill({ json: { status: "offline" } }),
    );
    let signed = false;
    const accounts: object[] = [],
      keys: Record<string, unknown>[] = [];
    await context.route("**/console/{,api-keys}", async (route) => {
      const response = await route.fetch({ url: origin + "/console/" });
      await route.fulfill({
        response,
        body: (await response.text()).replace(
          "<head>",
          '<head><meta name="operator-console" content="local">',
        ),
      });
    });
    await context.route("**/manage/**", async (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith("login")) signed = true;
      if (!signed) return route.fulfill({ status: 401 });
      if (path.endsWith("model"))
        return route.fulfill({ json: { model: "org/new-model" } });
      if (path.endsWith("change")) {
        const body = route.request().postDataJSON();
        if (body.action === "create")
          accounts.push({ ...body.policy, disabled: false });
        if (body.action === "update")
          accounts[0] = { ...body.policy, disabled: false };
        if (body.action === "edit") {
          if (body.key.models.join(",") !== "org/new-model")
            return route.fulfill({ status: 400 });
          Object.assign(keys[0]!, body.key);
        }
        if (body.action === "issue") {
          keys.push({
            ...body.key,
            id: "publicid",
            created: 1,
            revoked: null,
            expires: 2100000000,
          });
          return route.fulfill({ json: { secret: "gw_fixture" } });
        }
        if (body.action === "revoke") keys[0]!.revoked = 123;
        return route.fulfill({ json: {} });
      }
      return route.fulfill({
        json: {
          csrf: "test",
          actor: "host:fixture",
          role: "platform",
          expiresIn: 1800,
          accounts,
          keys,
          usage: [],
        },
      });
    });
  }
  await page.goto(origin + "/console/");
  if (!live) {
    await expect(page.getByRole("status")).toContainText(
      "Cannot reach the inference gateway",
    );
    const popup = page.waitForEvent("popup");
    await page.getByRole("link", { name: /Create or manage API keys/ }).click();
    const tab = await popup;
    await expect(tab.getByLabel("Operator credential")).toBeVisible();
    await tab.close();
    await page.route("**/console/gateway-status", (route) =>
      route.fulfill({ json: { status: "waiting" } }),
    );
    await page.reload();
    await expect(page.getByRole("status")).toContainText("model is not ready");
  }
  await page.getByText("Operator sign-in").click();
  await page.getByLabel("Operator credential").fill("fixture-operator");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByText("Create service account").click();
  const modal = page.getByRole("dialog");
  await modal.getByLabel("Account ID").fill("documents");
  await modal.getByLabel("Owner").fill("tester");
  if (!live) {
    const picker = modal.getByRole("combobox", {
      name: "Add a deployed model",
    });
    await picker.selectOption("org/new-model");
    await expect(modal.getByLabel("Allowed models")).toHaveValue(
      "org/new-model",
    );
    await expect(picker).toBeDisabled();
    await page.route(
      "**/manage/model",
      (route) => route.fulfill({ json: { model: null } }),
      { times: 1 },
    );
    await modal.getByRole("button", { name: "Refresh" }).click();
    await expect(picker).toContainText("No ready model detected");
    await expect(modal.getByLabel("Allowed models")).toHaveValue(
      "org/new-model",
    );
  }
  await modal.getByLabel("Allowed models").fill("local-chat");
  for (const name of [
    "models:read",
    "inference:generate",
    "inference:tokenize",
  ])
    await modal.getByText(name).click();
  await modal.getByRole("button", { name: "Create service account" }).click();
  await page.getByRole("button", { name: "Create API key" }).click();
  await modal.getByLabel("Name").fill("Example");
  await modal.getByText("Playground").click();
  await modal.getByText("local-chat").click();
  if (!live)
    await expect(modal.getByRole("status")).toContainText(
      "This service account excludes that model",
    );
  if (!live) {
    await expect(
      modal.getByRole("checkbox", {
        name: /org\/new-model · Ready · Blocked by documents/,
      }),
    ).toBeDisabled();
    await expect(modal.getByRole("status")).toContainText(
      "Service accounts → documents → Edit",
    );
    await page.route(
      "**/manage/model",
      (route) => route.fulfill({ status: 503 }),
      { times: 1 },
    );
    await modal.getByRole("button", { name: "Refresh" }).click();
    await expect(modal.getByRole("alert")).toContainText("Could not check");
    await modal.getByRole("button", { name: "Refresh" }).click();
    await expect(
      modal.getByRole("checkbox", { name: /org\/new-model/ }),
    ).toBeDisabled();
    await expect(
      modal.getByRole("checkbox", { name: "local-chat" }),
    ).toBeChecked();
  }
  await modal.getByText("Create secret key").click();
  await expect(modal.getByLabel("New secret")).toHaveValue(/^gw_/);
  await modal.getByText("Done").click();
  await page.getByRole("link", { name: "Chat" }).click();
  await page.getByLabel("API key").fill("sample");
  const opened = context.waitForEvent("page");
  await page.getByText(/Create or manage API keys/).click();
  const second = await opened;
  await second.getByText("Service accounts", { exact: false }).first().click();
  await second.getByRole("button", { name: "Edit", exact: true }).click();
  const editor = second.getByRole("dialog");
  if (!live)
    await expect(editor.getByRole("status")).toContainText("org/new-model");
  if (!live) {
    const picker = editor.getByRole("combobox", {
      name: "Add a deployed model",
    });
    await picker.selectOption("org/new-model");
    await expect(editor.getByLabel("Allowed models")).toHaveValue(
      "local-chat, org/new-model",
    );
    await expect(picker).toBeDisabled();
  }
  await editor.getByLabel("Allowed models").fill("org/new-model");
  if (!live) await expect(editor.getByRole("status")).toHaveCount(0);
  await editor.getByRole("button", { name: "Edit service account" }).click();
  await expect(editor).toHaveCount(0);
  await second.getByText("Example", { exact: true }).click();
  await second.getByRole("button", { name: "Edit permissions" }).click();
  await expect(
    editor.getByRole("button", { name: "Edit permissions" }),
  ).toBeDisabled();
  if (!live)
    await expect(editor.getByRole("status")).toContainText("Select this model");
  if (!live)
    await expect(
      editor.getByRole("checkbox", { name: /org\/new-model · Ready/ }),
    ).toBeVisible();
  await editor.getByRole("checkbox", { name: "org/new-model" }).check();
  if (!live) await expect(editor.getByRole("status")).toHaveCount(0);
  await editor.getByRole("button", { name: "Edit permissions" }).click();
  await expect(editor).toHaveCount(0);
  await expect(
    second.getByText(/inference:generate.*org\/new-model/),
  ).toBeVisible();
  await second.getByText("Revoke key").click();
  await second
    .getByRole("dialog")
    .getByRole("button", { name: "Revoke key" })
    .click();
  const statusFilter = second.getByRole("combobox", { name: "Status" });
  await expect(statusFilter).toHaveValue("Not revoked");
  await expect(second.getByRole("status")).toContainText("Revoked Example");
  await expect(
    second.locator("summary").filter({ hasText: "Example" }),
  ).toHaveCount(0);
  await second.getByRole("button", { name: "View revoked keys" }).click();
  await expect(statusFilter).toHaveValue("Revoked");
  await expect(
    second.locator("summary span").filter({ hasText: "Revoked" }),
  ).toBeVisible();
  await expect(page.getByLabel("API key")).toHaveValue("sample");
  await second.getByText("Example", { exact: true }).click();
  await expect(second.getByRole("button", { name: "Revoke key" })).toHaveCount(
    0,
  );
  await statusFilter.selectOption({ label: "All statuses" });
  await expect(second.getByText("Example", { exact: true })).toBeVisible();
  await second.reload();
  await expect(statusFilter).toHaveValue("Not revoked");
  await expect(second.getByText("Example", { exact: true })).toHaveCount(0);
  await second.close();
  await page.getByRole("link", { name: "API Keys", exact: true }).click();
  await page.goBack();
  await expect(page.getByLabel("API key")).toHaveValue("sample");
});

test("read-only operators can review status, budget and audit without write controls", async ({
  page,
}) => {
  await page.route(
    "**/console/{,overview,api-keys,models,usage,audit,settings}",
    async (route) => {
      const response = await route.fetch({
        url: "http://127.0.0.1:18764/console/",
      });
      await route.fulfill({
        response,
        body: (await response.text()).replace(
          "<head>",
          '<head><meta name="operator-console" content="sso">',
        ),
      });
    },
  );
  const fixtures: Record<string, object> = {
    inventory: {
      actor: "issuer#review",
      role: "auditor",
      csrf: "fixture",
      expiresIn: 600,
      accounts: [
        {
          account: "reports",
          owner: "team",
          models: ["public"],
          scopes: ["models:read"],
          daily: 5000,
          rpm: null,
          concurrent: null,
          disabled: false,
        },
      ],
      keys: [],
      usage: [
        {
          account: "reports",
          credential: "fixture",
          charged: 238,
          last_used: 1,
          requests: 12,
          provisional: 1,
        },
      ],
    },
    status: { model: "public", status: "ready", access: false },
    audit: {
      events: [
        {
          id: 1,
          at: 1,
          actor: "issuer#admin",
          action: "issue",
          subject: "public-id",
          result: "success",
          details: { models: ["public"] },
        },
      ],
    },
    deployments: {
      profiles: [
        {
          name: "apple/site",
          checkpoint: "org/example",
          model: "public",
          revision: "abc",
          digest: "hash",
        },
      ],
      job: null,
    },
    settings: {
      policy: { admission: { max_active_generations: 4 } },
      mode: "sso",
    },
  };
  await page.route("**/manage/**", (route) =>
    route.fulfill({
      json:
        fixtures[new URL(route.request().url()).pathname.split("/").pop()!] ??
        {},
    }),
  );
  await page.goto("/console/overview");
  await expect(page.getByText("No matching key")).toBeVisible();
  await page.getByRole("link", { name: "API Keys" }).click();
  await expect(
    page.getByRole("button", { name: "Create API key" }),
  ).toBeDisabled();
  await page.getByRole("link", { name: "Deployments" }).click();
  await expect(page.getByText("apple/site", { exact: false })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Deploy profile" }),
  ).toHaveCount(0);
  await page.getByRole("link", { name: "Usage" }).click();
  await expect(page.getByRole("cell", { name: "238" })).toBeVisible();
  await page.getByRole("link", { name: "Audit log" }).click();
  await page.locator("summary").filter({ hasText: "public-id" }).click();
  await expect(page.getByText("issuer#admin")).toBeVisible();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByText(/max_active_generations/)).toBeVisible();
  await page.route("**/manage/inventory", (route) =>
    route.fulfill({ status: 401 }),
  );
  await page.reload();
  await expect(
    page.getByRole("link", { name: "Sign in with your organization" }),
  ).toHaveAttribute("href", "/manage/oidc/login");
  await expect(page.getByLabel("Operator credential")).toHaveCount(0);
});
