import { expect, test } from "@playwright/test";

// a person's own AI key: saved from Profile & settings, shown only by its last four characters, used only for them
test("save my own AI key, see it in use, remove it", async ({ page }) => {
  await page.addInitScript(() => { localStorage.setItem("kbp.lang", "en"); });
  const email = `key-${Date.now()}@example.com`;
  await page.goto("/#/register");
  await page.getByLabel("Name").fill("Key Owner");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill("key-owner-pass-1");
  await page.locator("button[type=submit]").click();
  await expect(page.getByTestId("gallery")).toBeVisible({ timeout: 120_000 });
  await page.goto("/#/profile");
  const card = page.getByTestId("ai-key");
  await expect(card).toContainText("Your AI key (optional)");
  await expect(card).toContainText("sent to the service you choose");
  await card.getByLabel("Service").selectOption("groq");
  await card.getByLabel("Your key").fill("gsk_test-key-for-e2e-wxyz");
  await card.getByRole("button", { name: "Save key" }).click();
  await expect(card).toContainText("Saved. Your AI requests now use this key.");
  await expect(card).toContainText("…wxyz");
  await expect(card).toContainText("in use");
  await expect(card).not.toContainText("gsk_test-key-for-e2e");  // never shown again
  const token = await page.evaluate(() => localStorage.getItem("kbp.token") ?? sessionStorage.getItem("kbp.token"));
  const health = await (await page.request.get("/api/health", { headers: token ? { Authorization: `Bearer ${token}` } : {} })).json();
  expect(health.ai_provider).toMatch(/^groq/);
  await card.getByRole("button", { name: "Remove" }).click();
  await expect(card).toContainText("Key removed.");
  await expect(card).not.toContainText("…wxyz");
});
