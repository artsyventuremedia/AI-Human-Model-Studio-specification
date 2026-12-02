import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, unlinkSync } from "node:fs";
import { STATE_FILE } from "./global-setup";

export default async function globalTeardown() {
  if (!existsSync(STATE_FILE)) return;
  const { pids } = JSON.parse(readFileSync(STATE_FILE, "utf8")) as { pids: number[] };
  for (const pid of pids) {
    try {
      // Only the processes this suite started (and their children).
      if (process.platform === "win32") execFileSync("taskkill", ["/PID", String(pid), "/T", "/F"], { stdio: "ignore" });
      else process.kill(pid);
    } catch {
      /* already gone */
    }
  }
  unlinkSync(STATE_FILE);
}
