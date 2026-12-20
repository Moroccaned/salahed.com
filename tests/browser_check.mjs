// Real-browser QA for salahed.com. Serves a built dist/ over HTTP and drives Chromium:
//   - every page at narrow (320 px), phone, tablet, laptop and desktop widths, light and dark
//   - no horizontal overflow (measured against the requested viewport width, not innerWidth), no console errors or CSP violations, no third-party requests
//   - text contrast (WCAG AA) measured on rendered colours
//   - keyboard: skip link first, every focusable element reachable and visibly focused
//   - margin notes open and close with a tap and with the keyboard on phones (no JavaScript)
//   - diagram labels stay legible on a phone
//   - load performance on the home page over a throttled mobile connection
//
// Usage: node tests/browser_check.mjs [dist-dir]      (needs `playwright` + Chromium)
// Exits non-zero on any failure and prints a JSON summary either way.
import { chromium } from 'playwright';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const DIST = path.resolve(process.argv[2] || path.join(here, '..', 'dist'));
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png',
  '.woff2': 'font/woff2', '.xml': 'application/xml', '.txt': 'text/plain', '.webmanifest': 'application/manifest+json' };

function serve() {
  const srv = http.createServer((req, res) => {
    let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
    let f = path.join(DIST, p);
    if (!f.startsWith(DIST)) { res.writeHead(400); return res.end(); }
    if (p.endsWith('/')) f = path.join(f, 'index.html');
    let status = 200;
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) { f = path.join(DIST, '404.html'); status = 404; }
    res.writeHead(status, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' });
    fs.createReadStream(f).pipe(res);
  });
  return new Promise(r => srv.listen(0, '127.0.0.1', () => r(srv)));
}

const PAGES = [['/', 200], ['/work/ruqora/', 200], ['/work/frachtio/', 200], ['/work/catalogferry/', 200], ['/work/french-ai-quality-lab/', 200], ['/work/eddyvora/', 200], ['/now/', 200], ['/log/', 200], ['/frames/', 200], ['/credits/', 200], ['/no-such-page/', 404]];
const VIEWPORTS = { narrow: [320, 640], phone: [360, 740], tablet: [768, 1024], laptop: [1280, 800], desktop: [1920, 1080] };
const failures = [];
const summary = { checks: 0, pages: {}, perf: null };
const fail = (where, msg) => failures.push(`${where}: ${msg}`);
const check = (ok, where, msg) => { summary.checks++; if (!ok) fail(where, msg); };

// contrast of every visible text node's element, against the nearest opaque background
const CONTRAST = () => {
  const parse = c => { const m = c.match(/[\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m[3] ?? 1 }; };
  const lum = ({ r, g, b }) => [r, g, b].map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; })
    .reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0);
  const bgOf = el => { for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c.a > .9) return c; }
    return parse(getComputedStyle(document.documentElement).backgroundColor); };
  const bad = []; const seen = new Set();
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) {
    const el = n.parentElement; if (!n.textContent.trim() || seen.has(el)) continue; seen.add(el);
    if (el.closest('svg')) continue;                // diagrams are checked separately
    const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    if (!r.width || !r.height || cs.visibility === 'hidden' || +cs.opacity === 0 || el.closest('[aria-hidden="true"]') && !el.closest('.sn-n')) continue;
    if (r.right < 0 || r.bottom < 0 || r.left > innerWidth + 1 && cs.position !== 'static') continue; // off-screen skip link
    const fg = parse(cs.color), bg = bgOf(el);
    const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x); const ratio = (a + .05) / (b + .05);
    const size = parseFloat(cs.fontSize), large = size >= 24 || (size >= 18.66 && +cs.fontWeight >= 700);
    if (ratio < (large ? 3 : 4.5)) bad.push(`${ratio.toFixed(2)} "${n.textContent.trim().slice(0, 30)}"`);
  }
  return bad;
};

