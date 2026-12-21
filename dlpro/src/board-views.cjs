process.env.ONLINE='1'
require('./testlib.cjs')(async({p,click,op,txt,shot,assert})=>{
 await click('config');await p.selectOption('#mode','trap')
 for(let n of [8240199,89631139,80326401,24299458])await click('pick','0:'+n)
 await p.locator('#dialog summary').last().click();await p.fill('#seed','42')
 await click('start')
 console.log('Start',await txt('#toast'),await txt('#prompt'))
 const pictures=()=>p.waitForFunction(()=>document.querySelectorAll('.myHand .pic[data-origin=ref]').length===4,undefined,{timeout:12000})
 await pictures();await shot('board-start')
 await p.locator('.myHand .handcard').nth(0).click()
 console.log('Menu',await txt('#cardMenu'))
 await shot('board-tap')
 await p.locator('#cardMenu [data-action="0"]').click()
 console.log('summoned',await txt())
 await shot('board-effect')
 await click('undo')
 for(const [width,height] of [[1366,768],[390,844],[820,390]]){
  await p.setViewportSize({width,height})
  await pictures(); await shot('board-'+width)
 }
 await p.setViewportSize({width:1366,height:768})
 await click('skillsHere')
 console.log('skill',await txt('#cardMenu'))
 await p.locator('#cardMenu .skillMove').first().click()
 console.log('before reveal',await txt('#prompt'))
 await shot('board-reveal')
})

