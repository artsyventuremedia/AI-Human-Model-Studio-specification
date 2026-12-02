import { ASSETS, NO_WORKER, expect, field, signIn, test } from "./fixtures";

test("asset gallery loads (empty state, no fake images)", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/gallery/");
  await expect(page.getByRole("heading", { name: "Asset Gallery" })).toBeVisible();
  await expect(page.locator("main img")).toHaveCount(0);
});

test("editor: upload an image and submit an upscale -> queued edit job", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/editor/");
  await page.locator('input[type="file"]').first().setInputFiles(`${ASSETS}/photo.png`);
  // the uploaded source is previewed in the workspace (served via a signed URL from the API)
  await expect(page.locator("main img").first()).toBeVisible();
  await field(page, "Operation").selectOption("upscale");
  await field(page, "Scale").selectOption("2");
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByText(NO_WORKER).first()).toBeVisible();
  await expect(page.getByText(/Upscale/).first()).toBeVisible();
});

test("clothing studio: upload a product -> listed with colour profile", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/clothing/");
  await page.getByRole("button", { name: "Upload product" }).click();
  const dlg = page.getByRole("dialog");
  await field(dlg, "Product name").fill("Red Silk Kurta");
  await field(dlg, "SKU").fill("KRT-001");
  await dlg.locator('input[type="file"]').first().setInputFiles(`${ASSETS}/product.png`);
  await dlg.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByText("Red Silk Kurta").first()).toBeVisible();
  await page.getByText("Red Silk Kurta").first().click();
  // dominant colour swatches (product detail) come from the API's server-side colour analysis
  await expect(page.locator('span[title$="%"]').first()).toBeVisible();
});