// page wider than the requested viewport width; elements inside their own scrollers (.jrow photo strips,
// diagrams, tables) scroll on purpose and are not culprits
const OVERFLOW = width => ({
  by: document.documentElement.scrollWidth - width,
  culprits: [...document.querySelectorAll('body *')]
    .filter(e => e.getClientRects().length && e.getBoundingClientRect().right > width + 0.5 && !e.parentElement.closest('.jrow, .diagram, .tablewrap'))
    .slice(0, 3).map(e => `${e.tagName.toLowerCase()}.${e.className} "${e.textContent.trim().slice(0, 20)}"`),
});

// Wait until `pred(arg)` is truthy in the page, re-evaluating it every 25 ms, for at most `timeout` ms.
// Playwright enforces the timeout itself (it does not depend on animation frames or timers firing in the page),
// so the wait is bounded even if rendering is throttled. Returns whether the condition held; the caller
// asserts on it, so a timeout is a failure, never a skip.
async function waitFor(page, pred, arg, timeout = 3000) {
  try {
    await page.waitForFunction(pred, arg, { timeout, polling: 25 });
    return true;
  } catch (e) {
    if (e.name === 'TimeoutError') return false;
    throw e;
  }
}

const srv = await serve();
const base = `http://127.0.0.1:${srv.address().port}`;
const browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});

