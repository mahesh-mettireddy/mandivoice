import { expect, test } from "@playwright/test";

// TC-E2E-06 (synthetic): a visitor asks a price by voice, the model picks the tool, the card and a spoken reply appear.
// Needs FAKE_MIC_WAV pointing at a 16-bit PCM WAV that says "What is the tomato price in Hyderabad".
test("visitor asks a market price by voice", async ({ page }) => {
  test.skip(!process.env.FAKE_MIC_WAV, "set FAKE_MIC_WAV to run the voice test");
  await page.goto("/");
  await expect(page.getByText("MandiVoice").first()).toBeVisible();
  // wait until speech recognition and the language model are ready
  await expect(page.getByRole("list", { name: "status" }).getByText(/ready|तैयार|సిద్ధం/i).first()).toBeVisible({ timeout: 120_000 });
  const mic = page.getByRole("button", { name: /Tap and speak/i });
  await mic.click();
  await page.waitForTimeout(4500);
  await page.getByRole("button", { name: /Listening/i }).click();
  const heard = page.locator("p.whitespace-pre-wrap").first();
  await expect(heard).toContainText(/tomato/i, { timeout: 120_000 });
  await expect(page.getByRole("article", { name: /Tomato/i }).first()).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText(/not buyer offers/i).first()).toBeVisible();
});

test("the app shows the status of each language honestly", async ({ page }) => {
  await page.goto("/");
  const select = page.getByLabel(/language/i).first();
  await expect(select).toBeVisible();
  await expect(select.locator("option")).toHaveCount(12);
  const options = await select.locator("option").allTextContents();
  expect(options.length).toBe(12);
  expect(options.some((o) => /verified/i.test(o) && !/experimental|unavailable/i.test(o))).toBe(false); // nothing is marked verified
});

test("empty marketplace is stated, not faked", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Deals/i }).click();
  await expect(page.getByText(/Sign in/i).first()).toBeVisible();
});
