import { expect, test, type Browser, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";

// Pre-recording rehearsal of the demo flow against a running stack (docker compose up, status "Ready").
// English microphone: Chrome fake capture fed with SYNTHETIC speech (FAKE_MIC_WAV). Hindi and Telugu: typed. Not human validation.
const BASE = process.env.BASE_URL ?? "http://localhost:8000";
const FACTS: Record<string, unknown> = {};
const stamp = Math.random().toString(36).slice(2, 7);

function save() {
  mkdirSync("test-results", { recursive: true });
  writeFileSync("test-results/demo-facts.json", JSON.stringify(FACTS, null, 2));
}

async function waitReady(page: Page) {
  await expect(page.getByRole("button", { name: /^(Ready|సిద్ధం|तैयार) · / })).toBeVisible({ timeout: 240_000 });
}

async function say(page: Page, text: string) {
  await page.locator("form input").fill(text);
  await page.locator("form button[type=submit]").click();
}

async function newUser(browser: Browser, handle: string, lang: string, name: string) {
  const ctx = await browser.newContext({ baseURL: BASE });
  const r = await ctx.request.post("/api/auth/register", { data: { handle, display_name: name, password: "a long password 1", language: lang, state: "Telangana", district: "Hyderabad" } });
  expect(r.ok(), await r.text()).toBeTruthy();
  await ctx.addInitScript((l) => localStorage.setItem("mv_lang", l), lang);
  const page = await ctx.newPage();
  await page.goto("/");
  return { ctx, page };
}

const nav = (page: Page, i: number) => page.getByRole("navigation", { name: "main" }).getByRole("button").nth(i);

test("English microphone price lookup: transcript, price, place, date, source, trace", async ({ page }) => {
  test.skip(!process.env.FAKE_MIC_WAV, "set FAKE_MIC_WAV");
  test.setTimeout(300_000);
  await page.goto("/");
  await waitReady(page);
  const t0 = Date.now();
  await page.getByRole("button", { name: /Tap and speak/ }).click();
  await page.waitForTimeout(4500);
  await page.getByRole("button", { name: /Listening/ }).click();
  const heard = page.locator("[data-testid=conversation] .bubble-user p").first();
  await expect(heard).toContainText(/tomato price in Hyderabad/i, { timeout: 120_000 });
  const transcript = (await heard.innerText()).trim();
  const card = page.getByRole("article", { name: /Tomato/ }).first();
  await expect(card).toBeVisible({ timeout: 120_000 });
  const secs = Math.round((Date.now() - t0) / 100) / 10;
  const text = (await card.innerText()).replace(/\n+/g, " | ");
  expect(text).toMatch(/₹\s?\d/);
  expect(text).toMatch(/Hyderabad/);
  expect(text).toMatch(/Reported[\s|]+\d{1,2}\s+\w{3}/);
  expect(text).toMatch(/Agmarknet/i);
  expect(text).toMatch(/not buyer offers/i);
  await page.getByRole("button", { name: "Show steps" }).first().click();
  const trace = (await page.locator("[data-testid=conversation] ol").first().innerText()).replace(/\n+/g, " | ");
  expect(trace).toMatch(/get_market_prices/);
  FACTS.english_microphone = { transcript, seconds_from_mic_stop_click_to_card_incl_4_5s_recording: secs, card: text, trace };
  save();
});

for (const size of [{ w: 1280, h: 720 }, { w: 320, h: 640 }]) {
  test(`Cancel appears during a long wait and returns the words: ${size.w}px`, async ({ page }) => {
    await page.setViewportSize({ width: size.w, height: size.h });
    await page.route("**/api/agent/turn", async (route) => { await new Promise((r) => setTimeout(r, 12_000)); await route.continue(); });
    await page.goto("/");
    await page.locator("button.chip").first().click();
    const cancel = page.getByRole("button", { name: /^Cancel$/ });
    await expect(cancel).toBeVisible({ timeout: 15_000 });
    const box = await cancel.boundingBox();
    expect(box!.y + box!.height).toBeLessThanOrEqual(size.h);
    // the composer is still reachable while waiting
    await expect(page.locator("form input")).toBeVisible();
    await cancel.click();
    await expect(page.locator("form input")).toHaveValue(/tomato|Tomato/i);
  });
}

test("typed Telugu seller, typed Hindi buyer: one approval card per step, stock change, receipt for both", async ({ browser }) => {
  test.setTimeout(600_000);
  const seller = await newUser(browser, `smoke_s_${stamp}`, "te", "Ravi");
  const buyer = await newUser(browser, `smoke_b_${stamp}`, "hi", "Sunita");
  const steps: Record<string, number> = {};
  const mark = (k: string, t: number) => { steps[k] = Math.round((Date.now() - t) / 100) / 10; };

  // seller (Telugu, typed): publish 500 kg at 22 per kg
  let t = Date.now();
  await waitReady(seller.page);
  await say(seller.page, "నా దగ్గర 500 కిలోల టమాటా ఉంది, కిలో 22 రూపాయలకు అమ్మాలి");
  const sCard = seller.page.getByTestId("approval-card");
  await expect(sCard.first()).toBeVisible({ timeout: 180_000 });
  await expect(sCard).toHaveCount(1);
  mark("seller_turn_to_publish_card", t);
  const publishText = (await sCard.first().innerText()).replace(/\n+/g, " | ");
  await sCard.getByTestId("approve").click();
  await expect(sCard.first()).toHaveAttribute("data-status", "EXECUTED", { timeout: 30_000 });

  // buyer (Hindi, typed): find sellers for 300 kg
  t = Date.now();
  await say(buyer.page, "मुझे 300 किलो टमाटर चाहिए, विक्रेता ढूंढो");
  const match = buyer.page.getByTestId("match-card");
  await expect(match.first()).toBeVisible({ timeout: 180_000 });
  mark("buyer_turn_to_match_card", t);
  const ref = (await match.first().getByTestId("listing-ref").innerText()).trim();
  expect(ref).toMatch(/#[0-9A-F]{6}/);
  await match.first().getByTestId("offer-open").click();
  const inputs = match.first().locator('input[inputmode="decimal"]');
  await expect(inputs.first()).toHaveValue("300"); // the requested amount is kept, not the whole stock
  await inputs.nth(1).fill("20");
  await match.first().getByTestId("offer-send").click();
  const bCard = buyer.page.getByTestId("approval-card");
  await expect(bCard).toHaveCount(1, { timeout: 30_000 });
  const offerText = (await bCard.first().innerText()).replace(/\n+/g, " | ");
  await bCard.getByTestId("approve").click();
  await expect(bCard.first()).toHaveAttribute("data-status", "EXECUTED", { timeout: 30_000 });

  // seller: Deals inbox shows the offer; accepting creates exactly one approval card
  await nav(seller.page, 2).click();
  await expect(seller.page.getByTestId("offer-accept")).toBeVisible({ timeout: 40_000 });
  await seller.page.getByTestId("offer-accept").click();
  const sTop = seller.page.getByTestId("approval-card").filter({ visible: true });
  await expect(sTop.first()).toBeVisible({ timeout: 30_000 });
  await seller.page.waitForTimeout(1500);
  await expect(sTop, "one approval card, not a copy in the row and one at the top").toHaveCount(1);
  const tradeText = (await sTop.first().innerText()).replace(/\n+/g, " | ");
  await sTop.getByTestId("approve").click();
  await expect(seller.page.getByTestId("trade-card").first()).toBeVisible({ timeout: 30_000 });

  // buyer: Deals shows the pending trade with one action, approves identical terms, deal commits
  await nav(buyer.page, 2).click();
  await expect(buyer.page.getByTestId("trade-approve")).toBeVisible({ timeout: 40_000 });
  await expect(buyer.page.getByTestId("approval-card").filter({ visible: true })).toHaveCount(0);
  await buyer.page.getByTestId("trade-approve").click();
  await expect(buyer.page.getByTestId("trade-card").filter({ has: buyer.page.getByTestId("receipt-link") }).first()).toBeVisible({ timeout: 40_000 });

  // both open the receipt
  const receipts: Record<string, string> = {};
  for (const [who, p] of [["buyer", buyer.page], ["seller", seller.page]] as const) {
    if (who === "seller") { await nav(p, 2).click(); }
    const link = p.getByTestId("receipt-link").first();
    await expect(link).toBeVisible({ timeout: 40_000 });
    await link.click();
    const body = p.locator("#receipt");
    await expect(body).toBeVisible({ timeout: 20_000 });
    await expect(body).toContainText(/6,000/);
    await expect(body).toContainText(/300 kg/);
    receipts[who] = (await body.innerText()).replace(/\n+/g, " | ").slice(0, 400);
  }

  // stock change on the seller's listing: 500 kg -> 200 kg
  await nav(seller.page, 2).click();
  await expect(seller.page.getByTestId("my-listing").filter({ visible: true }).first()).toContainText(/200 kg/, { timeout: 30_000 });
  const stock = (await seller.page.getByTestId("my-listing").filter({ visible: true }).first().innerText()).replace(/\n+/g, " | ");

  // Deals > Find sellers shows a listing reference too (a second buyer view of the same listing)
  await nav(buyer.page, 2).click();
  await buyer.page.getByTestId("find-sellers").locator("summary").click();
  await buyer.page.getByTestId("find-sellers").getByRole("button").last().click();
  await expect(buyer.page.getByTestId("find-sellers").getByTestId("listing-ref").first()).toContainText(/#[0-9A-F]{6}/, { timeout: 30_000 });

  FACTS.trade = { steps_seconds: steps, listing_reference: ref, publish_card: publishText, offer_card: offerText, trade_card: tradeText, seller_listing_after: stock, receipts };
  save();
  await seller.ctx.close();
  await buyer.ctx.close();
});
