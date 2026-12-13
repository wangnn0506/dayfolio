const assert=require("node:assert/strict");
const path=require("node:path");

module.exports=async page=>{
  assert.equal(await page.getByText("每日菜谱",{exact:true}).count(),0);
  const sidebar=page.locator("#sidebar");
  const close=page.getByRole("button",{name:"收起侧栏"}),open=page.getByRole("button",{name:"展开侧栏"});
  const choose=sidebar.locator("#choosePhoto"),file=sidebar.locator("#photoFile");
  await close.click();
  assert.equal(await sidebar.isVisible(),false);
  assert.equal(await open.getAttribute("aria-expanded"),"false");
  await page.reload();await open.waitFor();
  assert.equal(await sidebar.isVisible(),false);
  await open.press("Enter");
  await choose.waitFor();
  assert.equal(await close.getAttribute("aria-expanded"),"true");
  await page.waitForFunction(()=>!document.getElementById("choosePhoto").disabled);
  assert.equal(await page.locator("#resetPhoto").isVisible(),false);
  const gradient=()=>page.locator("#capture").evaluate(el=>getComputedStyle(el).backgroundImage);
  const defaultGlass=await gradient();
  const dialog=page.waitForEvent("filechooser");
  await choose.click();
  await (await dialog).setFiles(path.join(__dirname,"../../web/cover.jpg"));
  await page.waitForFunction(()=>!document.querySelector("#photoBackdrop").hidden && document.querySelector("#photoBackdrop").naturalWidth>0);
  await page.reload();
  await page.waitForFunction(()=>document.querySelector("#photoBackdrop").naturalWidth>0);
  // Two colour bands make the direction of the sampled gradient observable.
  const uploadBands=async(left,right)=>{
    const png=await page.evaluate(([left,right])=>{
      const c=document.createElement("canvas");c.width=120;c.height=80;
      const ctx=c.getContext("2d");ctx.fillStyle=left;ctx.fillRect(0,0,60,80);
      ctx.fillStyle=right;ctx.fillRect(60,0,60,80);
      return c.toDataURL("image/png").split(",")[1];
    },[left,right]);
    await file.setInputFiles({name:"bands.png",mimeType:"image/png",buffer:Buffer.from(png,"base64")});
  };
  const waitForBands=warmLeft=>page.waitForFunction(warm=>{
    const style=getComputedStyle(document.querySelector("#capture"));
    const rgb=key=>style.getPropertyValue(key).trim().split(/\s+/).map(Number);
    const left=rgb("--glass-left"),right=rgb("--glass-right");
    return (warm ? left[0]>left[2]+20 && right[2]>right[0]+20 :
                   right[0]>right[2]+20 && left[2]>left[0]+20);
  },warmLeft);
  // Sample the rendered glass and the same wallpaper just above it.
  for(const [color,dark] of [["#101923",true],["#f5eee6",false]]){
    await uploadBands(color,color);
    await page.waitForFunction(wantDark=>{
      const bar=document.querySelector("#capture");
      return !document.querySelector("#choosePhoto").disabled && bar.classList.contains("dark-glass")===wantDark;
    },dark);
    for(const id of ["sidebar","dayHeading"]){
      const surface=page.locator("#"+id);
      await page.waitForFunction(([id,want])=>document.getElementById(id).classList.contains("dark-glass")===want,[id,dark]);
      const material=await surface.evaluate(el=>{
        const css=getComputedStyle(el);
        return {filter:css.backdropFilter,gradient:css.backgroundImage,opacity:css.getPropertyValue("--glass-opacity")};
      });
      assert.match(material.filter,/blur/);
      assert.match(material.gradient,/linear-gradient/);
      assert.equal(Number(material.opacity),.19);
    }
    for(const [view,selector] of [["notes",'[data-panel="notes"]'],["history","#history"]]){
      await sidebar.locator('[data-view="'+view+'"]').click();
      await page.waitForFunction(([selector,dark])=>{
        const panel=document.querySelector(selector),style=getComputedStyle(panel);
        return panel.style.getPropertyValue("--glass-middle") && panel.classList.contains("dark-glass")===dark &&
          style.backgroundImage.includes("gradient") && style.backdropFilter.includes("blur");
      },[selector,dark]);
    }
    await page.locator("#journalHome").click();
    const dateBox=await page.locator("#dayHeading").boundingBox();
    assert.ok(dateBox.y>=0 && dateBox.y<80,"desktop date at top");
    const bar=await page.locator("#capture").boundingBox();
    const png=await page.screenshot({clip:{x:Math.floor(bar.x+bar.width/2),y:Math.floor(bar.y)-30,width:2,height:60}});
    const {throughGlass,background,ink,blur}=await page.evaluate(async b64=>{
      const bytes=Uint8Array.from(atob(b64),ch=>ch.charCodeAt(0));
      const bitmap=await createImageBitmap(new Blob([bytes],{type:"image/png"}));
      const canvas=document.createElement("canvas");canvas.width=2;canvas.height=60;
      const ctx=canvas.getContext("2d");ctx.drawImage(bitmap,0,0);
      const pixel=y=>Array.from(ctx.getImageData(0,y,1,1).data).slice(0,3);
      return {throughGlass:pixel(55),background:pixel(2),
              ink:getComputedStyle(document.querySelector("#thought")).color.match(/\d+/g).map(Number),
              blur:getComputedStyle(document.querySelector("#capture")).backdropFilter};
    },png.toString("base64"));
    assert.match(blur,/blur/);
    assert.ok(throughGlass.every((v,i)=>Math.abs(v-background[i])<25),"glass retains wallpaper colour");
    const lum=rgb=>rgb.map(v=>v<=10?v/3294.6:((v/255+.055)/1.055)**2.4)
      .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
    const [low,high]=[lum(throughGlass),lum(ink)].sort((a,b)=>a-b);
    assert.ok((high+.05)/(low+.05)>=4.5,"readable text on the rendered glass");
  }
  await uploadBands("#101923","#f5eee6");
  await page.waitForFunction(()=>document.querySelector("#sidebar").classList.contains("dark-glass")
    && !document.querySelector("#dayHeading").classList.contains("dark-glass"));
  await uploadBands("#e84b15","#2458d4");await waitForBands(true);
  const tinted=await gradient();assert.match(tinted,/linear-gradient/);assert.notEqual(tinted,defaultGlass);
  await uploadBands("#2458d4","#e84b15");await waitForBands(false);
  const reversed=await gradient();assert.notEqual(reversed,tinted);
  await page.reload();await waitForBands(false);assert.equal(await gradient(),reversed);
  await file.setInputFiles({name:"broken.png",mimeType:"image/png",buffer:Buffer.from("invalid picture")});
  await page.getByText("无法读取这张图片，请换一张").waitFor();
  assert.equal(await page.locator("#photoBackdrop").isVisible(),true);
  assert.equal(await gradient(),reversed);
  await page.setViewportSize({width:390,height:650});
  await open.waitFor();await waitForBands(false);await open.click();
  assert.equal(await page.locator("main").evaluate(el=>el.inert),true);
  await page.keyboard.press("Escape");await open.waitFor();
  await open.click();
  await sidebar.locator("#resetPhoto").click();
  await page.waitForFunction(()=>document.querySelector("#photoBackdrop").hidden);
  assert.equal(await gradient(),defaultGlass);
  await page.locator("#sidebarShade").click({position:{x:380,y:320}});
  assert.equal(await open.isVisible(),true);
  await open.click();
  await sidebar.locator('[data-view="notes"]').click();
  await open.waitFor();
  assert.equal(await page.locator('[data-panel="notes"]').isVisible(),true);
  await page.setViewportSize({width:1280,height:830});
  await page.reload();
  await choose.waitFor();
  await page.waitForFunction(()=>!document.getElementById("choosePhoto").disabled);
  assert.equal(await page.locator("#resetPhoto").isVisible(),false);
  const filter=await page.locator("aside").evaluate(el=>getComputedStyle(el).backdropFilter);
  assert.match(filter,/blur/);
  console.log("PASS wallpaper-matched glass, warm/cool direction and reset, desktop sidebar preference, mobile drawer, sidebar photo picker, shared local save, reload, invalid upload, reset, frost and meal removal");
};
