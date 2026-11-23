import { expect, test, type Page } from "@playwright/test";
import { signInDemo } from "./signin";

const SHOTS = process.env.E2E_SHOTS ?? "test-results";
test.beforeEach(async ({ page }) => { await page.addInitScript(() => { localStorage.setItem("kbp.mode", "easy"); localStorage.setItem("kbp.lang", "en"); }); });

/** A plain 800 x 600 picture of a 3-room sketch, drawn in the browser (no third-party drawing). */
async function sketch(page: Page): Promise<Buffer> {
  const url = await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = 800; c.height = 600;
    const g = c.getContext("2d")!;
    g.fillStyle = "#fff"; g.fillRect(0, 0, 800, 600);
    g.strokeStyle = "#222"; g.lineWidth = 4;
    g.strokeRect(100, 100, 300, 400); g.strokeRect(400, 100, 300, 200); g.strokeRect(400, 300, 300, 200);
    return c.toDataURL("image/png");
  });
  return Buffer.from(url.split(",")[1], "base64");
}

/** Drag on the picture from one point to another, in picture pixels. */
async function box(page: Page, x0: number, y0: number, x1: number, y1: number) {
  const svg = page.getByTestId("trace-svg");
  const b = (await svg.boundingBox())!;
  const k = b.width / 800;
  await page.mouse.move(b.x + x0 * k, b.y + y0 * k);
  await page.mouse.down();
  await page.mouse.move(b.x + ((x0 + x1) / 2) * k, b.y + ((y0 + y1) / 2) * k);
  await page.mouse.move(b.x + x1 * k, b.y + y1 * k);
  await page.mouse.up();
}

test("trace a sketch yourself (no AI): scale, rooms, sizes, build", async ({ page }) => {
  await page.goto("/");
  await signInDemo(page);
  await page.getByRole("button", { name: "Start a new house plan" }).click();
  await page.getByRole("button", { name: "Scan a sketch" }).click();
  await page.getByLabel("Trace a picture yourself").setInputFiles({ name: "sketch.png", mimeType: "image/png", buffer: await sketch(page) });
  await expect(page.getByRole("dialog", { name: "Trace your drawing" })).toBeVisible();

  // scale: the 300 px top edge of the right-hand rooms is written as 3 m
  await page.getByLabel("Sizes on the drawing are in").selectOption("m");
  const svg = page.getByTestId("trace-svg");
  const b = (await svg.boundingBox())!;
  const k = b.width / 800;
  await page.mouse.click(b.x + 400 * k, b.y + 100 * k);
  await page.mouse.click(b.x + 700 * k, b.y + 100 * k);
  await page.getByLabel("That measurement is").fill("3");
  await expect(page.getByText("Scale set.")).toBeVisible();
  await page.getByRole("button", { name: "Next: draw the rooms" }).click();

  await box(page, 100, 100, 400, 500);  // left: typed size wins over the scale
  const form = page.getByTestId("trace-room-form");
  await form.getByLabel("Room").selectOption("living");
  await form.getByLabel("Size written, first number").fill("4");
  await form.getByLabel("Size written, second number").fill("3");
  await box(page, 403, 102, 700, 300);  // snaps to the living room edge; sized by the scale
  await box(page, 400, 300, 700, 500);
  await form.getByLabel("Room").selectOption("kitchen");
  await page.screenshot({ path: `${SHOTS}/trace-01-rooms.png` });
  await page.getByRole("button", { name: "Check and build from my tracing" }).click();

  await expect(page.getByRole("dialog", { name: "Trace your drawing" })).toHaveCount(0);
  await expect(page.getByText("(confidence: high)")).toBeVisible();
  await page.getByRole("button", { name: /Build 2D and 3D from this plan \(3\)/ }).click();
  await expect(page.getByTestId("save-status")).toContainText("rev 2");  // the built plan is saved
  const rooms = await page.evaluate(async () => {
    const id = /#\/p\/(\w+)/.exec(location.hash)![1];
    const r = await fetch(`/api/projects/${id}`, { headers: { Authorization: `Bearer ${localStorage.getItem("kbp.token")}` } });
    return ((await r.json()).analysis.derived.floors[0].rooms as { name: string; clear_width: number; clear_depth: number }[])
      .map((x) => [x.name, Math.round(x.clear_width / 10) / 100, Math.round(x.clear_depth / 10) / 100]);
  });
  expect(rooms.map((r) => r[0]).sort()).toEqual(["Bedroom 1", "Kitchen", "Living / drawing"]);
  const living = rooms.find((r) => r[0] === "Living / drawing")!;
  expect(living[1]).toBeCloseTo(3, 0);  // 4 x 3 typed, the longer size along the taller box
  expect(living[2]).toBeCloseTo(4, 0);
  await page.screenshot({ path: `${SHOTS}/trace-02-built.png` });
});
