import { expect, field, signIn, test } from "./fixtures";

test("brand -> ambassador -> captions carry AI + paid-partnership disclosure", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/brands/");
  await page.getByRole("button", { name: "New brand" }).click();
  let dlg = page.getByRole("dialog");
  await field(dlg, "Brand name").fill("Lumen Skincare");
  await field(dlg, "Colour palette").fill("#0F172A, ivory");
  await field(dlg, "Tone of voice").fill("warm, premium");
  await dlg.getByRole("button", { name: "Create" }).click();
  await expect(page.getByText("Lumen Skincare").first()).toBeVisible();

  await page.getByRole("button", { name: "New ambassador" }).click();
  dlg = page.getByRole("dialog");
  await field(dlg, "Name").fill("Lumi");
  const brandSelect = field(dlg, "Brand");
  if (await brandSelect.count()) await brandSelect.selectOption({ label: "Lumen Skincare" });
  await dlg.getByRole("button", { name: "Create" }).click();
  await expect(page).toHaveURL(/brands\/?\?id=.*&ambassador=/);
  await page.getByRole("tab", { name: "Content & captions" }).click();
  await field(page, "Topic").fill("new vitamin C serum launch");
  await page.getByRole("button", { name: "Write captions" }).click();
  await expect(page.getByText(/#ad · Paid partnership/).first()).toBeVisible();
  await expect(page.getByText(/AI-generated virtual persona/).first()).toBeVisible();
});

test("influencer persona can be created and edited", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/influencers/");
  await page.getByRole("button", { name: "New influencer" }).click();
  const dlg = page.getByRole("dialog");
  await field(dlg, "Name").fill("Aria Sen");
  await field(dlg, "Handle").fill("@aria.creates");
  await field(dlg, "Content themes").fill("street style, travel");
  await dlg.getByRole("button", { name: "Create" }).click();
  await expect(page).toHaveURL(/influencers\/?\?id=/);
  await expect(page.getByText("Aria Sen").first()).toBeVisible();
  // generation needs a saved identity; the UI disables it honestly rather than faking output
  await page.getByRole("tab", { name: "Content & captions" }).click();
  await expect(page.getByRole("button", { name: "Generate", exact: true })).toBeDisabled();
});
