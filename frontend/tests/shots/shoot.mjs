// UI review screenshots (not part of the test suite).
// Serves the local production build (frontend/dist) in Chrome and sends /api calls to the running app on localhost:8000.
// The approval card screen uses a fixture response so no account or listing is created.
// Usage: node tests/shots/shoot.mjs <outdir>
import { chromium } from "@playwright/test";
import { mkdirSync, readFileSync, existsSync } from "node:fs";
import { extname, join } from "node:path";

const out = process.argv[2] ?? "shots";
mkdirSync(out, { recursive: true });
const DIST = new URL("../../dist/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".woff": "font/woff", ".svg": "image/svg+xml", ".ico": "image/x-icon" };

async function serveDist(page) {
  await page.route("http://localhost:8000/**", (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.startsWith("/api/")) return route.continue();
    let p = join(DIST, url.pathname === "/" ? "index.html" : url.pathname);
    if (!existsSync(p)) p = join(DIST, "index.html");
    return route.fulfill({ body: readFileSync(p), contentType: TYPES[extname(p)] ?? "application/octet-stream" });
  });
}

const approvalFixture = {
  conversation_id: "shot", turn_id: "shot", goal: "sell", confirm_numbers: [], llm_available: true,
  planner: [{ step: 1, planner: "llm", goal: "sell", action: "publish_listing", ms: 4870 }],
  trace: [{ tool: "publish_listing", args: {}, authz: "approval_required", status: "pending_approval", error_code: null, ms: 9 }],
  replies: [{ id: "r1", text: "Draft listing: 500 kg of Tomato at ₹22 per kilo, total ₹11,000. Check the card and tap Approve to publish.", template_id: "draft_ready", has_speech: false,
    cards: [{ type: "approval", data: { pending_id: "shot", args_hash: "9f3ac21be0d4", status: "PENDING",
      summary: { kind: "listing", commodity: "Tomato", quantity_g: 500000, price_paise_per_kg: 2200, total_paise: 1100000, district: "Hyderabad", state: "Telangana" } } }] }],
};

const browser = await chromium.launch({ channel: "chrome" });
for (const [name, w, h] of [["desktop", 1440, 900], ["phone", 390, 844], ["small", 320, 640]]) {
  const page = await browser.newPage({ viewport: { width: w, height: h } });
  await serveDist(page);
  await page.goto("http://localhost:8000/");
  await page.waitForTimeout(1800);
  await page.screenshot({ path: `${out}/${name}-home.png` });
  if (name !== "small") {
    await page.locator("form input").fill("What is the tomato price in Hyderabad?");
    await page.locator("form button[type=submit]").click();
    await page.getByRole("article", { name: /Tomato/ }).first().waitFor({ timeout: 120000 });
    await page.waitForTimeout(1200);
    await page.screenshot({ path: `${out}/${name}-answer.png` });
    await page.getByRole("button", { name: /All markets/ }).first().click();
    await page.getByRole("button", { name: /Agmarknet/ }).first().click();
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${out}/${name}-answer-open.png`, fullPage: false });
  }
  await page.getByRole("navigation", { name: "main" }).getByRole("button", { name: /Deals/ }).click();
  await page.waitForTimeout(900);
  await page.screenshot({ path: `${out}/${name}-deals.png` });
  await page.close();
}
// approval card (fixture, nothing is written)
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
await serveDist(page);
await page.route("**/api/agent/turn", (r) => r.fulfill({ json: approvalFixture }));
await page.route("**/api/approvals/shot/card", (r) => r.fulfill({ json: approvalFixture.replies[0].cards[0] }));
await page.goto("http://localhost:8000/");
await page.waitForTimeout(1200);
await page.locator("form input").fill("I want to sell 500 kg of tomatoes at 22 rupees per kg");
await page.locator("form button[type=submit]").click();
await page.getByTestId("approval-card").waitFor();
await page.waitForTimeout(900);
await page.screenshot({ path: `${out}/desktop-approval.png` });
await browser.close();
console.log("ok");
