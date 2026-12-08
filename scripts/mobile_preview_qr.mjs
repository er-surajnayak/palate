import fs from 'fs';
import path from 'path';
import { createRequire } from 'module';

const require = createRequire(import.meta.url);
const QRCode = require('../frontend/node_modules/qrcode');

const lanIp = process.argv[2];
const slug = process.argv[3] || 'cafe-stories-dev';

if (!lanIp) {
  console.error('Usage: node scripts/mobile_preview_qr.mjs <LAN_IP> [slug]');
  process.exit(1);
}

const outDir = path.resolve('.cache/mobile-preview');
fs.mkdirSync(outDir, { recursive: true });

const dashboardUrl = `http://${lanIp}:3000/login`;
const customerMenuUrl = `http://${lanIp}:3000/m/${slug}`;

async function render(label, url, filename) {
  const outPath = path.join(outDir, filename);
  await QRCode.toFile(outPath, url, { width: 320, margin: 2 });
  const ascii = await QRCode.toString(url, { type: 'terminal', small: true });
  console.log(`\n=== ${label} ===`);
  console.log(`URL: ${url}`);
  console.log(`PNG: ${outPath}`);
  console.log(ascii);
}

await render('Restaurant Dashboard (iPhone Wi-Fi)', dashboardUrl, 'qr-dashboard.png');
await render('Cafe Stories Customer Menu (iPhone Wi-Fi)', customerMenuUrl, 'qr-cafe-stories-menu.png');
