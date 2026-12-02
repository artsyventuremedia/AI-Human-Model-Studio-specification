import { apiLogin, authed, expect, signIn, test } from "./fixtures";

test("theme toggle persists across reloads", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/settings/");
  const html = page.locator("html");
  await expect(html).toHaveClass(/dark/);
  await page.getByRole("button", { name: "Toggle theme" }).click();
  await expect(html).not.toHaveClass(/dark/);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(html).not.toHaveClass(/dark/);
  await page.getByRole("button", { name: "Toggle theme" }).click(); // restore
  await expect(html).toHaveClass(/dark/);
});

test("MFA setup shows a QR code and secret", async ({ page }) => {
  await signIn(page, "other");
  await page.goto("/settings/");
  await page.getByRole("tab", { name: "Security" }).click();
  await page.getByRole("button", { name: "Set up authenticator app" }).click();
  const qr = page.getByAltText("Scan with your authenticator app");
  await expect(qr).toBeVisible();
  expect(await qr.getAttribute("src")).toMatch(/^data:image\/png;base64,/);
  await expect(page.locator("p.font-mono").filter({ hasText: /^[A-Z2-7]{16,}$/ })).toBeVisible();
});

test("API key is shown once and listed by prefix", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/settings/");
  await page.getByRole("tab", { name: "API keys" }).click();
  const keyName = `ci-pipeline-${Date.now().toString(36)}`; // unique: safe under --repeat-each
  await page.getByPlaceholder("Key name").fill(keyName);
  const [resp] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/api/v1/api-keys") && r.request().method() === "POST"),
    page.getByRole("button", { name: "Create" }).click(),
  ]);
  expect(resp.status(), await resp.text()).toBe(201);
  const dlg = page.getByRole("dialog", { name: "Copy your API key now" });
  const value = await dlg.getByRole("textbox").inputValue();
  expect(value).toMatch(/^ims_/);
  await dlg.getByRole("button", { name: "Close" }).click();
  await expect(page.getByText(keyName)).toBeVisible();
  await expect(page.getByText(value)).toHaveCount(0); // full key never shown again
});

test("admin: overview, users, AI registry blocks prohibited licences", async ({ page }) => {
  const s = await signIn(page, "admin");
  await page.goto("/dashboard/");
  await page.getByRole("link", { name: "Administration" }).click();
  await expect(page.getByText("Workers online")).toBeVisible();
  await page.getByRole("tab", { name: "Users" }).click();
  await expect(page.getByText("owner@example.com")).toBeVisible();
  await page.getByRole("tab", { name: "AI models" }).click();
  const row = page.locator("tr", { hasText: "InsightFace" });
  await expect(row.getByText("Prohibited")).toBeVisible();
  await expect(row.getByRole("button", { name: "Activate" })).toBeDisabled();
  // ...and the API refuses activation even if the UI were bypassed.
  const models = (await (await authed(s.access_token, "/admin/ai-models")).json()) as { id: string; name: string }[];
  const insight = models.find((m) => /insightface/i.test(m.name));
  expect(insight, JSON.stringify(models).slice(0, 400)).toBeTruthy();
  const r = await authed(s.access_token, `/admin/ai-models/${insight!.id}`, { method: "PATCH", body: JSON.stringify({ is_active: true }) });
  expect(r.status).toBe(409);
});

test("non-admins get no administration access", async ({ page }) => {
  await signIn(page, "owner");
  await page.goto("/admin/");
  await expect(page.getByText("Administrator access required")).toBeVisible();
});

test("tenancy: another user cannot see the first user's project", async ({ page }) => {
  const owner = await apiLogin("owner@example.com", "OwnerPassw0rd!");
  const r = await authed(owner.access_token, "/projects", { method: "POST", body: JSON.stringify({ name: "Owner Secret Project" }) });
  const project = (await r.json()) as { id: string };
  await signIn(page, "other");
  await page.goto("/projects/");
  await expect(page.getByText("No projects.")).toBeVisible();
  await expect(page.getByText("Owner Secret Project")).toHaveCount(0);
  await page.goto(`/projects/?id=${project.id}`);
  await expect(page.getByText("Owner Secret Project")).toHaveCount(0);
});
