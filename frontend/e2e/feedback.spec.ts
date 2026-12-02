import { expect, test } from "@playwright/test";

// "Send feedback" from the account menu, and each room's size against real homes (step 3), on a gallery design
test("send feedback, and see room sizes against real homes", async ({ page }) => {
  test.setTimeout(180_000);
  await page.addInitScript(() => { localStorage.setItem("kbp.lang", "en"); localStorage.setItem("kbp.mode", "easy"); });
  await page.goto("/#/register");
  await page.getByLabel("Name").fill("Feedback Person");
  await page.getByLabel("Email").fill(`fb-${Date.now()}@example.com`);
  await page.getByLabel(/^Password/).fill("feedback-pass-1");
  await page.locator("button[type=submit]").click();
  await expect(page.getByTestId("gallery")).toBeVisible({ timeout: 120_000 });

  await page.locator(".account .avatar").first().click();
  await page.getByRole("menuitem", { name: "Send feedback" }).click();
  const dialog = page.getByRole("dialog", { name: "Tell us what would help" });
  await expect(dialog.getByLabel("Your message")).toBeFocused();
  await expect(dialog.getByRole("button", { name: "Send" })).toBeDisabled();
  await dialog.getByLabel("Your message").fill("Please add a septic tank detail drawing");
  await dialog.getByRole("button", { name: "Send" }).click();
  await expect(dialog).toContainText("Thank you. Your message was sent.");
  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(dialog).toHaveCount(0);

  await page.locator(".gallery-card").first().getByRole("button").click();
  await page.locator(".easy-rail").waitFor({ timeout: 60_000 });
  const changes = page.locator(".easy-rail").getByRole("button", { name: "Changes" });
  if ((await changes.getAttribute("aria-pressed")) !== "true") await changes.click();
  const sizes = page.getByTestId("room-sizes");
  await expect(sizes).toContainText(/Room sizes: \d+ of \d+ usual for a home this size/);
  await sizes.locator("summary").click();
  await expect(sizes).toContainText("Living, dining and passage");
  await expect(sizes).toContainText("17,000 real home plans");
  await expect(sizes.getByRole("link", { name: /ResPlan/ })).toHaveAttribute("href", "https://github.com/m-agour/ResPlan");
});

// signed out: the language is inside Settings, and anyone can write through "Contact us" (the team's address is never shown)
test("a visitor changes the language in Settings and sends a message with Contact us", async ({ page }) => {
  await page.addInitScript(() => { if (!sessionStorage.getItem("set")) { localStorage.setItem("kbp.lang", "en"); sessionStorage.setItem("set", "1"); } });
  await page.goto("/#/");
  await expect(page.locator(".land-nav .seg")).toHaveCount(0);  // no loose language toggle in the bar
  await expect(page.getByRole("link", { name: "Source code (AGPL-3.0)" })).toHaveAttribute("href", "https://github.com/jishnucz/planco");
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByRole("menuitemradio", { name: "മലയാളം" }).click();
  await expect(page.getByRole("button", { name: "ക്രമീകരണങ്ങൾ" })).toBeVisible();
  await page.getByRole("button", { name: "ക്രമീകരണങ്ങൾ" }).click();
  await page.getByRole("menuitemradio", { name: "English" }).click();
  await page.getByRole("button", { name: "Contact us" }).click();
  const dialog = page.getByRole("dialog", { name: "Contact the PlanCo team" });
  await dialog.getByLabel("Your name").fill("Visitor");
  await dialog.getByLabel("Your e-mail (for our reply)").fill("visitor@example.com");
  await dialog.getByLabel("Your message").fill("Does PlanCo work for plots in Tamil Nadu too?");
  await dialog.getByRole("button", { name: "Send" }).click();
  await expect(dialog).toContainText("Thank you. Your message was sent.");
  await expect(page.locator("body")).not.toContainText("@gmail.com");
  // the other visitor pages use the same Settings menu, not a loose toggle
  for (const h of ["#/privacy", "#/forgot", "#/s/not-a-real-link"]) {
    await page.goto("/" + h);
    await expect(page.getByRole("button", { name: "Settings" })).toBeVisible();
    await expect(page.locator(".seg[aria-label=Language]")).toHaveCount(0);
  }
  await expect(page.getByRole("alert")).toContainText("This link does not work any more");  // errors are announced
});
