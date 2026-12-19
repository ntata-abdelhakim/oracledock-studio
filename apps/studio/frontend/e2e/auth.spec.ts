import { expect, test } from "@playwright/test";
import { credentials } from "./env";

// These tests start without the shared session so the guard and form are real.

test.describe("signed out", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test("protected pages redirect to the login screen", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    await expect(page.getByTestId("login-submit")).toBeDisabled();
  });

  test("a wrong password shows an inline error and stays signed out", async ({ page }) => {
    const { username } = credentials();
    await page.goto("/login");
    await page.getByLabel("Username").fill(username);
    await page.getByPlaceholder("Enter your password").fill("definitely-not-the-password");
    await page.getByTestId("login-submit").click();
    await expect(page.getByTestId("login-error")).toContainText(/Invalid username or password/i);
    await expect(page).toHaveURL(/\/login$/);
    const me = await page.request.get("/api/auth/me");
    expect(me.status()).toBe(401);
  });

  test("a valid sign-in reaches the console and survives a reload", async ({ page }) => {
    const { username, password } = credentials();
    await page.goto("/login");
    await page.getByLabel("Username").fill(username);
    await page.getByPlaceholder("Enter your password").fill(password);
    await page.getByTestId("login-submit").click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("heading", { name: /live database/i })).toBeVisible();

    await page.reload();
    await expect(page.getByRole("heading", { name: /live database/i })).toBeVisible();
    await expect(page).not.toHaveURL(/\/login$/);
  });
});

test("the account menu signs out and revokes the session", async ({ browser, baseURL }) => {
  // Use a disposable context so signing out does not revoke the session that
  // the rest of the suite shares through storage state.
  const context = await browser.newContext({
    baseURL,
    storageState: { cookies: [], origins: [] },
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  const { username, password } = credentials();

  await page.goto("/login");
  await page.getByLabel("Username").fill(username);
  await page.getByPlaceholder("Enter your password").fill(password);
  await page.getByTestId("login-submit").click();
  await expect(page.getByRole("heading", { name: /live database/i })).toBeVisible();

  await page.getByTestId("user-menu-trigger").click();
  const menu = page.getByRole("menu");
  await expect(menu).toBeVisible();
  await expect(menu.getByText(/Session expires/i)).toBeVisible();
  await menu.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();

  const me = await context.request.get("/api/auth/me");
  expect(me.status()).toBe(401);
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);

  await context.close();
});
