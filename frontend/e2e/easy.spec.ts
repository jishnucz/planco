import { expect, test } from "@playwright/test";
import { signInDemo } from "./signin";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";
test.beforeEach(async ({ page }) => { await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); }); });

test("easy mode: demo button, chat a house into existence, change it, 3D, downloads", async ({ page }) => {
  await page.goto("/");
  await signInDemo(page);
  await page.getByRole("button", { name: "Start a new house plan" }).click();
  await expect(page.getByRole("heading", { name: "1. Site information" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/easy-01-start.png` });

  // what the user tried first: the assistant now understands it and asks for the plot in plain words
  await page.getByRole("button", { name: "Changes", exact: true }).click();
  await page.getByLabel("Message the design assistant").fill("build a house with 2 bedrooms");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(/First I need the plot/)).toBeVisible();
  await page.getByLabel("Message the design assistant").fill("Plot is 40 by 60 feet, road on the south");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(/Using the house you described earlier \(2 bedrooms\)/)).toBeVisible({ timeout: 60_000 });
  await page.screenshot({ path: `${SHOTS}/easy-02-chat-designs.png` });
  await page.getByRole("button", { name: "Use Option A" }).click();
  await expect(page.getByText("Geometry valid").or(page.getByTestId("save-status"))).toBeVisible();
  await expect(page.getByRole("application", { name: /plan drawing/ }).locator("path.wall-fill").first()).toBeVisible();

  // change it by talking
  await page.getByLabel("Message the design assistant").fill("Increase the living room by 2 feet");
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByRole("button", { name: "Approve" }).last().click();
  await expect(page.getByText(/Applied — use Undo/).last()).toBeVisible();

  // 3D view of the same house
  await page.getByRole("button", { name: "House (3D)" }).click();
  await expect(page.getByTestId("house3d")).toBeVisible();
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${SHOTS}/easy-03-3d.png` });

  // downloads
  await page.getByRole("button", { name: "Drawings", exact: true }).click();
  const [pdf] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Drawing for Panchayat (PDF)" }).click()]);
  expect(pdf.suggestedFilename()).toMatch(/\.pdf$/);
  await page.getByText("More files (for the engineer)").click();  // the engineer's files sit below the one drawing the owner needs
  const [zip] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "K-SMART / Panchayat file set (ZIP)" }).click()]);
  expect(zip.suggestedFilename()).toMatch(/\.zip$/);
});

test("easy mode: guided steps with typed plot, house buttons, Malayalam", async ({ page }) => {
  await page.goto("/");
  await signInDemo(page);
  await page.getByRole("button", { name: "Start a new house plan" }).click();
  await page.getByLabel(/Width along the road/).fill("35");
  await page.getByLabel(/Length \(away from the road\)/).fill("55");
  await page.getByRole("button", { name: "Bottom (South)" }).click();
  await page.getByLabel(/Road width/).fill("4");
  await page.getByRole("button", { name: "Save plot" }).click();
  await expect(page.getByRole("heading", { name: "2. House configuration" })).toBeVisible();
  // 3 bedrooms do not fit on one floor of a 35 x 55 ft plot: two-storey designs are offered and the reason stays visible
  await page.getByRole("button", { name: "Bedrooms plus" }).click();
  await page.getByRole("button", { name: "Generate design options" }).click();
  await expect(page.getByRole("alert")).toContainText("two floors", { timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Choose this design" }).first()).toBeVisible();
  // 2 bedrooms do fit
  await page.getByRole("button", { name: "Bedrooms minus" }).click();
  await page.getByRole("button", { name: "Generate design options" }).click();
  await expect(page.getByRole("button", { name: "Choose this design" }).first()).toBeVisible({ timeout: 60_000 });
  await page.screenshot({ path: `${SHOTS}/easy-04-options.png` });
  await page.getByRole("button", { name: "Choose this design" }).first().click();
  await expect(page.getByRole("application", { name: /plan drawing/ }).locator("path.wall-fill").first()).toBeVisible();
  await page.locator(".avatar").click();
  await page.getByRole("menuitemradio", { name: "മലയാളം" }).click();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "സ്ഥലം", exact: true }).click();
  await expect(page.getByRole("heading", { name: "1. സ്ഥല വിവരങ്ങൾ" })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/easy-05-malayalam.png` });
  // scanning a sketch explains that the AI service is required (no key on this server)
  await page.getByRole("button", { name: "സ്കെച്ച് സ്കാൻ ചെയ്യുക" }).click();
  await expect(page.getByText(/backend\/\.env/)).toBeVisible();
});
