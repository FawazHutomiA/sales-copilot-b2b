// Menjalankan backend (FastAPI) dan frontend (Next.js) sekaligus untuk `pnpm dev`.
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";

const root = join(import.meta.dirname, "..", "..");
const apiDir = join(root, "api");
const python =
  process.platform === "win32"
    ? join(apiDir, ".venv", "Scripts", "python.exe")
    : join(apiDir, ".venv", "bin", "python");

if (!existsSync(python)) {
  console.error(
    `Venv backend belum ada (${python}).\n` +
      "Buat dulu: cd api && python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt",
  );
  process.exit(1);
}

const children = [
  spawn(python, ["-m", "uvicorn", "main:app", "--env-file", ".env", "--port", "8010"], {
    cwd: apiDir,
    stdio: "inherit",
  }),
  spawn("pnpm", ["exec", "next", "dev", "--port", "3010"], {
    cwd: join(import.meta.dirname, ".."),
    stdio: "inherit",
    shell: process.platform === "win32",
  }),
];

let closing = false;
function shutdown(code = 0) {
  if (closing) return;
  closing = true;
  for (const c of children) c.kill("SIGTERM");
  setTimeout(() => process.exit(code), 500);
}

for (const c of children) c.on("exit", (code) => shutdown(code ?? 0));
process.on("SIGINT", () => shutdown());
process.on("SIGTERM", () => shutdown());
