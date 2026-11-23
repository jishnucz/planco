import { expect, test } from "@playwright/test";
import { signInDemo } from "./signin";

test.beforeEach(async ({ page }) => { await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); }); });

test("home: compass and clock; the contractor's toolbox works out site quantities", async ({ page }) => {
  await page.goto("/");
  await signInDemo(page);
  const cc = page.getByTestId("compass-clock");
  await expect(cc).toBeVisible();
  // a phone turned towards the east: the compass says so
  await page.evaluate(() => { const e = new Event("deviceorientationabsolute"); Object.assign(e, { absolute: true, alpha: 270 }); window.dispatchEvent(e); });
  await expect(cc).toContainText("You are facing East (90°)");

  await page.getByTestId("tool-toolbox").click();
  const plot = page.getByTestId("tb-plot");
  await expect(plot).toContainText("5.51 cents");  // 40 x 60 ft
  await plot.getByLabel("Length").fill("50");
  await expect(plot).toContainText("6.89 cents");  // 50 x 60 ft = 3,000 sq ft
  const steel = page.getByTestId("tb-steel");
  await steel.getByLabel("Diameter (mm)").fill("16");
  await steel.getByLabel("Total length (m)").fill("100");
  await expect(steel).toContainText("158.02 kg");  // 16 x 16 / 162 x 100
  await expect(page.getByTestId("tb-concrete")).toContainText("9 cement bags");  // 3 x 3 x 0.12 m of M20
  await page.getByRole("button", { name: "← My house plans" }).click();
  await expect(page.getByTestId("tool-toolbox")).toBeVisible();
});
