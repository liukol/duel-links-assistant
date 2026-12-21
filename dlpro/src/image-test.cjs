const {zipSync}=require('fflate')
require('./testlib.cjs')(async ({p,op,click,txt,assert})=>{
 // Exercise the importer with a single transparent pixel, never a card scan.
 const blank=await p.evaluate(()=>{const c=document.createElement('canvas');c.width=1;c.height=1;return c.toDataURL().split(',')[1]})
 const bytes=()=>Buffer.from(blank,'base64')
 const zip=Buffer.from(zipSync({'pics/89631139.png':bytes(),'pics/80326401.png':bytes(),'pics/field/89631139.jpg':bytes(),'bad.lua':Buffer.from('do not run'),'pics/5555555.png':Buffer.from('Invalid picture'),'docs/other.png':bytes()}))
 const f={name:'local.ypk',mimeType:'application/zip',buffer:zip}
 const choose=async(op,f)=>{let wait=p.waitForEvent('filechooser');await click(op);await (await wait).setFiles(f)}
 await click('pics');await choose('picsFiles',f)
 await p.waitForFunction(()=>document.querySelector('#toast')?.textContent.includes('成功导入'),undefined,{timeout:6000})
 console.log(await txt('#toast'))
 assert.match(await txt('#modal'),/2 张 · 本机保存/)
 await click('close')
 await p.waitForSelector('[data-pic="89631139"][data-origin="local"]')
 await p.reload()
 await p.waitForSelector('#deckpane [data-pic="80326401"][data-origin="local"]')
 await click('config');await click('pick','0:80326401');await click('start')
 await p.waitForSelector('.myHand [data-pic="80326401"][data-origin="local"]')
 await click('go','edit');await click('pics');await click('picsClear');await click('picsClearYes')
 // IndexedDB commits asynchronously. Wait for the settings page to replace the confirmation.
 await p.waitForSelector('#modal #imageMode',{timeout:10000})
 assert.match(await txt('#modal'),/0 张 · 本机保存/)
 await click('close');await p.waitForSelector('[data-pic="89631139"][data-origin="text"]')
 console.log('OK · local YPK / IndexedDB / reload / hand / clear')
})
