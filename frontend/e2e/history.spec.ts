import { expect, test } from "@playwright/test";
import { signInDemo } from "./signin";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";
test.beforeEach(async ({ page }) => { await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); }); });

test("easy mode: keep a copy, see what changed, go back to it", async ({ page }) => {
  await page.goto("/");
  await signInDemo(page);
  await expect(page.getByRole("heading", { name: "My house plans" })).toBeVisible();
  const id = await page.evaluate(async () => {
    const r = await fetch("/api/projects", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${localStorage.getItem("kbp.token")}` },
      body: JSON.stringify({ name: "History check", demo: true }) });
    return (await r.json()).id as string;
  });
  await page.goto(`/#/p/${id}`);
  const card = page.getByTestId("easy-history");
  await expect(card).toContainText("No changes: the plan is the same as initial.");  // every new plan keeps its first state

  await card.getByPlaceholder(/Name this copy/).fill("Before the change");
  await card.getByRole("button", { name: "Keep a copy" }).click();
  await expect(card.getByRole("combobox")).toContainText("Before the change");
  await card.getByRole("combobox").selectOption({ index: 0 });  // newest first
  await expect(card).toContainText("No changes: the plan is the same as before the change.");

  await page.getByLabel("Message the design assistant").fill("Increase the living room by 2 feet");
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByRole("button", { name: "Approve" }).last().click();
  await expect(card.getByRole("listitem").filter({ hasText: /Changed: Living/ })).toBeVisible();
  await card.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${SHOTS}/history-01-changes.png` });

  page.once("dialog", (d) => void d.accept());
  await card.getByRole("button", { name: "Go back to before the change" }).click();
  await expect(card).toContainText("No changes: the plan is the same as before the change.");
  await expect(card.getByRole("combobox")).toContainText("Before restoring");  // the newer plan was kept
});
