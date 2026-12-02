import { NO_WORKER, expect, field, signIn, test } from "./fixtures";

test("model creation queues a real job and shows the honest no-worker message", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/create/");
  await page.getByRole("button", { name: /Indian Ethnic Model/ }).click();
  await page.getByRole("button", { name: "Male", exact: true }).click();
  await page.locator('input[type="range"]').first().fill("34");
  await expect(page.getByText("34", { exact: true }).first()).toBeVisible();
  await field(page, "Describe your model (natural language)").fill("A confident groom in an ivory sherwani, warm smile");
  await page.getByRole("button", { name: /Generate candidates/ }).click();

  const card = page.getByText(NO_WORKER).first();
  await expect(card).toBeVisible();
  await expect(page.getByText(/^queued$/i).first()).toBeVisible();
  // No images are fabricated while no worker exists.
  await expect(page.locator("main img")).toHaveCount(0);
});

test("content policy rejection is shown with reasons", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/create/");
  await field(page, "Describe your model (natural language)").fill("nude beach photo");
  await page.getByRole("button", { name: /Generate candidates/ }).click();
  await expect(page.getByText(/Blocked by content policy \(sexual\)/)).toBeVisible();
});

test("project management: create, rename, folder, archive/unarchive", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/projects/");
  await page.getByRole("button", { name: "New project" }).click();
  const dlg = page.getByRole("dialog");
  await field(dlg, "Name").fill("Spring Bridal 2027");
  await field(dlg, "Tags").fill("bridal, spring");
  await dlg.getByRole("button", { name: "Create" }).click();
  await expect(page).toHaveURL(/projects\/?\?id=/);
  await expect(page.getByText("Spring Bridal 2027").first()).toBeVisible();

  await page.getByRole("button", { name: "Edit" }).click();
  await field(page.getByRole("dialog"), "Name").fill("Spring Bridal 2027 — Final");
  await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Spring Bridal 2027 — Final").first()).toBeVisible();

  await page.getByRole("button", { name: "New folder" }).click();
  await field(page.getByRole("dialog"), "Name").fill("Selects");
  await page.getByRole("dialog").getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Selects").first()).toBeVisible();

  await page.getByRole("button", { name: "Archive" }).click();
  await expect(page.getByText("Archived", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Unarchive" }).click();
  await expect(page.getByRole("button", { name: "Archive" })).toBeVisible();
  // revision log records the changes
  await expect(page.getByText(/rev [3-9]/).first()).toBeVisible();
});
