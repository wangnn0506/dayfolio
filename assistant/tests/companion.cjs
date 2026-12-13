const assert = require("node:assert/strict");

module.exports = async function checkCompanion(browser) {
  const page = await browser.newPage({reducedMotion: "no-preference"});
  try {
    await page.clock.install({time: new Date("2026-12-13T03:59:50Z")});
    await page.clock.pauseAt(new Date("2026-12-13T04:00:00Z"));
    await page.goto(process.env.TEST_URL);
    const pet = page.getByRole("button", {name: "切换 DeepSeek 伙伴动作"});
    const field = page.locator("#thought");
    const position = () => pet.locator("span").evaluate(el => getComputedStyle(el).backgroundPosition);
    await pet.waitFor();
    const positions = new Set();
    for (let n = 0; n < 26; n++) {
      positions.add(await position());
      const motion = await pet.locator("span").evaluate(sprite => {
        const [animation] = sprite.getAnimations();
        const duration = animation.effect.getTiming().duration;
        animation.currentTime = 0;
        const start = getComputedStyle(sprite).transform;
        animation.currentTime = duration * .4;
        return {name: animation.animationName, moved: getComputedStyle(sprite).transform !== start};
      });
      assert.ok(motion.moved, "Pose " + n + " should visibly move");
      if (n === 6) assert.equal(motion.name, "companion-bow");
      if (n === 14) assert.equal(motion.name, "companion-read");
      if (n === 22) assert.equal(motion.name, "companion-rock");
      await pet.click();
    }
    assert.equal(positions.size, 26);
    assert.equal(await position(), "0% 0%");
    await page.clock.fastForward(15 * 60_000);
    await page.reload();
    await pet.waitFor();
    await page.clock.fastForward(15 * 60_000 - 1);
    assert.equal(await position(), "0% 0%");
    await page.clock.fastForward(1);
    assert.equal(await position(), "25% 0%");

    await field.fill("我在写随笔");
    assert.equal(await position(), "100% 40%");
    await page.clock.fastForward(30 * 60_000);
    assert.equal(await position(), "100% 40%");
    await field.fill("");
    assert.equal(await position(), "50% 0%");
    await field.dispatchEvent("compositionstart");
    assert.equal(await position(), "100% 40%");
    await field.dispatchEvent("compositionend");
    assert.equal(await position(), "50% 0%");

    await field.fill("草稿");
    await pet.click();
    assert.equal(await position(), "0% 60%");
    assert.equal(await field.inputValue(), "草稿");
    await field.press("End");
    await page.keyboard.insertText("还在");
    assert.equal(await field.inputValue(), "草稿还在");
    assert.equal(await position(), "100% 40%");
    await field.blur();
    assert.equal(await position(), "0% 60%");
    await page.clock.fastForward(90 * 60_000);
    assert.equal(await position(), "75% 60%");
    await page.emulateMedia({reducedMotion: "reduce"});
    await pet.click();
    assert.equal(await position(), "100% 60%");
    assert.equal(await pet.locator("span").evaluate(el => el.getAnimations().length), 0);
    console.log("PASS 26 companion poses, half-hour rollover across refresh, reading while typing and Chinese composition");
  } finally {
    await page.close();
  }
};
