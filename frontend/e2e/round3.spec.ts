import { expect, test } from "@playwright/test";
import { signInDemo } from "./signin";

// Home gallery -> design -> tap a room and widen it -> well and septic tank -> walk inside in 3D -> A4 drawing -> profile.
test("designs, room panel, services, walk inside, paper size, profile", async ({ page }) => {
  await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); });
  await signInDemo(page);
  await expect(page.getByTestId("gallery")).toBeVisible({ timeout: 120_000 });
  await page.locator(".gallery-card", { hasText: "Spacious 3-bedroom, single storey" }).getByRole("button").click();
  await expect(page.getByRole("button", { name: "House (3D)" })).toBeVisible({ timeout: 60_000 });

  // tap the kitchen: the room panel opens and "Wider" adds one foot
  await page.locator("path.room-hit", { has: page.locator("title", { hasText: /^Kitchen/ }) }).first().click({ force: true });
  const panel = page.getByRole("dialog");
  await expect(panel).toBeVisible();
  const before = await panel.locator(".small").first().innerText();
  await panel.getByRole("button", { name: /Wider/ }).click();
  await expect(panel.locator(".small").first()).not.toHaveText(before, { timeout: 20_000 });
  await panel.getByRole("button", { name: "Close" }).click();

  // well, septic tank and soak pit on the site plan
  await page.getByRole("button", { name: "House", exact: true }).click();
  await page.getByLabel("Well").check();
  await page.getByLabel("Septic tank and soak pit").check();
  await page.getByRole("button", { name: "Show on the site plan" }).click();
  await expect(page.locator("[data-testid=service-well]")).toHaveCount(1, { timeout: 20_000 });
  await expect(page.locator("[data-testid=service-septic_tank]")).toHaveCount(1);
  await expect(page.getByText(/Well to septic tank \/ soak pit/)).toBeVisible();

  // 3D: room names are off by default; walk inside and jump to another room
  await page.getByRole("button", { name: "House (3D)" }).click();
  await expect(page.getByLabel("Room names")).not.toBeChecked();
  await page.getByRole("button", { name: "Walk inside" }).click();
  await expect(page.getByLabel("Go to room")).toBeVisible();
  await page.getByLabel("Go to room").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Leave the house" }).click();

  // A4 drawing download
  await page.getByRole("button", { name: "Drawings", exact: true }).click();
  await page.getByLabel("Paper size").selectOption("A4");
  const dl = page.waitForEvent("download");
  await page.getByRole("button", { name: "Drawing for Panchayat (PDF)" }).click();
  expect((await dl).suggestedFilename()).toMatch(/_A4\.pdf$/);

  // profile: the shared demo account's details are read-only (saving them is covered by account.spec.ts)
  await page.goto("/#/profile");
  await page.reload();
  await expect(page.getByText("This is the shared demo account")).toBeVisible();
  await expect(page.getByLabel("Phone")).toBeDisabled();
  await expect(page.getByTestId("ai-settings")).toBeVisible();
});
