import { expect, test } from "@playwright/test";

// MV-06: the starter prompts and composer must be reachable (not covered), with no horizontal scroll, on short and narrow screens.
const SIZES = [
  { name: "desktop-short", width: 1280, height: 720 },
  { name: "phone", width: 390, height: 844 },
  { name: "small-phone", width: 320, height: 640 },
];

for (const lang of ["en", "te", "hi"]) {
  for (const s of SIZES) {
    test(`home layout is usable: ${lang} ${s.name}`, async ({ page }) => {
      await page.addInitScript((l) => localStorage.setItem("mv_lang", l), lang);
      await page.setViewportSize({ width: s.width, height: s.height });
      await page.goto("/");
      const chips = page.locator("button.chip");
      await expect(chips).toHaveCount(3);

      // no horizontal scroll anywhere
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(0);

      // every prompt receives the pointer at its centre (nothing is on top of it) and can be scrolled fully into view
      for (let i = 0; i < 3; i++) {
        const chip = chips.nth(i);
        await chip.scrollIntoViewIfNeeded();
        const hit = await chip.evaluate((el) => {
          const r = el.getBoundingClientRect();
          const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return { ok: top === el || el.contains(top), inView: r.top >= 0 && r.bottom <= window.innerHeight && r.left >= 0 && r.right <= window.innerWidth };
        });
        expect(hit.ok, `chip ${i} covered`).toBe(true);
        expect(hit.inView, `chip ${i} outside viewport`).toBe(true);
      }

      // microphone, text box, Send and the bottom navigation are all inside the viewport
      for (const loc of [page.getByRole("button", { name: /Tap and speak|दबाएँ|నొక్కి/i }), page.locator("form input"), page.locator("form button[type=submit]"), page.getByRole("navigation", { name: "main" })]) {
        const box = await loc.boundingBox();
        expect(box, "control missing").not.toBeNull();
        expect(box!.y + box!.height).toBeLessThanOrEqual(s.height + 1);
        expect(box!.x + box!.width).toBeLessThanOrEqual(s.width + 1);
      }

      // a real pointer click on the first prompt works
      await chips.first().click();
      await expect(page.locator("[data-testid=conversation] .bubble-user").first()).toBeVisible();
    });
  }
}

test("every tab fits at 320 px without horizontal scroll", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/");
  for (const name of [/Market/i, /Deals/i, /History/i]) {
    await page.getByRole("button", { name }).click();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  }
});
