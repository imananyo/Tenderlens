// Usage: node scripts/screens.mjs <baseUrl> <outDir> [paths...]
// Logs in as the seeded admin and captures full-page screenshots (desktop + one mobile).
import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const [, , base = "http://127.0.0.1:3410", out = "screens", ...paths] = process.argv;
const pages = paths.length ? paths : ["/", "/tenders", "/results", "/analytics?q=laptop", "/companies", "/buyers", "/products?q=laptop", "/global", "/analysis", "/assistant", "/alerts", "/dashboard", "/pricing", "/settings", "/admin"];
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "chrome" });
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(`${page.url()}: ${e.message}`));
page.on("console", (m) => { if (m.type() === "error") errors.push(`${page.url()}: console ${m.text().slice(0, 200)}`); });
await page.goto(`${base}/login`);
await page.fill('input[type="email"]', process.env.ADMIN_EMAIL || "admin@tenderlens.local");
await page.fill('input[type="password"]', process.env.ADMIN_PASSWORD || "Admin@12345");
await page.click('button[type="submit"]');
await page.waitForURL(/dashboard/, { timeout: 30000 });
for (const p of pages) {
  await page.goto(base + p, { waitUntil: "networkidle", timeout: 90000 });
  await page.waitForTimeout(1200);
  const name = p.replace(/[^a-z0-9]+/gi, "_").replace(/^_|_$/g, "") || "home";
  await page.screenshot({ path: path.join(out, `${name}.png`), fullPage: true });
  console.log("shot", p);
}
const m = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, storageState: await ctx.storageState() });
const mp = await m.newPage();
for (const p of ["/", "/tenders"]) {
  await mp.goto(base + p, { waitUntil: "networkidle" });
  await mp.waitForTimeout(800);
  const sw = await mp.evaluate(() => document.documentElement.scrollWidth);
  console.log("mobile", p, "scrollWidth", sw);
  await mp.screenshot({ path: path.join(out, `mobile_${p.replace(/\W+/g, "_") || "home"}.png`), fullPage: false });
}
console.log("ERRORS", JSON.stringify(errors, null, 1));
await browser.close();
