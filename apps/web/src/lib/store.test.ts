import { beforeEach, describe, expect, it } from "vitest";
import { hasPermission, isAdmin, useApp } from "./store";
import type { User } from "./types";
import { passwordProblems, splitList, titleCase } from "./utils";

const user = (over: Partial<User> = {}): User => ({
  id: "u1",
  created_at: "",
  updated_at: "",
  email: "a@b.c",
  full_name: "A",
  is_active: true,
  is_suspended: false,
  suspension_reason: null,
  roles: ["creator"],
  permissions: ["studio:use"],
  organizations: [
    { id: "o1", name: "Personal", slug: "p", role: "owner", plan: "creator", is_personal: true },
    { id: "o2", name: "Team", slug: "t", role: "member", plan: "business", is_personal: false },
  ],
  settings: { theme: "light", default_candidates: 4, default_resolution: "", advanced_mode: true, preferences: {} },
  ...over,
});

describe("app store", () => {
  beforeEach(() => {
    localStorage.clear();
    useApp.getState().signOut();
    useApp.setState({ orgId: null });
  });

  it("sets the session, picks the first org and applies user settings", () => {
    useApp.getState().setSession({ accessToken: "a", refreshToken: "r", user: user() });
    const s = useApp.getState();
    expect(s.accessToken).toBe("a");
    expect(s.orgId).toBe("o1");
    expect(s.theme).toBe("light");
    expect(s.advancedMode).toBe(true);
  });

  it("keeps a previously selected org only if the user still belongs to it", () => {
    useApp.setState({ orgId: "o2" });
    useApp.getState().setSession({ accessToken: "a", refreshToken: "r", user: user() });
    expect(useApp.getState().orgId).toBe("o2");
    useApp.setState({ orgId: "gone" });
    useApp.getState().setSession({ accessToken: "a", refreshToken: "r", user: user() });
    expect(useApp.getState().orgId).toBe("o1");
  });

  it("persists tokens and clears them on sign-out", () => {
    useApp.getState().setTokens({ accessToken: "x", refreshToken: "y" });
    expect(localStorage.getItem("ims-app")).toContain('"accessToken":"x"');
    useApp.getState().signOut();
    expect(useApp.getState().accessToken).toBeNull();
    expect(useApp.getState().user).toBeNull();
  });

  it("normalises the API url", () => {
    useApp.getState().setApiUrl("https://studio.example.com///");
    expect(useApp.getState().apiUrl).toBe("https://studio.example.com");
  });

  it("evaluates permissions", () => {
    expect(hasPermission(user(), "studio:use")).toBe(true);
    expect(hasPermission(user(), "admin:users")).toBe(false);
    expect(hasPermission(user({ permissions: ["*"] }), "admin:users")).toBe(true);
    expect(isAdmin(user())).toBe(false);
    expect(isAdmin(user({ permissions: ["consent:verify"] }))).toBe(true);
  });
});

describe("utils", () => {
  it("mirrors the API password policy", () => {
    expect(passwordProblems("short")).toHaveLength(3);
    expect(passwordProblems("Longenough1")).toEqual([]);
  });
  it("splits lists and title-cases identifiers", () => {
    expect(splitList(" a, b ,,c ")).toEqual(["a", "b", "c"]);
    expect(titleCase("three_quarter-view")).toBe("Three Quarter View");
  });
});
