// Downloads the browser ONNX model from its GitHub Release and verifies it against manifest.json.
// The weights are CC BY-NC-SA 4.0 and are not versioned in Git (see NOTICE.md).
//
// Usage: npm run fetch-model            (skips the download when the local file already matches)
// Override the source with DERMAI_MODEL_URL, e.g. a mirror or a local server.
import { createHash } from 'node:crypto';
import { createWriteStream, existsSync, readFileSync, renameSync, rmSync } from 'node:fs';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';

const RELEASE_BASE = 'https://github.com/wilmer-FP/dermai/releases/download';

const root = new URL('../public/models/dermai/', import.meta.url);
const manifest = JSON.parse(readFileSync(new URL('manifest.json', root), 'utf8'));
const target = fileURLToPath(new URL(manifest.file, root));
const partial = `${target}.part`;
const url = process.env.DERMAI_MODEL_URL
  ?? `${RELEASE_BASE}/model-v${manifest.version}/${manifest.name}-${manifest.version}.onnx`;

function sha256(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex');
}

function matchesManifest(path) {
  const data = readFileSync(path);
  return data.length === manifest.bytes && createHash('sha256').update(data).digest('hex') === manifest.sha256;
}

if (existsSync(target) && matchesManifest(target)) {
  console.log(`Model already present and verified: ${manifest.name} v${manifest.version}`);
  process.exit(0);
}

console.log(`Downloading ${manifest.name} v${manifest.version} (${(manifest.bytes / 2 ** 20).toFixed(1)} MiB) from ${url}`);
const response = await fetch(url);
if (!response.ok || !response.body) {
  throw new Error(`Download failed: HTTP ${response.status} ${response.statusText} for ${url}`);
}

try {
  await pipeline(Readable.fromWeb(response.body), createWriteStream(partial));
  const digest = sha256(partial);
  if (digest !== manifest.sha256) {
    throw new Error(`SHA-256 mismatch: expected ${manifest.sha256}, got ${digest}`);
  }
  renameSync(partial, target);
} finally {
  rmSync(partial, { force: true });
}
console.log(`Verified ${manifest.file}, SHA-256 ${manifest.sha256}`);
