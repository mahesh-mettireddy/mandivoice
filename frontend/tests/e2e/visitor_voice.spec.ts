import { expect, test } from "@playwright/test";

// TC-E2E-06 (synthetic): a visitor asks a price by voice, the model picks the tool, the card and a spoken reply appear.
// Needs FAKE_MIC_WAV pointing at a 16-bit PCM WAV that says "What is the tomato price in Hyderabad".
test("visitor asks a market price by voice", async ({ page }) => {
  test.skip(!process.env.FAKE_MIC_WAV, "set FAKE_MIC_WAV to run the voice test");
  await page.goto("/");
  await expect(page.getByText("MandiVoice").first()).toBeVisible();
  // the readiness strip only shows while something is still preparing, so wait for it to disappear
  await expect(page.getByTestId("readiness")).toHaveCount(0, { timeout: 180_000 });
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

test("Talk keeps its conversation and stops queued audio when leaving the tab", async ({ page }) => {
  await page.addInitScript(() => {
    window.Audio = function () { return document.createElement("audio"); } as unknown as typeof Audio;
    HTMLMediaElement.prototype.play = function () {
      this.dispatchEvent(new Event("playing"));
      return Promise.resolve();
    };
  });
  await page.route("**/api/agent/turn", (route) => route.fulfill({
    json: {
      conversation_id: "example", planner: [], trace: [], confirm_numbers: [],
      replies: [
        { id: "first", text: "First reply", has_speech: true },
        { id: "second", text: "Second reply", has_speech: true },
      ],
    },
  }));
  await page.route("**/api/messages/*/speech", (route) => route.fulfill({ contentType: "audio/wav", body: "test audio" }));

  await page.goto("/");
  const playingNext = page.waitForRequest("**/api/messages/second/speech");
  await page.locator("button.chip").first().click();
  await playingNext;
  await expect(page.getByRole("button", { name: /Speaking/ })).toBeVisible();

  const nav = page.getByRole("navigation", { name: "main" });
  await nav.getByRole("button", { name: "Market" }).click();
  await expect(page.getByTestId("conversation")).toBeHidden();
  await nav.getByRole("button", { name: "Talk" }).click();
  await expect(page.getByText("First reply")).toBeVisible();
  await expect(page.getByText("Second reply")).toBeVisible();
  await expect(page.getByRole("button", { name: /Tap and speak/ })).toBeVisible();
});
