import type { Page } from "@playwright/test";

/** Sign in as the test server's demo account (playwright.config.ts starts it with KBP_SEED_DEMO=1; production has no demo). */
export async function signInDemo(page: Page) {
  await page.goto("/#/login");
  await page.getByLabel("Email").fill("demo@example.com");
  await page.getByLabel(/^Password/).fill("demo-password");
  await page.locator("button[type=submit]").click();
  await page.locator(".dash-banner").waitFor();
}
