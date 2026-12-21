require('./testlib.cjs')(async({p,op,click,shot,txt,assert})=>{
const fit=async ()=>{let sz=await p.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]);assert(sz[0]<=sz[1]+1,'横向溢出 '+sz.join(' > '))}
await click('odds');assert.match(await txt('#modal'),/95.22%/);assert.match(await txt('#modal'),/98.04%/)
await click('oddsPractice','5');assert.equal(await p.inputValue('#first'),'1')
assert.equal(await p.locator('#picks0 [data-op="unpick"]').count(),5)
await click('start')
assert.equal(await p.locator('.myHand').locator('.handcard').count(),5)
assert.equal(await p.locator('.myHand .handcard .physical').count(),5)
console.log('OK · exact odds to hand')
await click('go','edit')
for(let width of [1366,1180,1024,820,600,390,360,320]){
 await p.setViewportSize({width,height:width>1050?768:844})
 await fit()
 if(width===1366||width===390)await shot('deck'+width)
 await click('go','skills');await fit();await click('go','edit')
 await click('go','play');await fit()
 if(width===390||width===1366)await shot('wall'+width)
 await click('go','edit')
 console.log('OK ·',width)
}
})
