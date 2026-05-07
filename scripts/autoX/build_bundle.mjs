import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(scriptDir, "../..");
const templatePath = join(scriptDir, "bubble_capture.js");
const outputPath = join(scriptDir, "bubble_capture.local.js");
const envPath = findEnvPath();

if (!envPath) {
  throw new Error("Missing .env. Put it at .env or scripts/autoX/.env");
}

const env = parseEnv(readFileSync(envPath, "utf8"));
const requiredKeys = ["WEBHOOK_SECRET"];

for (const key of requiredKeys) {
  if (!env[key]) throw new Error(`Missing ${key} in ${envPath}`);
}

let output = readFileSync(templatePath, "utf8");

const replacements = {
  __WEBHOOK_SECRET__: env.WEBHOOK_SECRET,
  "https://bubble-automation.onrender.com/bubble-message":
    env.BACKEND_URL || "https://bubble-automation.onrender.com/bubble-message",
  "com.dearu.bubble.jyp": env.BUBBLE_PACKAGE || "com.dearu.bubble.jyp",
  sullyoon: env.ARTIST || "sullyoon",
  "설유니": env.ROOM || "설유니",
};

for (const [from, to] of Object.entries(replacements)) {
  output = output.split(from).join(escapeForJsString(to));
}

if (env.SPEAKER_NAMES) {
  const speakerNames = env.SPEAKER_NAMES.split(",")
    .map((value) => value.trim())
    .filter(Boolean);
  output = output.replace(
    /speakerNames: \[[^\]]+\]/,
    `speakerNames: ${JSON.stringify(speakerNames)}`
  );
}

writeFileSync(outputPath, output);
console.log(`Wrote ${outputPath}`);

function findEnvPath() {
  const candidates = [join(scriptDir, ".env"), join(repoRoot, ".env")];
  return candidates.find((candidate) => existsSync(candidate));
}

function parseEnv(content) {
  const env = {};

  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;

    const separatorIndex = line.indexOf("=");
    if (separatorIndex === -1) continue;

    const key = line.slice(0, separatorIndex).trim();
    const value = unquote(line.slice(separatorIndex + 1).trim());
    env[key] = value;
  }

  return env;
}

function unquote(value) {
  if (
    (value.startsWith('"') && value.endsWith('"')) ||
    (value.startsWith("'") && value.endsWith("'"))
  ) {
    return value.slice(1, -1);
  }
  return value;
}

function escapeForJsString(value) {
  return value.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
}
