// Runs once before the tests: starts from clean fictional data and saves a signed-in session for every role.
import { chromium, type FullConfig } from "@playwright/test";
import { mkdirSync } from "node:fs";
import path from "node:path";
import { BASE_URL, loadBase, loginThroughScreen, resetAll, type Who } from "./helpers";

const ROLES: Who[] = ["admin", "admin2", "approver", "approver2", "approveronly", "hr", "employee", "nopayroll", "taxhr", "both", "super"];

export default async function globalSetup(_config: FullConfig): Promise<void> {
  if (process.env.E2E_KEEP) loadBase(); else resetAll();       // E2E_KEEP=1 keeps the data of the previous run (to re-run one test while fixing it)
  const authDir = path.resolve(__dirname, ".auth");
  mkdirSync(authDir, { recursive: true });
  const browser = await chromium.launch({ channel: "chrome" });
  for (const who of ROLES) {
    const context = await browser.newContext({ baseURL: BASE_URL });
    await loginThroughScreen(await context.newPage(), who);
    await context.storageState({ path: path.join(authDir, `${who}.json`) });
    await context.close();
  }
  await browser.close();
}
