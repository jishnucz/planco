import { expect, test } from "@playwright/test";
import { signInDemo } from "./signin";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";
test.beforeEach(async ({ page }) => { await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); }); });

test("house pictures: from the home page to pictures of every side and the picture sheet", async ({ page }) => {
  test.setTimeout(300_000);
  await page.goto("/");
  await signInDemo(page);
  await page.getByTestId("tool-pictures").click();
  await expect(page.getByRole("heading", { name: "From one of my plans" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Try with a sample house" })).toBeVisible();
  await page.getByRole("button", { name: /Spacious 3-bedroom/ }).first().click();
  await expect(page.getByTestId("pics-sheet")).toBeVisible({ timeout: 240_000 });
  for (const k of ["hero", "corner", "rear", "front", "back", "left", "side", "top", "evening"]) {
    await expect(page.getByTestId(`pic-${k}`).locator("img")).toHaveAttribute("src", /^data:image\/png/);
  }
  const [sheet] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download picture sheet" }).click()]);
  expect(sheet.suggestedFilename()).toMatch(/_brochure\.png$/);
  await page.screenshot({ path: `${SHOTS}/pictures-01.png`, fullPage: true });
  // back to the choice, and from a plan straight into its pictures
  await page.getByRole("button", { name: /Choose another house/ }).click();
  await expect(page.getByRole("heading", { name: "From one of my plans" })).toBeVisible();
});
