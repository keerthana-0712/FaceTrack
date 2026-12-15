import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcDir = path.resolve(__dirname, '../node_modules/@vladmandic/face-api/model');
const destDir = path.resolve(__dirname, '../public/models');

if (!fs.existsSync(srcDir)) {
  console.warn('[copy-models] Source model directory not found:', srcDir);
  process.exit(0);
}

fs.mkdirSync(destDir, { recursive: true });
for (const file of fs.readdirSync(srcDir)) {
  fs.copyFileSync(path.join(srcDir, file), path.join(destDir, file));
}
console.log(`[copy-models] Copied face-api models to ${destDir}`);
