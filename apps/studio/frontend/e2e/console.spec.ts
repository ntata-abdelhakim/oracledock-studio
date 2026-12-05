import { expect, test } from "@playwright/test";

// Browser-level acceptance against the running console. Every assertion reads
// live state; no lifecycle action is executed and no test destroys data.

test("overview renders live platform state", async ({ page, request }) => {
  const statusResponse = await request.get("/api/status", { timeout: 60_000 });
  expect(statusResponse.ok()).toBeTruthy();
  const status = await statusResponse.json();
  expect(status.container.health).toBe("healthy");
  expect(status.database.connected).toBe(true);

  await page.goto("/");
  await expect(page.getByRole("heading", { name: /live database/i })).toBeVisible();
  await expect(page.getByText(/acceptance/i).first()).toBeVisible();
  await expect(page.locator(".hero-mark")).toHaveText("26ai");
});

test("overview shows read-only component health", async ({ page, request }) => {
  const healthResponse = await request.get("/api/health", { timeout: 60_000 });
  expect(healthResponse.ok()).toBeTruthy();
  const health = await healthResponse.json();
  expect(Array.isArray(health.checks)).toBeTruthy();
  expect(health.checks.length).toBeGreaterThan(0);
  expect(["pass", "warn", "fail", "unknown"]).toContain(health.overall);

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "System health" })).toBeVisible();
  await expect(page.getByTestId("health-check").first()).toBeVisible();
  await expect(page.getByText(/Read-only component checks/)).toBeVisible();
});

test("theme toggle switches light and dark", async ({ page }) => {
  await page.goto("/");
  const root = page.locator("html");
  const startedDark = await root.evaluate((element) => element.classList.contains("dark"));
  const buttonName = startedDark ? "Switch to light theme" : "Switch to dark theme";
  await page.getByRole("button", { name: buttonName }).click();
  await expect
    .poll(() => root.evaluate((element) => element.classList.contains("dark")))
    .toBe(!startedDark);
  const metaColor = await page.locator('meta[name="theme-color"]').getAttribute("content");
  expect(metaColor).toBe(startedDark ? "#f3f5f6" : "#070b0f");
});

test("Ctrl K opens the command palette and navigates", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();
  await palette.getByPlaceholder("Jump to a page or run an action...").fill("settings");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
});

test("schema explorer loads real tables and constraints", async ({ page }) => {
  await page.goto("/schema");
  await expect(page.getByRole("heading", { name: "Schema explorer" })).toBeVisible();
  await expect(page.getByText(/5 tables/)).toBeVisible();
  await page.getByRole("button", { name: /DEPARTMENTS/ }).first().click();
  await expect(page.getByRole("heading", { name: "DEPARTMENTS", exact: true })).toBeVisible();
  expect(await page.locator("tbody tr").count()).toBeGreaterThan(0);
  await page.getByRole("button", { name: /Constraints/ }).click();
  await expect(page.getByText(/PRIMARY KEY|FOREIGN KEY/).first()).toBeVisible();
});

test("data browser shows real rows", async ({ page }) => {
  await page.goto("/data");
  await expect(page.getByRole("heading", { name: "Data browser" })).toBeVisible();
  await expect(page.getByText(/rows · page 1 of/)).toBeVisible();
  expect(await page.locator("tbody tr").count()).toBeGreaterThan(0);
});

test("SQL workbench runs the sample SELECT", async ({ page }) => {
  await page.goto("/sql");
  await expect(page.locator(".cm-content")).toBeVisible();
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().includes("/api/sql") &&
      response.request().method() === "POST" &&
      response.status() === 200,
  );
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await responsePromise;
  await expect(page.getByText("Results", { exact: true })).toBeVisible();
  expect(await page.locator("tbody tr").count()).toBeGreaterThanOrEqual(5);
});

test("SQL guard rejects DELETE before reaching Oracle", async ({ page }) => {
  await page.goto("/sql");
  const editor = page.locator(".cm-content");
  await expect(editor).toBeVisible();
  await editor.click();
  await page.keyboard.press("Control+A");
  await page.keyboard.insertText("DELETE FROM employees");
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().includes("/api/sql") &&
      response.request().method() === "POST" &&
      response.status() === 400,
  );
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await responsePromise;
  await expect(page.getByText("Query failed")).toBeVisible();
  await expect(
    page.locator("pre").filter({ hasText: "Only read-only SELECT statements" }),
  ).toBeVisible();
});

