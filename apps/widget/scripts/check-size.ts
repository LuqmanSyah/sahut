import { gzipSync } from "node:zlib";

const LIMIT = 100_000; // NF-05
const script = await Bun.file(
  new URL("../dist/widget.js", import.meta.url),
).bytes();
const size = gzipSync(script, { level: 9 }).length;
console.log(
  `widget.js: ${(size / 1000).toFixed(1)} KB setelah gzip, batas ${LIMIT / 1000} KB`,
);
if (size > LIMIT) process.exit(1);
