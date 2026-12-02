import { describe, expect, it, vi } from "vitest";
import { ApiError, buildQuery, createApiClient, websocketUrl, type Tokens } from "../src/index";

function json(status: number, body: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function setup(responses: ((url: string, init: RequestInit) => Response)[]) {
  let tokens: Tokens | null = { accessToken: "a1", refreshToken: "r1" };
  const calls: { url: string; init: RequestInit }[] = [];
  const onAuthFailure = vi.fn();
  const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const u = String(input);
    calls.push({ url: u, init: init ?? {} });
    const next = responses.shift();
    if (!next) throw new Error(`unexpected request ${u}`);
    return next(u, init ?? {});
  });
  const client = createApiClient({
    baseUrl: () => "http://api.test/",
    getTokens: () => tokens,
    setTokens: (t) => {
      tokens = t;
    },
    getContext: () => ({ orgId: "org-1", executionMode: "local", qualityMode: "max_identity", targetDeviceId: "dev-9" }),
    onAuthFailure,
    fetchImpl: fetchImpl as unknown as typeof fetch,
  });
  return { client, calls, onAuthFailure, getTokens: () => tokens };
}

describe("api-client", () => {
  it("sends auth, org and execution headers", async () => {
    const { client, calls } = setup([() => json(200, { ok: true })]);
    await client.get("/dashboard", { a: 1, empty: "", list: ["x", "y"] });
    const h = calls[0].init.headers as Record<string, string>;
    expect(calls[0].url).toBe("http://api.test/api/v1/dashboard?a=1&list=x&list=y");
    expect(h.Authorization).toBe("Bearer a1");
    expect(h["X-Org-Id"]).toBe("org-1");
    expect(h["X-Execution-Mode"]).toBe("local");
    expect(h["X-Quality-Mode"]).toBe("max_identity");
    expect(h["X-Target-Device"]).toBe("dev-9");
  });

  it("omits auth headers for anonymous requests", async () => {
    const { client, calls } = setup([() => json(200, {})]);
    await client.post("/auth/login", { email: "a@b.c" }, { anonymous: true });
    const h = calls[0].init.headers as Record<string, string>;
    expect(h.Authorization).toBeUndefined();
    expect(h["X-Org-Id"]).toBeUndefined();
    expect(h["Content-Type"]).toBe("application/json");
  });

  it("refreshes once on 401 and retries with the new token", async () => {
    const { client, calls, getTokens } = setup([
      () => json(401, { detail: "expired" }),
      () => json(200, { access_token: "a2", refresh_token: "r2" }),
      () => json(200, { value: 42 }),
    ]);
    const res = await client.get<{ value: number }>("/auth/me");
    expect(res.value).toBe(42);
    expect(calls[1].url).toBe("http://api.test/api/v1/auth/refresh");
    expect(JSON.parse(String(calls[1].init.body))).toEqual({ refresh_token: "r1" });
    expect((calls[2].init.headers as Record<string, string>).Authorization).toBe("Bearer a2");
    expect(getTokens()).toEqual({ accessToken: "a2", refreshToken: "r2" });
  });

  it("shares one refresh between concurrent 401s", async () => {
    const { client, calls } = setup([
      () => json(401, {}),
      () => json(401, {}),
      () => json(200, { access_token: "a2", refresh_token: "r2" }),
      () => json(200, { n: 1 }),
      () => json(200, { n: 2 }),
    ]);
    const [a, b] = await Promise.all([client.get<{ n: number }>("/x"), client.get<{ n: number }>("/y")]);
    expect([a.n, b.n].sort()).toEqual([1, 2]);
    expect(calls.filter((c) => c.url.endsWith("/auth/refresh"))).toHaveLength(1);
  });

  it("signs out when refresh fails", async () => {
    const { client, onAuthFailure, getTokens } = setup([() => json(401, {}), () => json(401, { detail: "revoked" }), () => json(401, { detail: "nope" })]);
    await expect(client.get("/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(onAuthFailure).toHaveBeenCalledOnce();
    expect(getTokens()).toBeNull();
  });

  it("exposes content-policy reasons", async () => {
    const { client } = setup([
      () => json(422, { detail: { error: "content_policy", reasons: ["minor"], message: "Request violates policy" } }),
    ]);
    const err = (await client.post("/generation/generate", {}).catch((e) => e)) as ApiError;
    expect(err.status).toBe(422);
    expect(err.policyReasons).toEqual(["minor"]);
    expect(err.message).toBe("Request violates policy");
  });

  it("formats FastAPI validation errors", () => {
    const e = new ApiError(422, [{ loc: ["body", "name"], msg: "Field required" }]);
    expect(e.message).toBe("name: Field required");
  });

  it("builds absolute urls and websocket urls", () => {
    const { client } = setup([]);
    expect(client.url("/api/v1/assets/files/x.png?exp=1&sig=2")).toBe("http://api.test/api/v1/assets/files/x.png?exp=1&sig=2");
    expect(client.url("https://cdn/x.png")).toBe("https://cdn/x.png");
    expect(websocketUrl(client, "tok", "o1")).toBe("ws://api.test/api/v1/ws?token=tok&org_id=o1");
    expect(buildQuery({})).toBe("");
  });

  it("returns undefined for 204 and blobs when requested", async () => {
    const { client } = setup([() => new Response(null, { status: 204 }), () => new Response("zipdata", { status: 200 })]);
    expect(await client.del("/projects/1")).toBeUndefined();
    const blob = await client.post<Blob>("/assets/images/export", { image_ids: [] }, { blob: true });
    expect(await blob.text()).toBe("zipdata");
  });
});
