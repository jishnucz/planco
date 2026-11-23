import { expect, test } from "@playwright/test";

// A client link opens the plan without signing in and without personal details; stopping it kills the link. Then the
// owner downloads their data and deletes the account.
test("share a plan with a client, download my data, delete my account", async ({ page, browser }) => {
  await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); });
  const email = `share-${Date.now()}@example.com`;
  await page.goto("/#/register");
  await page.getByLabel("Name").fill("Share Owner");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill("share-pass-1");
  await page.locator("button[type=submit]").click();
  await expect(page.getByTestId("gallery")).toBeVisible({ timeout: 120_000 });
  await page.locator(".gallery-card").first().getByRole("button").click();
  await page.getByRole("button", { name: "Drawings", exact: true }).click();
  await page.getByRole("button", { name: "Create a share link" }).click();
  const link = await page.getByLabel("Share link").inputValue();
  expect(link).toContain("#/s/");

  const client = await (await browser.newContext()).newPage();  // signed out, another browser
  await client.goto(link);
  await expect(client.getByText(/A house plan shared with you/)).toBeVisible({ timeout: 30_000 });
  await expect(client.locator(".shared-floors svg").first()).toBeVisible();
  await client.getByRole("button", { name: "3D" }).click();
  await expect(client.getByTestId("house3d")).toBeVisible();
  // the client sends a comment; the owner sees it with the share link
  await client.getByLabel("Your name").fill("Ravi");
  await client.getByLabel(/Your comment/).fill("Kitchen a little bigger please");
  await client.getByRole("button", { name: "Send" }).click();
  await expect(client.getByText("Sent. The designer will see your comment.")).toBeVisible();
  await page.reload();
  if (!(await page.getByTestId("share-card").isVisible())) await page.getByRole("button", { name: "Drawings", exact: true }).click();
  await expect(page.getByTestId("share-comments")).toContainText("Kitchen a little bigger please");
  await expect(page.getByTestId("share-comments")).toContainText("Ravi");

  await page.getByRole("button", { name: "Stop sharing" }).click();
  await expect(page.getByRole("button", { name: "Create a share link" })).toBeVisible();
  await client.reload();
  await expect(client.getByText(/does not work any more/)).toBeVisible();

  await page.goto("/#/profile");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download my data" }).click()]);
  expect(file.suggestedFilename()).toBe("planco-my-data.json");
  await page.getByText("Delete my account").click();
  await page.getByLabel("Your password").fill("share-pass-1");
  await page.getByLabel("I understand that all my plans will be deleted").check();
  await page.getByRole("button", { name: "Delete the account now" }).click();
  await expect(page.getByRole("button", { name: "Create account" }).first()).toBeVisible();
  await page.goto("/#/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel(/^Password/).fill("share-pass-1");
  await page.locator("button[type=submit]").click();
  await expect(page.getByText("Incorrect email or password.")).toBeVisible();
});
