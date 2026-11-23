import { expect, test } from "@playwright/test";
import { signInDemo } from "./signin";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";
test.beforeEach(async ({ page }) => { await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); }); });

test("step 4: what the Panchayat needs, fixed one by one, then the one download", async ({ page }) => {
  await page.goto("/");
  await signInDemo(page);
  await expect(page.getByRole("heading", { name: "My house plans" })).toBeVisible();
  const id = await page.evaluate(async () => {
    const r = await fetch("/api/projects", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${localStorage.getItem("kbp.token")}` },
      body: JSON.stringify({ name: "Ready check", design: "2bhk-35x55" }) });
    return (await r.json()).id as string;
  });
  await page.goto(`/#/p/${id}`);
  await page.getByRole("button", { name: "Drawings", exact: true }).click();
  const card = page.getByTestId("ready");
  await expect(card.getByRole("heading", { name: "Ready for the Panchayat?" })).toBeVisible();
  await expect(card.getByRole("status")).toContainText("things to do before you go to the Panchayat");
  await expect(page.getByTestId("ready-owner")).toHaveClass(/todo/);
  await page.screenshot({ path: `${SHOTS}/ready-01-todo.png` });

  // "Fix this" opens the form where it is fixed
  await page.getByTestId("ready-owner").getByRole("button", { name: "Fix this" }).click();
  const form = page.locator("#title-details");
  await expect(form).toHaveAttribute("open", "");
  await form.getByLabel(/Applicant/).first().fill("K. Raghavan");
  await form.getByLabel(/address/i).fill("Thekkepat House, Mala");
  await form.getByLabel(/Walls/).fill("Laterite masonry in CM 1:6");
  await form.getByRole("button", { name: "Save details" }).click();
  await expect(page.getByTestId("ready-owner")).toHaveClass(/ok/);
  await expect(page.getByTestId("ready-spec")).toContainText("1 of 6 filled in");

  // the septic tank item sends the user to step 2, where the owner ticks it (never added by itself)
  await page.getByTestId("ready-tank").getByRole("button", { name: "Fix this" }).click();
  await expect(page.getByRole("button", { name: "Generate design options" })).toBeVisible();

  // the engineer's files are tucked away; the owner's one drawing is the big button
  await page.getByRole("button", { name: "Drawings", exact: true }).click();
  await expect(page.getByTestId("more-files")).not.toHaveAttribute("open", "");
  const [pdf] = await Promise.all([page.waitForEvent("download"), card.getByRole("button", { name: /Drawing for Panchayat \(PDF\)/ }).click()]);
  expect(pdf.suggestedFilename()).toMatch(/\.pdf$/);
  await page.screenshot({ path: `${SHOTS}/ready-02-after.png` });
});
