import { expect, test } from "@playwright/test";

// Observability Center browser checks. These run against whatever state the
// console is in: with Oracle down the page must still render and clearly
// report UNAVAILABLE/stale data rather than fabricated metrics.

test("observability page renders with live or degraded data", async ({ page, request }) => {
  const overviewResponse = await request.get("/api/monitoring/overview", { timeout: 30_000 });
  expect(overviewResponse.ok()).toBeTruthy();
  const overview = await overviewResponse.json();
  expect(["HEALTHY", "WARNING", "CRITICAL", "UNKNOWN", "UNAVAILABLE"]).toContain(overview.status);

  await page.goto("/observability");
  await expect(page.getByRole("heading", { name: /database observability/i })).toBeVisible();
  await expect(page.getByText(overview.status, { exact: true }).first()).toBeVisible();
});

test("observability tabs load without errors", async ({ page }) => {
  await page.goto("/observability");
  // Each entry asserts a stable, always-rendered label for that tab so the
  // check passes with live data, empty data or a stopped collector.
  const cases: [string, RegExp][] = [
    ["Sessions", /blocked/i],
    ["Tablespaces", /permanent tablespaces/i],
    ["Resources", /oracle cpu/i],
    ["Long queries", /long-running queries/i],
    ["Objects", /invalid objects can fail/i],
    ["Alerts", /\d+ open/i],
    ["Collection", /per-module status/i],
  ];
  for (const [tab, expected] of cases) {
    await page.getByRole("button", { name: new RegExp(`^${tab}`) }).click();
    await expect(page.locator("main").getByText(expected).first()).toBeVisible({ timeout: 20_000 });
  }
});

test("monitoring settings endpoint is readable", async ({ request }) => {
  const response = await request.get("/api/monitoring/settings");
  expect(response.ok()).toBeTruthy();
  const body = await response.json();
  expect(body.values.ts_warn_pct).toBeDefined();
  expect(body.monitor_configured).toBeDefined();
});
