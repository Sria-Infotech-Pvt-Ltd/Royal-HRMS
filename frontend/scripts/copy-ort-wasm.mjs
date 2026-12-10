// Copies ONNX Runtime Web's WebAssembly files into public/ort/ so the browser loads them from our own origin
// (lib/faceApi/onnx/runtime.ts sets wasmPaths to /ort/). Runs before `next dev` and `next build`. The files are build
// output (public/ort is git-ignored); only the variants the default onnxruntime-web entry can ask for are copied.
import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const source = join(root, "node_modules", "onnxruntime-web", "dist");
const target = join(root, "public", "ort");
const FILES = [
  "ort-wasm-simd-threaded.wasm", "ort-wasm-simd-threaded.mjs",
  "ort-wasm-simd-threaded.jsep.wasm", "ort-wasm-simd-threaded.jsep.mjs",
];

if (!existsSync(source)) {
  console.warn("[copy-ort-wasm] onnxruntime-web is not installed - skipped (extra face models stay unavailable).");
  process.exit(0);
}
mkdirSync(target, { recursive: true });
for (const file of FILES) {
  const from = join(source, file);
  if (existsSync(from)) copyFileSync(from, join(target, file));
  else console.warn(`[copy-ort-wasm] ${file} not found in onnxruntime-web - skipped.`);
}
console.log(`[copy-ort-wasm] copied ONNX Runtime files to ${target}`);
