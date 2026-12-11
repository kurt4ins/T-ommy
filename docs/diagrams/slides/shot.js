const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1920,height:1080},deviceScaleFactor:+process.argv[4]||1});
await p.goto('file://'+process.argv[2]);await p.evaluate(()=>document.fonts.ready);await p.screenshot({path:process.argv[3]});await b.close();})();
