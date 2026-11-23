import { expect, test, type Page } from "@playwright/test";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";
const FT = 304.8;

async function login(page: Page) {
  await page.goto("/#/login");
  await page.getByLabel("Email").fill("demo@example.com");
  await page.getByLabel(/^Password/).fill("demo-password");
  await page.getByRole("button", { name: "Sign in" }).last().click();
}

async function project(page: Page) {
  await page.waitForURL(/#\/p\/\w+/);
  const id = /#\/p\/(\w+)/.exec(page.url())![1];
  const token = await page.evaluate(() => localStorage.getItem("kbp.token"));
  const res = await page.request.get(`/api/projects/${id}`, { headers: { Authorization: `Bearer ${token}` } });
  return res.json();
}

async function ask(page: Page, text: string) {
  await page.getByRole("tab", { name: "Assistant" }).click();
  await page.getByLabel("Message the design assistant").fill(text);
  await page.getByRole("button", { name: "Send" }).click();
  const approve = page.getByRole("button", { name: "Approve" }).last();
  await expect(approve).toBeVisible({ timeout: 60_000 });
  await approve.click();
  await expect(page.getByText(/Applied — use Undo/).last()).toBeVisible();
  await expect(page.getByTestId("save-status")).toHaveText(/Saved · rev \d+/);
}

test.beforeEach(async ({ page }) => { await page.addInitScript(() => localStorage.setItem("kbp.mode", "advanced")); });

test("phase 12: conversational edits, road, persistence, undo/redo, 2D-3D sync, quantities, concept", async ({ page }) => {
  await login(page);
  await page.getByRole("button", { name: "See a sample house" }).click();
  await expect(page.getByTestId("save-status")).toHaveText(/Saved · rev/);

  // Test A in the UI
  await ask(page, "Change the living room to 15 by 12 feet");
  let p = await project(page);
  let living = p.analysis.derived.floors[0].rooms.find((r: { name: string }) => r.name === "Living");
  expect(Math.max(living.clear_width, living.clear_depth)).toBeCloseTo(15 * FT, 0);
  expect(Math.min(living.clear_width, living.clear_depth)).toBeCloseTo(12 * FT, 0);

  // Test B in the UI
  await ask(page, "Add a road along the eastern side and set its width to 12 feet.");
  await expect(page.getByTestId("road-E")).toBeVisible();
  await expect(page.getByTestId("road-E")).toContainText("3.66 M WIDE ROAD");
  const revAfterEdits = (await project(page)).revision;

  // Test C (browser refresh)
  await page.reload();
  await expect(page.getByTestId("road-E")).toBeVisible();
  p = await project(page);
  expect(p.revision).toBe(revAfterEdits);
  living = p.analysis.derived.floors[0].rooms.find((r: { name: string }) => r.name === "Living");
  expect(Math.max(living.clear_width, living.clear_depth)).toBeCloseTo(15 * FT, 0);

  // Test F: 2D and 3D agree
  await page.getByRole("button", { name: "Split" }).click();
  const house = page.getByTestId("house3d");
  await expect(house).toBeVisible();
  const bounds = JSON.parse((await house.getAttribute("data-bounds"))!);
  const fp = p.analysis.derived.floors[0].footprint_rings.flatMap((r: number[][][]) => r[0]);
  const xs = fp.map((q: number[]) => q[0]), ys = fp.map((q: number[]) => q[1]);
  expect(bounds).toEqual([Math.round(Math.min(...xs)), Math.round(Math.min(...ys)), Math.round(Math.max(...xs)), Math.round(Math.max(...ys))]);
  await page.screenshot({ path: `${SHOTS}/12-split-2d-3d.png` });

  // Test D: undo removes the road, redo restores it (server-side history)
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByTestId("road-E")).toHaveCount(0);
  await page.getByRole("button", { name: "Redo" }).click();
  await expect(page.getByTestId("road-E")).toBeVisible();
  // the 3D walls are exactly the saved 2D walls, before and after another edit
  const sig2d = (pp: { analysis: { derived: { floors: { wall_rings: number[][][][] }[] } } }) =>
    pp.analysis.derived.floors.flatMap((f) => f.wall_rings).reduce((s, rings) => s + rings.flat().reduce((t, q) => t + Math.round(q[0]) + 2 * Math.round(q[1]), 0), 0);
  const sigBefore = Number(await house.getAttribute("data-wall-signature"));
  expect(sigBefore).toBe(sig2d(await project(page)));
  await ask(page, "Make bedroom two 10 feet wide and 12 feet long");
  const pAfter = await project(page);
  await expect.poll(async () => Number(await house.getAttribute("data-wall-signature"))).toBe(sig2d(pAfter));
  expect(sig2d(pAfter)).not.toBe(sigBefore);
  await page.screenshot({ path: `${SHOTS}/12-split-after-edit.png` });
  // undo by chat, then the previous walls come back in 3D as well
  await ask(page, "Undo the last change");
  await expect.poll(async () => Number(await house.getAttribute("data-wall-signature"))).toBe(sigBefore);

  // Test H: quantities panel
  await page.getByRole("tab", { name: "Quantities" }).click();
  await expect(page.getByText("Carpet area (clear room areas)")).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/12-quantities.png` });

  // concept image: honest fallback
  await page.getByRole("tab", { name: "Visualize" }).click();
  await page.getByRole("button", { name: "Prepare concept image" }).click();
  await expect(page.getByText(/No image-generation service is configured/)).toBeVisible();
  await expect(page.getByText("CONCEPTUAL VISUALISATION - NOT AN ENGINEERING DRAWING")).toBeVisible();

  // exports still work after the edits
  await page.getByRole("button", { name: "Export" }).click();
  const [dxf] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: /^DXF \(metres\)/ }).click()]);
  expect(dxf.suggestedFilename()).toMatch(/\.dxf$/);
});

test("phase 12: impossible edit is rejected and the drawing is preserved", async ({ page }) => {
  await login(page);
  await page.getByRole("button", { name: "See a sample house" }).click();
  const before = await project(page);
  await page.getByLabel("Message the design assistant").fill("Move the building 1 feet away from the southern boundary");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.locator(".chip.err", { hasText: "rejected" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/inside the entered 3.00 m front setback/)).toBeVisible();
  const after = await project(page);
  expect(after.revision).toBe(before.revision);
  expect(after.model).toEqual(before.model);
});
