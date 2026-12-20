// Dev-only: renders tools/og.html into static/og.png and static/apple-touch-icon.png.
// Requires Playwright (npm i playwright && npx playwright install chromium).
import { chromium } from 'playwright';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
const here = path.dirname(fileURLToPath(import.meta.url));
const b = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});
const p = await b.newPage({ viewport: { width: 1300, height: 900 } });
await p.goto('file://' + path.join(here, 'og.html'));
await p.evaluate(() => document.fonts.ready);
await p.locator('#og').screenshot({ path: path.join(here, '..', 'static', 'og.png') });
await p.locator('#icon').screenshot({ path: path.join(here, '..', 'static', 'apple-touch-icon.png') });
await b.close();
