// Screenshot helper for UI review (not part of the test suite). Usage: node tests/shots/shoot.mjs <outdir> [withTurn]
import { chromium } from "@playwright/test";
import { mkdirSync } from "node:fs";

const out = process.argv[2] ?? "shots";
const withTurn = process.argv[3] === "turn";
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "chrome" });
for (const [name, w, h] of [["desktop", 1440, 900], ["phone", 390, 844]]) {
  const page = await browser.newPage({ viewport: { width: w, height: h } });
  await page.goto("http://localhost:8000/");
  await page.waitForTimeout(2500);
  await page.screenshot({ path: `${out}/${name}-home.png` });
  if (withTurn && name === "desktop") {
    await page.locator("form input").fill("What is the tomato price in Hyderabad?");
    await page.locator("form button[type=submit]").click();
    await page.waitForTimeout(1500);
    await page.screenshot({ path: `${out}/${name}-thinking.png` });
    await page.getByRole("article", { name: /Tomato/ }).first().waitFor({ timeout: 120000 });
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${out}/${name}-answer.png` });
  }
  for (const tab of ["Market", "Deals"]) {
    await page.getByRole("navigation", { name: "main" }).getByRole("button", { name: new RegExp(tab) }).click();
    await page.waitForTimeout(800);
    await page.screenshot({ path: `${out}/${name}-${tab.toLowerCase()}.png` });
  }
  await page.close();
}
await browser.close();
console.log("ok");
