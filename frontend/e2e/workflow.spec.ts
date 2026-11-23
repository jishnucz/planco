import { expect, test } from "@playwright/test";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";

test.beforeEach(async ({ page }) => { await page.addInitScript(() => localStorage.setItem("kbp.mode", "advanced")); });

test("sample project: edit, undo, assistant, export, reopen", async ({ page }) => {
  await page.goto("/#/login");
  await page.getByLabel("Email").fill("demo@example.com");
  await page.getByLabel(/^Password/).fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).last().click();

  await page.getByRole("button", { name: "See a sample house" }).click();
  await expect(page.getByText("Saved · rev")).toBeVisible();
  const drawing = page.getByRole("application", { name: /plan drawing/ });
  await expect(drawing).toBeVisible();
  await expect(drawing.locator("path.wall-fill").first()).toBeVisible();
  await expect(page.getByText("Geometry valid")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/01-workspace.png` });

  // select a room from the list and rename it through the inspector
  await page.locator(".panel.left .list-item", { hasText: "Living" }).click();
  const nameInput = page.getByLabel("Name", { exact: true });
  await nameInput.fill("Family Hall");
  await nameInput.blur();
  await expect(page.locator(".panel.left .list-item", { hasText: "Family Hall" })).toBeVisible();
  // undo restores the previous name
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.locator(".panel.left .list-item", { hasText: "Living" })).toBeVisible();

  // assistant proposes, engine validates, user approves
  await page.getByRole("tab", { name: "Assistant" }).click();
  await page.getByLabel("Message the design assistant").fill("Make the kitchen 10 by 10 ft");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".tool-chip").first()).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/02-assistant.png` });
  const approve = page.getByRole("button", { name: "Approve" });
  if (await approve.isVisible()) {
    await approve.click();
    await expect(page.getByText(/Applied — use Undo/)).toBeVisible();
  } else {
    await expect(page.locator(".chip.err", { hasText: "rejected" })).toBeVisible();
  }

  // exports
  await page.getByRole("button", { name: "Export" }).click();
  const [dxf] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: /^DXF \(metres\)/ }).click()]);
  expect(dxf.suggestedFilename()).toMatch(/\.dxf$/);
  await page.getByRole("button", { name: "Export" }).click();
  const [pdf] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: /^PDF/ }).click()]);
  expect(pdf.suggestedFilename()).toMatch(/\.pdf$/);

  // reopen: same revision and same rooms
  const rev = await page.getByText(/Saved · rev \d+/).textContent();
  const rooms = await page.locator(".panel.left .list-item .grow.small").allTextContents();
  await page.reload();
  await expect(page.getByText(rev!)).toBeVisible();
  expect(await page.locator(".panel.left .list-item .grow.small").allTextContents()).toEqual(rooms);

  // review dashboard and rule panel are reachable and honest
  await page.getByRole("tab", { name: "Rules" }).click();
  await expect(page.getByText(/do not establish compliance/)).toBeVisible();
  await page.getByRole("tab", { name: "Review" }).click();
  await expect(page.getByText(/does not certify compliance/)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/03-review.png` });
});

test("new project: enter measurements, generate, choose an option", async ({ page }) => {
  await page.goto("/#/login");
  await page.getByLabel("Email").fill("demo@example.com");
  await page.getByLabel(/^Password/).fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await page.getByText("Name the project or choose another state").click();
  await page.getByPlaceholder("Project name").fill("E2E House");
  await page.getByRole("button", { name: "Create and enter measurements" }).click();
  const dialog = page.getByRole("dialog", { name: "Project setup" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Width (along X)").fill(`40'`);
  await dialog.getByLabel("Depth (along Y)").fill(`60'`);
  await dialog.getByLabel("Depth (along Y)").blur();
  await dialog.getByLabel("Road-facing side").selectOption("S");
  await dialog.getByLabel("Local body type").selectOption("panchayat");
  for (const [label, v] of [["Front", "10'"], ["Rear", "5'"], [/^Left/, "4'"], [/^Right/, "4'"]] as const) {
    const f = dialog.getByLabel(label);
    await f.fill(v);
    await f.blur();
  }
  await dialog.getByRole("button", { name: "Save and generate options" }).click();
  await expect(page.getByRole("button", { name: "Use this option" }).first()).toBeVisible({ timeout: 60_000 });
  await page.screenshot({ path: `${SHOTS}/04-options.png` });
  await page.getByRole("button", { name: "Use this option" }).first().click();
  await expect(page.getByText(/applied and saved as a version/)).toBeVisible();
  await expect(page.getByRole("application", { name: /plan drawing/ }).locator("path.wall-fill").first()).toBeVisible();
});

test("contractor reports site measurements to the assistant", async ({ page }) => {
  await page.goto("/#/login");
  await page.getByLabel("Email").fill("demo@example.com");
  await page.getByLabel(/^Password/).fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await page.getByText("Name the project or choose another state").click();
  await page.getByPlaceholder("Project name").fill("Site visit");
  await page.getByRole("button", { name: "Create and enter measurements" }).click();
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByLabel("Message the design assistant").fill(
    "Plot is 40 by 60 feet, road on the south, 6 m road, front setback 3 m, rear setback 1.5 m, left setback 1.2 m, right setback 1 m, panchayat in Palakkad. Create a 2 bedroom house");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".tool-chip", { hasText: "site" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("button", { name: /^Use Option A/ })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/05-site-speech.png` });
  await page.getByRole("button", { name: /^Use Option A/ }).click();
  await expect(page.getByText(/applied and saved as a version/)).toBeVisible();
  await expect(page.getByText("Geometry valid")).toBeVisible();
});
