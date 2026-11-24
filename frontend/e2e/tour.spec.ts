import { expect, test } from "@playwright/test";
import { signInDemo } from "./signin";

// a first-time visitor: nothing stored in the browser yet
test.use({ storageState: { cookies: [], origins: [] } });

test("first plan opened: a five-step guide, once; again from the account menu; Escape closes it", async ({ page }) => {
  await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); });
  await signInDemo(page);
  await page.locator(".gallery-card").first().waitFor({ timeout: 120_000 });
  await page.locator(".gallery-card").first().getByRole("button").click();
  const tour = page.getByTestId("tour");
  await expect(tour).toContainText("1 / 5", { timeout: 30_000 });
  await expect(tour).toContainText("Your plan, step by step");
  for (const title of ["Plan or 3D", "Tap a room to change it", "Undo, and problems on site", "Language and settings"]) {
    await tour.getByRole("button", { name: "Next" }).click();
    await expect(tour).toContainText(title);
  }
  await tour.getByRole("button", { name: "Got it" }).click();
  await expect(tour).toBeHidden();
  await page.reload();
  await page.getByRole("button", { name: "House (3D)" }).waitFor();
  await page.waitForTimeout(1500);
  await expect(tour).toBeHidden();  // seen once: not again by itself
  await page.locator(".easy-shell .account .avatar").click();
  await page.getByRole("menuitem", { name: "Show the guide again" }).click();
  await expect(tour).toContainText("1 / 5");
  await page.keyboard.press("Escape");
  await expect(tour).toBeHidden();
});