test("operations require a typed token and send no stop request", async ({ page }) => {
  const mutationRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/ops/") && request.method() === "POST") {
      mutationRequests.push(request.url());
    }
  });
  await page.goto("/operations");
  await page.getByRole("button", { name: "Stop platform" }).click();
  const dialog = page.getByRole("dialog", { name: "Stop the database container?" });
  await expect(dialog).toBeVisible();
  const confirm = dialog.getByRole("button", { name: "Stop platform" });
  await expect(confirm).toBeDisabled();
  await dialog.getByPlaceholder("STOP").fill("STOP");
  await expect(confirm).toBeEnabled();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
  expect(mutationRequests).toEqual([]);
});

test("backups list dumps with checksums", async ({ page }) => {
  await page.goto("/backups");
  await expect(page.getByRole("heading", { name: "Backups & restore" })).toBeVisible();
  await expect(page.getByText(/dump(s)? in the mounted backups folder/)).toBeVisible();
  await expect(page.locator("tbody tr").first()).toBeVisible();
  expect(await page.locator("tbody tr").count()).toBeGreaterThan(0);
  await expect(page.getByText(/SHA-256 sidecars re-verified on read/)).toBeVisible();
  await expect(
    page.locator("tbody tr").first().getByText(/verified|no sidecar|mismatch|unreadable/),
  ).toBeVisible();
});

test("backup schedules and retention preview are safe", async ({ page, request }) => {
  const beforeResponse = await request.get("/api/backups/schedules", { timeout: 60_000 });
  expect(beforeResponse.ok()).toBeTruthy();
  const schedules = (await beforeResponse.json()).schedules as {
    id: number;
    name: string;
    enabled: boolean;
    kind: string;
    interval_hours: number;
    run_at: string | null;
    days_of_week: number[];
    retention_keep: number;
    auto_prune: boolean;
    catch_up: string;
    next_run_at: string | null;
  }[];
  const original = schedules[0];
  expect(original).toBeTruthy();
  const dumpsResponse = await request.get("/api/backups", { timeout: 60_000 });
  const dumpsBefore = ((await dumpsResponse.json()).dumps as { name: string }[]).map(
    (item) => item.name,
  );

  const card = page
    .getByLabel(`Schedule name for ${original.name}`)
    .locator("xpath=ancestor::div[2]");

  try {
    await page.goto("/backups");
    await expect(
      page.getByText("Scheduled backups & retention", { exact: true }),
    ).toBeVisible();
    await expect(card.getByText("Next run", { exact: true })).toBeVisible();
    await expect(card.getByText(/scheduler worker|Next run/).first()).toBeVisible();

    const enable = card.getByLabel(/Enable scheduled backups/);
    if (!(await enable.isChecked())) await enable.check();
    await card.getByRole("button", { name: "Save schedule" }).click();
    await expect(page.getByText(`${original.name} enabled`)).toBeVisible();
    await expect(enable).toBeChecked();
    await expect(card.getByRole("button", { name: "Save schedule" })).toBeDisabled();

    await enable.uncheck();
    await card.getByRole("button", { name: "Save schedule" }).click();
    await expect(page.getByText(`${original.name} paused`)).toBeVisible();

    await card.getByRole("button", { name: "Preview retention" }).click();
    const dialog = page.getByRole("dialog", { name: "Retention preview" });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText(/^\d+ verified$/)).toBeVisible();
    await expect(dialog.getByText(/^\d+ to delete$/)).toBeVisible();
    await expect(dialog.getByText(/Type PRUNE/)).toBeVisible();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toBeHidden();

    const afterResponse = await request.get("/api/backups", { timeout: 60_000 });
    const dumpsAfter = ((await afterResponse.json()).dumps as { name: string }[]).map(
      (item) => item.name,
    );
    expect(dumpsAfter).toEqual(dumpsBefore);
  } finally {
    const restore: Record<string, unknown> = {
      enabled: original.enabled,
      kind: original.kind,
      interval_hours: original.interval_hours,
      run_at: original.run_at,
      days_of_week: original.days_of_week,
      retention_keep: original.retention_keep,
      auto_prune: original.auto_prune,
      catch_up: original.catch_up,
    };
    if (original.next_run_at) restore.next_run_at = original.next_run_at;
    await request.put(`/api/backups/schedules/${original.id}`, {
      data: restore,
      timeout: 60_000,
    });
  }
});

