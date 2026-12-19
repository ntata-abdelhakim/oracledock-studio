import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = join(here, "../../../..");

/** Read a single key from the repository .env without loading every secret. */
function fromDotEnv(key: string): string | undefined {
  try {
    const content = readFileSync(join(repoRoot, ".env"), "utf8");
    for (const raw of content.split(/\r?\n/)) {
      const line = raw.trim();
      if (!line || line.startsWith("#")) continue;
      const match = /^([A-Z0-9_]+)\s*=\s*(.*)$/.exec(line);
      if (match && match[1] === key) {
        return match[2].replace(/^["']|["']$/g, "");
      }
    }
  } catch {
    // A missing .env is reported by the setup failure message instead.
  }
  return undefined;
}

export function credentials(): { username: string; password: string } {
  const username =
    process.env.STUDIO_E2E_USER ??
    process.env.STUDIO_ADMIN_USER ??
    fromDotEnv("STUDIO_ADMIN_USER") ??
    "admin";
  const password =
    process.env.STUDIO_E2E_PASSWORD ??
    process.env.STUDIO_ADMIN_PASSWORD ??
    fromDotEnv("STUDIO_E2E_PASSWORD");
  if (!password) {
    throw new Error(
      "No E2E password found. Set STUDIO_E2E_PASSWORD (or STUDIO_ADMIN_PASSWORD) " +
        "in the environment or in the repository .env before running the browser suite.",
    );
  }
  return { username, password };
}

export function dotEnvPresent(): boolean {
  return existsSync(join(repoRoot, ".env"));
}
