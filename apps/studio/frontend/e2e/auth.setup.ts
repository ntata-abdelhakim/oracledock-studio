import { expect, test as setup } from "@playwright/test";
import { credentials } from "./env";

const STATE = "e2e/.auth/state.json";

setup("sign in as the operator", async ({ request }) => {
  const { username, password } = credentials();
  const response = await request.post("/api/auth/login", {
    data: { username, password },
    timeout: 60_000,
  });
  expect(
    response.ok(),
    `Login failed (${response.status()}). Check STUDIO_ADMIN_* and STUDIO_E2E_PASSWORD.`,
  ).toBeTruthy();
  await request.storageState({ path: STATE });
});
