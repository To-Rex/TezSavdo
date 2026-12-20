// Build'dan keyin dist/client ichidagi matnli fayllar yoniga oldindan siqilgan
// .br va .gz nusxalarni qo'yadi. Backend (apps/frontend/spa.py) brauzer qabul
// qilsa shu nusxani beradi — har so'rovda siqishga CPU sarflanmaydi va eng
// yuqori siqish darajasi ishlatiladi. Faqat Node'ning o'z modullari kerak.
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { brotliCompressSync, constants, gzipSync } from "node:zlib";

const ROOT = fileURLToPath(new URL("../dist/client", import.meta.url));
const COMPRESSIBLE = new Set([
  ".js",
  ".mjs",
  ".css",
  ".html",
  ".svg",
  ".json",
  ".txt",
  ".xml",
  ".map",
  ".webmanifest",
]);
// Bundan kichik fayllarni siqishdan foyda yo'q (bitta tarmoq paketiga sig'adi).
const MIN_SIZE = 1024;

function* walk(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* walk(path);
    else if (entry.isFile()) yield path;
  }
}

let files = 0;
let rawBytes = 0;
let brBytes = 0;
let gzBytes = 0;

try {
  statSync(ROOT);
} catch {
  console.error(`[precompress] ${ROOT} topilmadi — avval "vite build" ishlashi kerak`);
  process.exit(1);
}

for (const path of walk(ROOT)) {
  if (!COMPRESSIBLE.has(extname(path))) continue;
  const raw = readFileSync(path);
  if (raw.length < MIN_SIZE) continue;

  const br = brotliCompressSync(raw, {
    params: {
      [constants.BROTLI_PARAM_QUALITY]: constants.BROTLI_MAX_QUALITY,
      [constants.BROTLI_PARAM_SIZE_HINT]: raw.length,
    },
  });
  const gz = gzipSync(raw, { level: constants.Z_BEST_COMPRESSION });

  // Siqilgan nusxa asl fayldan kichik bo'lsagina yoziladi.
  if (br.length < raw.length) writeFileSync(`${path}.br`, br);
  if (gz.length < raw.length) writeFileSync(`${path}.gz`, gz);

  files += 1;
  rawBytes += raw.length;
  brBytes += Math.min(br.length, raw.length);
  gzBytes += Math.min(gz.length, raw.length);
  if (raw.length > 100 * 1024) {
    const kb = (n) => `${(n / 1024).toFixed(0)} KB`;
    console.log(
      `[precompress] ${relative(ROOT, path)}: ${kb(raw.length)} → br ${kb(br.length)}, gz ${kb(gz.length)}`,
    );
  }
}

const mb = (n) => `${(n / 1024 / 1024).toFixed(2)} MB`;
console.log(
  `[precompress] ${files} ta fayl: ${mb(rawBytes)} → br ${mb(brBytes)}, gz ${mb(gzBytes)}`,
);
