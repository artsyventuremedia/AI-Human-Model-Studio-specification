/* Starts an isolated stack: fresh SQLite API on :8090 and the static web export on :3090. */
import { execFileSync, spawn } from "node:child_process";
import { mkdtempSync, openSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

export const API_PORT = 8090;
export const WEB_PORT = 3090;
const ROOT = resolve(__dirname, "../../..");
const WEB = resolve(__dirname, "..");
const PY = join(ROOT, ".venv-backend", "Scripts", "python.exe");
export const STATE_FILE = join(__dirname, ".state.json");

async function waitFor(url: string, ms = 120_000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    try {
      const r = await fetch(url);
      if (r.ok) return;
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`timeout waiting for ${url}`);
}

async function register(email: string, password: string, full_name: string) {
  const r = await fetch(`http://localhost:${API_PORT}/api/v1/auth/register`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ email, password, full_name, accept_terms: true }),
  });
  if (r.status !== 201) throw new Error(`register ${email}: ${r.status} ${await r.text()}`);
}

export default async function globalSetup() {
  const tmp = mkdtempSync(join(tmpdir(), "ims-pw-"));
  const env = {
    ...process.env,
    IMS_DATABASE_URL: `sqlite:///${join(tmp, "e2e.db").replace(/\\/g, "/")}`,
    IMS_ENVIRONMENT: "development",
    IMS_REDIS_URL: "",
    IMS_LOGIN_RATE_LIMIT_PER_MINUTE: "1000", // tests sign in many times from one IP; production default is 20
    IMS_CORS_ORIGINS: `["http://localhost:${WEB_PORT}","http://127.0.0.1:${WEB_PORT}"]`,
    IMS_BOOTSTRAP_ADMIN_EMAIL: "admin@example.com",
    IMS_BOOTSTRAP_ADMIN_PASSWORD: "AdminPassw0rd!",
    IMS_STORAGE_LOCAL_PATH: join(tmp, "storage"),
    IMS_SECRET_KEY: "playwright-secret-key-0123456789abcdef",
    IMS_WORKER_TOKEN: "playwright-worker-token",
  };
  const apiDir = join(ROOT, "services", "api");
  execFileSync(PY, ["-m", "alembic", "upgrade", "head"], { cwd: apiDir, env, stdio: "ignore" });
  const api = spawn(PY, ["-m", "uvicorn", "app.main:app", "--port", String(API_PORT)], {
    cwd: apiDir,
    env,
    stdio: ["ignore", openSync(join(tmp, "api.log"), "w"), openSync(join(tmp, "api.err.log"), "w")],
  });
  if (!process.env.E2E_SKIP_BUILD) {
    execFileSync(process.execPath, [join(ROOT, "node_modules", "next", "dist", "bin", "next"), "build"], {
      cwd: WEB,
      stdio: "inherit",
      env: { ...process.env, NEXT_OUTPUT: "export", NEXT_PUBLIC_API_URL: `http://localhost:${API_PORT}` },
    });
  }
  const web = spawn(process.execPath, [join(__dirname, "static-server.mjs"), join(WEB, "out"), String(WEB_PORT)], {
    stdio: "ignore",
  });
  writeFileSync(STATE_FILE, JSON.stringify({ pids: [api.pid, web.pid], tmp }));
  await waitFor(`http://localhost:${API_PORT}/health`);
  await waitFor(`http://localhost:${WEB_PORT}/login/`);
  // Accounts used across specs (registration is rate limited per IP, so create them once here).
  await register("owner@example.com", "OwnerPassw0rd!", "Owner One");
  await register("other@example.com", "OtherPassw0rd!", "Other Two");
}
