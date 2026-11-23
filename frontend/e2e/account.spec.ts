import { expect, test, type Page } from "@playwright/test";
import { signInDemo } from "./signin";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";
test.beforeEach(async ({ page }) => { await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); }); });

async function register(page: Page) {
  const email = `account-${Date.now()}@example.com`;
  await page.goto("/");
  await page.getByRole("button", { name: "Create account" }).first().click();
  await page.getByLabel("Name").fill("Anil Kumar");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill("account-pass-1");
  await page.locator("button[type=submit]").click();
  await expect(page.getByRole("heading", { name: "My house plans" })).toBeVisible();
  return email;
}

const menu = (page: Page) => page.getByRole("button", { name: /^Account/ });

test("account menu on every screen; sign out from inside a plan", async ({ page }) => {
  await register(page);
  await menu(page).click();
  await expect(page.getByRole("menu")).toContainText("Anil Kumar");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menu")).toHaveCount(0);

  await page.getByRole("button", { name: "Start a new house plan" }).click();
  await expect(page.getByRole("heading", { name: "1. Site information" })).toBeVisible();
  await expect(menu(page)).toBeVisible();
  await page.getByRole("button", { name: "Advanced (CAD) mode" }).click();
  await page.getByRole("dialog", { name: "Project setup" }).getByRole("button", { name: "Cancel" }).click();  // a new plan opens its setup first
  await expect(menu(page)).toBeVisible();
  await menu(page).click();
  await page.screenshot({ path: `${SHOTS}/account-01-menu-in-cad.png` });
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page.locator("button[type=submit]")).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("kbp.token"))).toBeNull();
  expect(page.url()).not.toContain("#/p/");
});

test("a session that ends mid-work returns to sign-in, then to the same plan", async ({ page }) => {
  const email = await register(page);
  await page.getByRole("button", { name: "Start a new house plan" }).click();
  await expect(page.getByRole("heading", { name: "1. Site information" })).toBeVisible();
  const plan = page.url();
  // the session ends elsewhere (expiry, or "Sign out of all devices" on another phone)
  await page.evaluate(async () => { await fetch("/api/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${localStorage.getItem("kbp.token")}` } }); });
  await page.getByRole("button", { name: "Site problems" }).click();
  await expect(page.getByText("Your session ended. Sign in again to continue where you were.")).toBeVisible();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill("account-pass-1");
  await page.locator("button[type=submit]").click();
  await expect(page.getByRole("heading", { name: "1. Site information" })).toBeVisible();
  expect(page.url()).toBe(plan);
});

test("profile: save and cancel only when changed, checks, sign out of all devices", async ({ page }) => {
  await register(page);
  await menu(page).click();
  await page.getByRole("menuitem", { name: "Profile and settings" }).click();
  await expect(page.getByRole("heading", { name: "Your details" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Save details" })).toHaveCount(0);

  await page.getByLabel("Name").fill("Anil K");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByLabel("Name")).toHaveValue("Anil Kumar");

  await page.getByLabel("I am a").selectOption("engineer");
  await expect(page.getByText("Needed: it is printed under the signature on your drawings.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save details" })).toBeDisabled();
  await page.getByLabel("Registration / licence number").fill("KL-ENG-123");
  await page.screenshot({ path: `${SHOTS}/account-02-profile-editing.png`, fullPage: true });
  await page.getByRole("button", { name: "Save details" }).click();
  await expect(page.getByText("Your details are saved.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save details" })).toHaveCount(0);

  page.once("dialog", (d) => void d.accept());
  await page.getByRole("button", { name: "Sign out of all devices" }).click();
  await expect(page.locator("button[type=submit]")).toBeVisible();
});

test("the shared demo account's details and password are locked", async ({ page }) => {
  await page.goto("/");
  await signInDemo(page);
  await menu(page).click();
  await expect(page.getByRole("menu")).toContainText("Shared demo account");
  await page.getByRole("menuitem", { name: "Profile and settings" }).click();
  await expect(page.getByText(/This is the shared demo account/)).toBeVisible();
  await expect(page.getByLabel("Name")).toBeDisabled();
  await expect(page.getByRole("button", { name: "Change password" })).toBeDisabled();
});
