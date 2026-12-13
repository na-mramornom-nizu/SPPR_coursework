import { copyFile, mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const destination = path.join(root, "static", "selection", "fonts");
const source = path.join(root, "node_modules", "@fontsource-variable", "manrope");
await mkdir(destination, { recursive: true });
for (const subset of ["latin", "cyrillic"]) {
  const filename = `manrope-${subset}-wght-normal.woff2`;
  await copyFile(path.join(source, "files", filename), path.join(destination, filename));
}
await copyFile(path.join(source, "LICENSE"), path.join(destination, "MANROPE-LICENSE.txt"));

const notices = [];
for (const name of ["motion", "framer-motion", "motion-dom", "motion-utils", "tailwindcss"]) {
  const filename = name === "tailwindcss" ? "LICENSE" : "LICENSE.md";
  const license = await readFile(path.join(root, "node_modules", name, filename), "utf8");
  notices.push(`${name}\n${"=".repeat(name.length)}\n${license}`);
}
await writeFile(path.join(destination, "..", "THIRD-PARTY-NOTICES.txt"), notices.join("\n\n"));
