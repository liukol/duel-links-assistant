const {chromium}=require('playwright-core'),assert=require('node:assert/strict'),path=require('node:path'),url=require('node:url')
module.exports=async fn=>{let b=await chromium.launch({channel:'msedge',headless:true})
try{
 let p=await b.newPage({viewport:{width:1440,height:920},deviceScaleFactor:1,hasTouch:!!process.env.TOUCH,acceptDownloads:true})
 p.setDefaultTimeout(5500);p.setDefaultNavigationTimeout(35000);let failures=[]
 p.on('console',m=>{if(m.type()==='error'&&!m.text().includes('Failed to load resource')){console.log('console error',m.text().slice(0,400));failures.push(m.text())}})
 p.on('pageerror',e=>{console.log('page error',e.message.slice(0,200));failures.push(e.message.slice(0,200))})
 p.on('dialog',d=>d.accept())
 let op=(k,v)=>p.locator('[data-op="'+k+'"]'+(v!==undefined?'[data-v="'+v+'"]':''))
 const click=async(k,v)=>{await op(k,v).first().click()}
 const shot=async(n,opts={})=>p.screenshot({path:n+'.png',...opts})
 const txt=async(s='#prompt')=>p.locator(s).innerText({timeout:1000}).catch(()=>'-')
 const state=async()=>console.log((await txt()).replaceAll('\n',' ').slice(0,350))
 if(!process.env.ONLINE)await p.addInitScript(()=>{localStorage.setItem('DLPRO.card-ref.v1','offline')})
 await p.goto(url.pathToFileURL(path.resolve('../DLPRO.html')).href)
 await p.waitForSelector('#deckpane',{timeout:9000}).catch(async()=>{throw Error('boot: '+await txt('#app'))})
 await fn({p,op,click,shot,txt,state,assert})
 assert.deepEqual(failures,[])
}catch(e){console.error(String(e.stack||e).split('\n').slice(0,14).map(x=>x.slice(0,260)).join('\n'));process.exitCode=1}finally{await b.close()}}
