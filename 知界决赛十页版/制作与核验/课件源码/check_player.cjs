const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url');
const {chromium}=require('playwright-core');
const folder=path.resolve(process.argv[2]),target=path.join(folder,'solo'),root=path.resolve(__dirname,'../..');
fs.mkdirSync(target,{recursive:true});
const html=path.join(target,'show.html');fs.copyFileSync(path.join(root,'知界-单文件联播.html'),html);
const states=JSON.parse(fs.readFileSync(path.join(folder,'tree.json'),'utf8'));
(async()=>{
 const b=await chromium.launch();
 try{
 const context=await b.newContext({offline:true,viewport:{width:1366,height:768}});
 const p=await context.newPage(),bad=[],requests=[];p.setDefaultTimeout(6500);
 p.on('pageerror',e=>bad.push(String(e)));p.on('request',req=>{if(!/^(file|data):/.test(req.url()))requests.push(req.url())});
 await p.goto(pathToFileURL(html).href);
 const key=n=>p.keyboard.press(n),curr=()=>p.evaluate(()=>[Number(document.body.dataset.page),Number(document.body.dataset.build)]);
 const check=async(n,k=0)=>{assert.deepEqual(await curr(),[n,k]);if(n!==0){await p.locator('#slide').evaluate(el=>el.decode());assert.equal(await p.locator('#slide').evaluate(el=>el.naturalWidth),1920)}};
 await check(1);await key('h');assert(await p.isVisible('#tips'));await key('Escape');
 await key('f');await p.waitForFunction(()=>!!document.fullscreenElement);await key('f');await p.waitForFunction(()=>!document.fullscreenElement);
 await key('8');await check(8);await key('v');await check(0);
 const video=p.locator('#film');
 await p.waitForFunction(()=>document.querySelector('video').currentTime>.6);
 await key('Space');assert(await video.evaluate(el=>el.paused));
 await key('Space');await p.waitForFunction(()=>!document.querySelector('video').paused);
 const chapters=p.locator('#chapters button');
 assert.equal(await chapters.count(),6);
 for (const [i,at] of [0,8,24,38,50,68.4].entries()){
   await chapters.nth(i).click();
   await p.waitForFunction(t=>{const v=document.querySelector('video');return !v.seeking&&!v.paused&&v.currentTime>=t&&v.currentTime<t+2},at);
   await check(0);
 }
 await chapters.nth(1).click();
 for (const [keyName,point] of [['ArrowDown',15.45],['ArrowDown',23.45],['ArrowUp',15.45]]){
   await key(keyName);
   await p.waitForFunction(t=>{const v=document.querySelector('video');return !v.seeking&&v.paused&&Math.abs(v.currentTime-t)<.1},point).catch(async error=>{
     console.error({keyName,point,state:await video.evaluate(v=>[v.currentTime,v.seeking,v.paused,v.hidden]),errors:bad});throw error;
   });
 }
 await p.screenshot({path:path.join(folder,'paused-chapter.png')});
 await key('Space');await p.waitForFunction(()=>!document.querySelector('video').paused);
 await key('r');await p.waitForFunction(()=>document.querySelector('video').currentTime<.55&&!document.querySelector('video').paused);
 await key('ArrowLeft');await check(8,1);await key('PageDown');await check(0);await key('ArrowRight');await check(9);
 await key('Home');await check(1);
 let seen=[];
 for (const s of states){
  for(let j=0;j<=s.builds.length;j++){
   await check(s.page,j);seen.push([s.page,j]);
   await key('PageDown');
  }
  if(s.page===8){
    await check(0);
    for(const sec of [5,14,21,33,43,53,59,66,72]){
     await p.waitForFunction(s=>document.querySelector('video').currentTime>=s,sec,{timeout:21000});
     await p.screenshot({path:path.join(folder,'inspect-'+sec+'.png')})
    }
    await p.waitForFunction(()=>document.querySelector('video').ended,null,{timeout:11000});
    await check(0);assert(await video.isVisible());assert.equal(await video.evaluate(el=>el.duration),75);
    await key('PageDown');await check(9)
  }
 }
 await check(10);await key('Home');await check(1);await key('0');await check(10);
 assert.equal(seen.length,23);assert.deepEqual(requests,[]);assert.deepEqual(bad,[]);
 console.log('23 stages, full offline video, back, skip, replay and navigation passed');
 fs.writeFileSync(path.join(folder,'browser.json'),JSON.stringify({offline:true,independent_file:true,stages:seen.length,pause:true,replay:true,back:true,skip:true,completed_movie:true,chapter_buttons:6,step_between_results:true,fullscreen:true,network_requests:requests,page_errors:bad},null,2)+'\n')
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
