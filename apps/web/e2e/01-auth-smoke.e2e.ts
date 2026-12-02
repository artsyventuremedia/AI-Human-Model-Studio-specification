import { expect, field, signIn, test } from "./fixtures";

test("register (accept terms) -> onboarding -> dashboard totals", async ({ page }) => {
  await page.goto("/register/");
  await field(page, "Full name").fill("Riya Test");
  await field(page, "Email").fill(`ui-${Date.now()}@example.com`);
  await field(page, "Password").fill("UiPassw0rdOk");
  const submit = page.getByRole("button", { name: "Create account" });
  await expect(submit).toBeDisabled(); // terms not yet accepted
  await page.getByLabel("I accept the responsible-use terms").check();
  await submit.click();

  await expect(page).toHaveURL(/\/onboarding\/?$/);
  await page.getByRole("button", { name: /Fashion|Brand|E-commerce|Agency|Creator/i }).first().click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Enter the studio" }).click();

  await expect(page).toHaveURL(/\/dashboard\/?$/);
  await expect(page.getByText("Welcome back, Riya")).toBeVisible();
  for (const label of ["Models", "Images", "Credits", "Storage"]) await expect(page.getByText(label, { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/GPU execution status/)).toBeVisible();
});

test("login page rejects bad credentials with a visible error", async ({ page }) => {
  await page.goto("/login/");
  await field(page, "Email").fill("owner@example.com");
  await field(page, "Password").fill("wrong-password");
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page.getByText(/Invalid email or password/i)).toBeVisible();
});

const SIDEBAR = [
  "Dashboard", "Model Creation", "Model Library", "Identity Studio", "Photoshoot Studio", "Clothing Studio",
  "E-commerce Studio", "Image Editor", "Influencer Studio", "Brand Ambassadors", "Campaigns",
  "Asset Gallery", "Projects", "Billing", "Settings",
];

test("every sidebar route renders without crashing", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/dashboard/");
  for (const label of SIDEBAR) {
    await page.getByRole("link", { name: label, exact: true }).first().click();
    await expect(page.locator("h1").first()).toBeVisible();
    await expect(page.getByText(/Application error|Unhandled Runtime Error|This page could not be found/i)).toHaveCount(0);
  }
  // non-admins don't see Administration
  await expect(page.getByRole("link", { name: "Administration" })).toHaveCount(0);
});
