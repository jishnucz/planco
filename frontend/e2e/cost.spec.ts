import { expect, test } from "@playwright/test";
import { signInDemo } from "./signin";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";
test.beforeEach(async ({ page }) => { await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); }); });

test("easy mode: material quantities priced only with the user's own rates", async ({ page }) => {
  await page.goto("/");
  await signInDemo(page);
  await expect(page.getByRole("heading", { name: "My house plans" })).toBeVisible();
  const id = await page.evaluate(async () => {
    const r = await fetch("/api/projects", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${localStorage.getItem("kbp.token")}` },
      body: JSON.stringify({ name: "Cost check", demo: true }) });
    return (await r.json()).id as string;
  });
  await page.goto(`/#/p/${id}`);
  await page.getByRole("button", { name: "Drawings", exact: true }).click();
  const card = page.getByTestId("cost-card");
  await card.getByText("Materials and rough cost").click();
  await expect(card.getByRole("table")).toBeVisible();
  await expect(card.getByTestId("cost-total")).toHaveCount(0);  // no prices until the user gives a rate

  const rate = card.getByLabel(/^Rate for Interior wall painting area/);
  const qty = await page.evaluate(async (pid) => {
    const r = await fetch(`/api/projects/${pid}/quantities`, { headers: { Authorization: `Bearer ${localStorage.getItem("kbp.token")}` } });
    return ((await r.json()).items as { id: string; quantity: number }[]).find((i) => i.id === "paint-int")!.quantity;
  }, id);
  await rate.fill("30");
  await rate.press("Enter");
  await expect(page.getByTestId("save-status")).toContainText("rev");
  await expect(card.getByTestId("cost-total")).toHaveText(`₹${Math.round(qty * 30).toLocaleString("en-IN")}`);
  await card.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${SHOTS}/cost-01-priced.png` });

  await page.reload();  // the rate is saved with the plan
  await page.getByRole("button", { name: "Drawings", exact: true }).click();
  await page.getByTestId("cost-card").getByText("Materials and rough cost").click();
  await expect(page.getByTestId("cost-card").getByLabel(/^Rate for Interior wall painting area/)).toHaveValue("30");
});
