import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// The main screens checked with axe (WCAG 2.1 A and AA): no serious or critical problems for people using a screen reader,
// a keyboard, zoom or weaker eyesight. The 3D canvas is left out (a picture, described by the controls around it).
async function problems(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).exclude("canvas").analyze();
  return r.violations.filter((v) => v.impact === "serious" || v.impact === "critical")
    .map((v) => `${v.id} (${v.impact}): ${v.help} -> ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
}

test("the main screens have no serious accessibility problems", async ({ page, browser }) => {
  test.setTimeout(240_000);
  await page.addInitScript(() => { localStorage.setItem("kbp.lang", "en"); localStorage.setItem("kbp.mode", "easy"); });
  const found: Record<string, string[]> = {};
  await page.goto("/#/");
  await page.locator(".gallery-card").first().waitFor({ timeout: 120_000 });
  found.home = await problems(page);
  await page.goto("/#/register");
  await page.getByLabel("Name").waitFor();
  found.register = await problems(page);
  await page.getByLabel("Name").fill("A11y");
  await page.getByLabel("Email").fill(`a11y-${Date.now()}@example.com`);
  await page.getByLabel(/^Password/).fill("a11y-check-pass-1");
  await page.locator("button[type=submit]").click();
  await expect(page.getByTestId("gallery")).toBeVisible({ timeout: 120_000 });
  found.myPlans = await problems(page);
  await page.locator(".gallery-card").first().getByRole("button").click();
  await page.getByRole("button", { name: "House (3D)" }).waitFor({ timeout: 60_000 });
  await page.waitForTimeout(1500);
  found.workspace = await problems(page);
  await page.getByRole("button", { name: "Drawings", exact: true }).click();
  await page.getByRole("button", { name: "Create a share link" }).click();
  const link = await page.getByLabel("Share link").inputValue();
  found.drawings = await problems(page);
  await page.goto("/#/profile");
  await page.getByTestId("ai-key").waitFor();
  found.profile = await problems(page);
  await page.locator(".account .avatar").first().click();
  await page.getByRole("menuitem", { name: "Send feedback" }).click();
  await page.getByTestId("feedback").waitFor();
  found.feedback = await problems(page);
  await page.keyboard.press("Escape");
  const client = await (await browser.newContext()).newPage();
  await client.goto(link);
  await client.getByText(/A house plan shared with you/).waitFor({ timeout: 30_000 });
  found.sharedPlan = await problems(client);
  expect(Object.fromEntries(Object.entries(found).filter(([, v]) => v.length))).toEqual({});
});