test("restore log opens with per-table proof", async ({ page, request }) => {
  const response = await request.get("/api/backups", { timeout: 60_000 });
  expect(response.ok()).toBeTruthy();
  const body = await response.json();
  test.skip(!body.restore_logs?.length, "no restore logs in this environment");

  await page.goto("/backups");
  await expect(page.getByText("Restore verification logs", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "View", exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "View", exact: true }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("Restored rows")).toBeVisible();
  await expect(dialog.getByText(/tables .* rows|tables imported/)).toBeVisible();
});

test("audit trail verifies the hash chain and filters events", async ({ page, request }) => {
  const response = await request.get("/api/audit/verify", { timeout: 60_000 });
  expect(response.ok()).toBeTruthy();
  const state = await response.json();
  expect(state.valid).toBe(true);
  expect(state.checked).toBeGreaterThan(0);

  await page.goto("/audit");
  await expect(page.getByRole("heading", { name: "Audit trail" })).toBeVisible();
  await expect(page.getByText("Audit chain verified")).toBeVisible();
  await expect(page.getByText(/chained events recomputed/)).toBeVisible();
  await expect(page.locator("tbody tr").first()).toBeVisible();

  const actionSelect = page.getByLabel("Filter by action");
  test.skip((await actionSelect.locator("option").count()) <= 1, "no audit actions yet");
  const value = await actionSelect.locator("option").nth(1).getAttribute("value");
  await actionSelect.selectOption(value as string);
  await expect(page.getByText(/\d+ matching events/)).toBeVisible();
  expect(await page.locator("tbody tr").count()).toBeGreaterThan(0);

  await page.locator("tbody tr").first().click();
  const dialog = page.getByRole("dialog", { name: "Audit event" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("Stored hash")).toBeVisible();
});

test("audit signatures and offline bundle are verifiable", async ({ page, request }) => {
  const keyResponse = await request.get("/api/audit/key", { timeout: 60_000 });
  expect(keyResponse.ok()).toBeTruthy();
  const key = await keyResponse.json();
  expect(key.algorithm).toBe("Ed25519");
  expect(key.key_id).toBeTruthy();
  expect(key.public_pem).toContain("BEGIN PUBLIC KEY");

  const bundleResponse = await request.get("/api/audit/export", { timeout: 60_000 });
  expect(bundleResponse.ok()).toBeTruthy();
  const bundle = await bundleResponse.json();
  expect(bundle.format).toBe("oracledock-audit-bundle");
  expect(bundle.key.key_id).toBe(key.key_id);
  expect(Array.isArray(bundle.events)).toBeTruthy();
  expect(JSON.stringify(bundle)).not.toContain("PRIVATE KEY");

  await page.goto("/audit");
  await expect(page.getByText("Signing key (Ed25519)")).toBeVisible();
  await expect(page.getByText("signatures valid", { exact: true })).toBeVisible();

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export bundle" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/^oracledock-audit-bundle-.*\.json$/);

  await page.locator("tbody tr").first().click();
  const dialog = page.getByRole("dialog", { name: "Audit event" });
  await expect(dialog.getByText("Signature · Ed25519")).toBeVisible();
});

test("settings connection probe succeeds", async ({ page }) => {
  await page.goto("/settings");
  const responsePromise = page.waitForResponse(
    (response) =>
      response.url().includes("/api/settings/test-connection") &&
      response.request().method() === "POST" &&
      response.status() === 200,
  );
  await page.getByRole("button", { name: /Test connection/ }).click();
  await responsePromise;
  await expect(page.getByText(/Connected in/).first()).toBeVisible();
});

test("settings shows environment fingerprint without secrets", async ({ page, request }) => {
  const fingerprintResponse = await request.get("/api/fingerprint", { timeout: 60_000 });
  expect(fingerprintResponse.ok()).toBeTruthy();
  const fingerprint = await fingerprintResponse.json();
  expect(fingerprint.image.pinned).toBe(true);
  expect(fingerprint.initialization.count).toBeGreaterThan(0);
  expect(fingerprint.config).not.toHaveProperty("password");

  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Environment fingerprint" })).toBeVisible();
  await expect(page.getByTestId("fingerprint-image-digest")).toBeVisible();
  await expect(page.getByTestId("fingerprint-init-modules")).toBeVisible();
  await expect(page.getByText(/Secrets are never included/)).toBeVisible();
});

test("mobile navigation is visible without horizontal overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Primary navigation" });
  await expect(nav).toBeVisible();
  const overflow = await page.evaluate(() => document.body.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("link", { name: /Settings/ })).toBeVisible();
});
