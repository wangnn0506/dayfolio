const assert = require("node:assert/strict");

module.exports = async function checkLayoutAndTimer(browser) {
  const page = await browser.newPage({viewport:{width:1120,height:790},deviceScaleFactor:2});
  try {
    await page.goto(process.env.TEST_URL);
    const pet = page.locator("#companion"), size = page.getByRole("slider",{name:"伙伴大小"});
    const pose = () => pet.locator("span").evaluate(el=>getComputedStyle(el).backgroundPosition);
    const original = await pet.boundingBox();
    await size.focus(); await size.press("End");
    const large = await pet.boundingBox();
    assert.ok(Math.abs(large.width/original.width-1.75)<.02 && Math.abs(large.height/original.height-1.75)<.02);
    assert.match(await pet.locator("span").evaluate(el=>getComputedStyle(el).backgroundImage), /@2x/);
    const dimensions = await page.evaluate(async () => {
      const image = new Image(); image.src = "deepseek-companion@2x.png"; await image.decode();
      return [image.naturalWidth,image.naturalHeight];
    });
    assert.deepEqual(dimensions,[1920,1344]);
    const initialPose = await pose();
    await page.mouse.move(large.x+large.width/2, large.y+large.height/2);
    await page.mouse.down(); await page.mouse.move(540,350,{steps:8}); await page.mouse.up();
    const moved = await pet.boundingBox();
    assert.ok(Math.abs(moved.x+moved.width/2-540)<2 && Math.abs(moved.y+moved.height/2-350)<2);
    assert.equal(await pose(),initialPose);
    await pet.click(); assert.notEqual(await pose(),initialPose);
    await page.reload(); await pet.waitFor();
    assert.deepEqual(await pet.boundingBox(),moved);
    assert.equal(await size.inputValue(),"175");
    await pet.press("ArrowLeft");
    assert.ok((await pet.boundingBox()).x < moved.x);
    await page.setViewportSize({width:390,height:650});
    await page.waitForFunction(() => document.querySelector("#companion").getBoundingClientRect().right <= innerWidth);
    const small = await pet.boundingBox(), bar = await page.locator("#capture").boundingBox();
    assert.ok(small.x>=0 && small.x+small.width<=390 && small.y>=0 && small.y+small.height<=bar.y,JSON.stringify({small,bar}));
    const touch = await page.context().newCDPSession(page);
    const center = {x:small.x + small.width/2, y:small.y + small.height/2};
    const touchPose = await pose();
    await touch.send("Input.dispatchTouchEvent", {type:"touchStart",touchPoints:[center]});
    await touch.send("Input.dispatchTouchEvent", {type:"touchMove",touchPoints:[{x:center.x+25,y:center.y+50}]});
    await touch.send("Input.dispatchTouchEvent", {type:"touchEnd",touchPoints:[]});
    await page.waitForFunction(y=>document.querySelector("#companion").getBoundingClientRect().top > y+40,small.y);
    assert.equal(await pose(),touchPose);
    await page.locator("#showSidebar").click();
    await page.locator("#companionHome").click();
    assert.equal(await pet.evaluate(el=>el.classList.contains("floating")),false);

    await page.clock.install({time:new Date("2026-12-13T04:00:00Z")});
    await page.clock.pauseAt(new Date("2026-12-13T04:00:01Z"));
    const action = page.locator("#timerAction"), digits = page.locator("#timerDigits");
    assert.equal(await digits.innerText(),"25:00"); await action.click();
    await page.clock.fastForward(61000); assert.equal(await digits.innerText(),"23:59");
    await action.click(); await page.clock.fastForward(10000);
    await page.reload();
    await page.locator("#showSidebar").click();
    assert.equal(await action.innerText(),"继续"); assert.equal(await digits.innerText(),"23:59");
    await action.click(); await page.locator("#hideSidebar").click();
    await page.locator("#timerShortcut").click(); assert.equal(await action.innerText(),"暂停");
    await page.reload(); await page.clock.fastForward(1439000); await page.locator("#showSidebar").click();
    assert.equal(await digits.innerText(),"05:00"); assert.equal(await page.locator("#timerNotice").innerText(),"专注完成");
    for (let round=1;round<4;round++) {
      await action.click(); await page.clock.fastForward(300000);
      assert.equal(await digits.innerText(),"25:00");
      await action.click(); await page.clock.fastForward(1500000);
    }
    assert.equal(await digits.innerText(),"15:00");
    assert.equal(await page.locator("#timerPhase").innerText(),"长休息");
    await action.click(); await page.clock.fastForward(1000); await page.locator("#timerReset").click();
    assert.equal(await digits.innerText(),"15:00"); assert.equal(await action.innerText(),"开始休息");
    console.log("PASS companion scaling at 2x DPR, drag vs click, restored position and mobile bounds; timer pause/resume, refresh, four focus rounds and break reset");
  } finally { await page.close(); }
};
