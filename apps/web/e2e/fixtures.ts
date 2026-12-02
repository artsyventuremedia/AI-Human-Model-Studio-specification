import { type Locator, type Page, expect, test as base } from "@playwright/test";

export const API = "http://localhost:8090/api/v1";
export const USERS = {
  owner: { email: "owner@example.com", password: "OwnerPassw0rd!" },
  other: { email: "other@example.com", password: "OtherPassw0rd!" },
  admin: { email: "admin@example.com", password: "AdminPassw0rd!" },
};

/** Collects uncaught page errors; every test asserts there were none. */
export const test = base.extend<{ pageErrors: string[] }>({
  pageErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("pageerror", (e) => errors.push(`${page.url()}: ${e.message}`));
      await use(errors);
      expect(errors, "uncaught page errors").toEqual([]);
    },
    { auto: true },
  ],
});
export { expect };

type Session = { access_token: string; refresh_token: string; user: { organizations: { id: string }[] } };

export async function apiLogin(email: string, password: string): Promise<Session> {
  const r = await fetch(`${API}/auth/login`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!r.ok) throw new Error(`login ${email}: ${r.status} ${await r.text()}`);
  return (await r.json()) as Session;
}

/** Signs in by seeding the persisted Zustand store (the same state the login page writes). */
export async function signIn(page: Page, who: keyof typeof USERS): Promise<Session> {
  const s = await apiLogin(USERS[who].email, USERS[who].password);
  const state = {
    state: {
      accessToken: s.access_token, refreshToken: s.refresh_token, user: s.user, orgId: s.user.organizations[0]?.id ?? null,
      executionMode: "auto", qualityMode: "balanced", targetDeviceId: null, theme: "dark", sidebarCollapsed: false,
      advancedMode: false, apiUrl: "http://localhost:8090",
    },
    version: 0,
  };
  await page.addInitScript((v) => {
    if (!sessionStorage.getItem("e2e-seeded")) {
      localStorage.setItem("ims-app", v);
      sessionStorage.setItem("e2e-seeded", "1");
    }
  }, JSON.stringify(state));
  return s;
}

export async function authed(token: string, path: string, init: RequestInit = {}) {
  return fetch(`${API}${path}`, {
    ...init,
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json", ...(init.headers || {}) },
  });
}

/** Input/select/textarea that follows a <Field> label (labels are siblings, not associated). */
export function field(page: Page | Locator, label: string) {
  return page
    .locator(`xpath=//label[normalize-space()="${label}"]/following-sibling::*[1]/descendant-or-self::*[self::input or self::textarea or self::select][1]`)
    .first();
}

export const NO_WORKER = /no .* worker is currently online/i;


export const ASSETS = `${__dirname}/assets`;