try {
  for (const scheme of ['light', 'dark']) {
    for (const [vpName, [w, h]] of Object.entries(VIEWPORTS)) {
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: scheme,
        hasTouch: w < 500, isMobile: w < 500, deviceScaleFactor: w < 500 ? 2 : 1 });
      for (const [p, want] of PAGES) {
        const where = `${p} ${vpName} ${scheme}`;
        const page = await ctx.newPage();
        const errors = []; const foreign = [];
        // the 404 page's own status is logged by Chromium as a console error; that one is expected
        page.on('console', m => { if (m.type() === 'error' && !(want === 404 && m.location().url === base + p)) errors.push(m.text()); });
        page.on('pageerror', e => errors.push(String(e)));
        page.on('request', r => { if (!r.url().startsWith(base) && !r.url().startsWith('data:')) foreign.push(r.url()); });
        page.on('requestfailed', r => errors.push(`failed ${r.url()}`));
        page.on('response', r => { if (r.url() !== base + p && r.status() >= 400) errors.push(`${r.status()} ${r.url()}`); });
        const resp = await page.goto(base + p, { waitUntil: 'load' });
        await page.evaluate(() => document.fonts.ready);
        check(resp.status() === want, where, `status ${resp.status()} != ${want}`);
        check(!errors.length, where, `console/network errors: ${errors.join(' | ')}`);
        check(!foreign.length, where, `third-party requests: ${foreign.join(', ')}`);
        // On a mobile viewport Chromium widens the layout viewport to fit wide content, so innerWidth
        // grows with the overflow and hides it. Compare with the width we asked for, and name the culprit.
        const overflow = await page.evaluate(OVERFLOW, w);
        check(overflow.by <= 0, where, `horizontal overflow of ${overflow.by}px (${overflow.culprits.join(', ')})`);
        const fonts = await page.evaluate(() => [...document.fonts].filter(f => f.status === 'error').map(f => f.family));
        check(!fonts.length, where, `fonts failed: ${fonts}`);
        const lowContrast = await page.evaluate(CONTRAST);
        check(!lowContrast.length, where, `low contrast: ${lowContrast.slice(0, 5).join('; ')}`);
        const a11y = await page.evaluate(() => ({
          imgNoAlt: [...document.images].filter(i => !i.hasAttribute('alt')).length,
          svgNoName: [...document.querySelectorAll('svg[role="img"]')].filter(s => !s.querySelector('title') && !s.getAttribute('aria-label')).length,
          unnamedLinks: [...document.querySelectorAll('a[href]')].filter(a => !(a.textContent.trim() || a.getAttribute('aria-label'))).length,
          smallTargets: innerWidth < 500 ? [...document.querySelectorAll('a[href], label.sn-ref')]
            .filter(a => { const r = a.getBoundingClientRect(); return r.width && r.height && r.height < 24 && r.width < 24; })
            .map(a => a.textContent.trim().slice(0, 20)) : [],
        }));
        check(!a11y.imgNoAlt && !a11y.svgNoName && !a11y.unnamedLinks, where, `a11y: ${JSON.stringify(a11y)}`);
        check(!a11y.smallTargets.length, where, `touch targets under 24px: ${a11y.smallTargets.join(', ')}`);

        if (scheme === 'light') {
          // diagram text rendered at least 9 CSS px tall
          const tiny = await page.evaluate(() => [...document.querySelectorAll('figure svg text')]
            .filter(t => t.getBoundingClientRect().height && t.getBoundingClientRect().height < 9).map(t => t.textContent));
          check(!tiny.length, where, `diagram text under 9px: ${tiny.slice(0, 3).join(', ')}`);

          // keyboard: the first Tab lands on the skip link; Tab reaches every focusable element, each visibly focused
          const expected = await page.evaluate(() => [...document.querySelectorAll('a[href], input:not([type=hidden]), button, [tabindex]:not([tabindex="-1"])')]
            .filter(e => { const cs = getComputedStyle(e); return cs.display !== 'none' && cs.visibility !== 'hidden' && !e.closest('[hidden]') && e.getClientRects().length; }).length);
          const seen = []; const invisible = [];
          for (let i = 0; i < expected + 2; i++) {
            await page.keyboard.press('Tab');
            const f = await page.evaluate(() => {
              const e = document.activeElement; if (!e || e === document.body) return null;
              const target = e.matches('.sn-toggle') ? e.nextElementSibling : e;
              const cs = getComputedStyle(target); const r = target.getBoundingClientRect();
              return { key: e.id || e.getAttribute('href') + '|' + e.textContent.trim().slice(0, 24) + '|' + [...e.parentNode.children].indexOf(e) + '|' + Math.round(r.top + scrollY),
                cls: e.className, visible: (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) || cs.boxShadow !== 'none',
                onScreen: r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth };
            });
            if (!f) break;
            if (seen.includes(f.key)) break;
            seen.push(f.key);
            if (!f.visible || !f.onScreen) invisible.push(f.key);
          }
          const firstIsSkip = seen[0] && seen[0].startsWith('#main|Skip');
          check(firstIsSkip, where, `first Tab is not the skip link: ${seen[0]}`);
          check(seen.length >= expected, where, `Tab reached ${seen.length} of ${expected} focusable elements`);
          check(!invisible.length, where, `focused but not visible/on screen: ${invisible.slice(0, 3).join(', ')}`);

          // phone: notes are collapsed, open on tap and on Space, close again
          // Each step waits (bounded, Playwright-enforced timeout) for the real end state — checkbox state and
          // rendered note body — instead of reading it at once, and Space is only pressed once the second tap has
          // fully ended (see the :active wait below), which was the cause of the CI flake.
          if (w < 500 && await page.locator('.sn-ref').count()) {
            const ref = page.locator('.sn-ref').first();
            const toggle = page.locator('.sn-toggle').first();
            const body = page.locator('.sn-body').first();
            const bodyId = await body.getAttribute('id');
            // Runs in the page: checkbox state and whether the note body is actually rendered.
            const STATE = id => {
              const b = document.getElementById(id);
              const t = document.querySelector(`.sn-toggle[aria-controls="${id}"]`);
              return { checked: !!t?.checked, shown: !!b && getComputedStyle(b).display !== 'none' && b.getBoundingClientRect().height > 0 };
            };
            const state = () => page.evaluate(STATE, bodyId);
            const settled = async open => {
              // Same condition as STATE, written out because the predicate must be self-contained page code.
              await waitFor(page, ([id, open]) => {
                const b = document.getElementById(id);
                const t = document.querySelector(`.sn-toggle[aria-controls="${id}"]`);
                const shown = !!b && getComputedStyle(b).display !== 'none' && b.getBoundingClientRect().height > 0;
                return !!t?.checked === open && shown === open;
              }, [bodyId, open]);
              const s = await state(); // assert on a fresh read, whatever the wait returned
              return s.checked === open && s.shown === open;
            };
            check(!(await state()).shown, where, 'note open before tap');
            await ref.tap(); check(await settled(true), where, 'note did not open on tap');
            await ref.tap(); check(await settled(false), where, 'note did not close on second tap');
            // Chromium holds a tap's :active state for a minimum interval after the tap; if it is cleared between
            // Space's keydown and keyup, the checkbox's keyboard activation is cancelled. Let the tap fully end first.
            check(await waitFor(page, () => !document.querySelector(':active')), where, 'tap :active state never cleared');
            await toggle.focus();
            check(await toggle.evaluate(t => document.activeElement === t), where, 'note toggle did not take keyboard focus');
            await page.keyboard.press('Space');
            check(await settled(true), where, 'note did not open with keyboard');
            const nOverflow = await page.evaluate(OVERFLOW, w);
            check(nOverflow.by <= 0, where, `open note overflows by ${nOverflow.by}px (${nOverflow.culprits.join(', ')})`);
          }
        }
        summary.pages[where] = 'checked';
        await page.close();
      }
      await ctx.close();
    }
  }

  // performance: home page, phone, throttled to a slow-4G profile, cold cache
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 3 });
  const page = await ctx.newPage();
  const cdp = await ctx.newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: +(process.env.DOWN_BPS || 1.6e6) / 8, uploadThroughput: 750e3 / 8 });
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
  let bytes = 0; let requests = 0;
  cdp.on('Network.loadingFinished', e => { bytes += e.encodedDataLength; requests++; });
  const t0 = Date.now();
  await page.goto(base + '/', { waitUntil: 'load' });
  const loadMs = Date.now() - t0;
  const vitals = await page.evaluate(() => new Promise(res => {
    let lcp = 0, cls = 0;
    new PerformanceObserver(l => { for (const e of l.getEntries()) lcp = e.startTime; }).observe({ type: 'largest-contentful-paint', buffered: true });
    new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) cls += e.value; }).observe({ type: 'layout-shift', buffered: true });
    const fcp = performance.getEntriesByType('paint').find(e => e.name === 'first-contentful-paint')?.startTime ?? null;
    setTimeout(() => res({ lcp, cls, fcp }), 1500);
  }));
  summary.perf = { profile: `phone 390px, ${(process.env.DOWN_BPS || 1.6e6) / 1e6} Mbps / 150 ms RTT, 4x CPU, cold cache`, requests, kb: +(bytes / 1024).toFixed(1),
    loadMs, fcpMs: vitals.fcp ? Math.round(vitals.fcp) : null, lcpMs: Math.round(vitals.lcp), cls: +vitals.cls.toFixed(3) };
  check(vitals.lcp > 0 && vitals.lcp < 2500, 'perf', `LCP ${Math.round(vitals.lcp)}ms (budget 2500)`);
  check(vitals.cls < 0.1, 'perf', `CLS ${vitals.cls} (budget 0.1)`);
  check(bytes < 300 * 1024, 'perf', `home page transferred ${Math.round(bytes / 1024)} KB (budget 300)`);
  await ctx.close();
} catch (e) {
  // a step that throws (e.g. a note that can't be tapped) is a failure like any other;
  // the remaining checks are skipped, but the summary below is still printed
  failures.push(`aborted: ${String(e.message || e).split('\n')[0]}`);
} finally {
  await browser.close();
  srv.close();
}

summary.failures = failures;
console.log(JSON.stringify(summary, null, 1));
process.exit(failures.length ? 1 : 0);
