process.env.TOUCH='1'
require('./board-test-lib.cjs')(async({start,p,click,op,txt,L,move,skill,choose,use,pick,card,assert,shot})=>{
 const sage=8240199,white=89631139,wishes=80326401,trap=97268402
 const tap=b=>b.first().tap(), opts=id=>L('.candidate[data-inspect="'+id+'"]')
 const steps=()=>txt('.logRail .railHead')
 const image=async(name,selector,id)=>{
  if(process.env.ONLINE)await L(selector+' [data-pic="'+id+'"][data-origin=ref] img').first().waitFor({timeout:15000})
  if(process.env.VIEWS)await shot('06-'+name)
 }
 const screens=[[1440,920],[1366,768],[1024,768],[910,660],[820,390],[660,375],[390,844],[360,740],[320,568],[768,1024]]
 async function inspect(name,selector){
  for(const [width,height] of screens){
   await p.setViewportSize({width,height})
   const problems=await p.evaluate(selector=>{
    const lost=[]
    const box=document.querySelector('.table').getBoundingClientRect()
    for(const el of document.querySelectorAll(selector)){
     let r=el.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2
     if(!r.width||!r.height)continue
     if(r.x<box.x-1||r.y<box.y-1||r.right>box.right+1||r.bottom>box.bottom+1||!el.contains(document.elementFromPoint(x,y)))lost.push([el.className,el.textContent.slice(0,25),Math.round(x),Math.round(y)])
    }
    return lost
   },selector)
   if(problems.length||process.env.VIEWS&&[390,820,1440,320].includes(width))await shot('06-'+name+'-'+width)
   assert.deepEqual(problems,[],name+' controls at '+width+'×'+height+' '+JSON.stringify(problems))
  }
  await p.setViewportSize({width:1366,height:768})
 }
 await start([sage,white,wishes,62089826],'trap',0,'yes','all')
 await move(sage,0)
 const question=await txt('.windowReq')
 assert.match(question,/怪兽区/);assert.match(question,/青之眼贤士/);assert.match(question,/召唤时才能发动/)
 assert(question.indexOf('否 · 放弃')<question.indexOf('是 · 发动'))
 await inspect('yesno','.yesNo button,.effectPic,.windowReq .reqTitle button')
 await tap(L('.yesNo .primary'))
 const c1=await steps()
 assert.equal(await op('confirmOne').isDisabled(),true)
 assert.match(await txt('.chainFlow'),/C1 青之眼贤士/)
 assert.equal(await L('.opHand [data-inspect]').count(),0)
 assert.equal(await L('.candidate').count(),1)
 assert.equal(await L('.pickDetail').count(),0)
 await tap(opts(trap))
 assert.equal(await steps(),c1);assert.match(await txt('#inspection'),/效果遮蒙者/)
 assert.equal(await op('confirmOne').isEnabled(),true)
 await image('chain-active','.pickTray',trap)
 await inspect('chain','.candidate,.responseRow button,.trayHeader button,.pickDetail')
 await tap(op('foldDecision'));await tap(op('foldDecision'))
 assert.equal(await L('.candidate.picked').count(),1)
 await tap(opts(trap));assert.equal(await op('confirmOne').isDisabled(),true)
 await tap(opts(trap));await tap(op('confirmOne'))
 assert.equal(await L('.arena .marked').count(),0)
 assert.equal(await op('confirmOne').isDisabled(),true)
 await tap(card(sage,'.arena'))
 assert.equal(await L('.candidate.picked').count(),1)
 await inspect('target','.candidate,.arena .marked,.responseRow button,.trayHeader button,.pickDetail')
 await tap(op('confirmOne'))
 assert.match(await txt('#eventFeed'),/C2 · 效果遮蒙者/)
 await click('restart')
 await skill('白龙调度')
 await pick(wishes);await pick(white)
 assert.equal(await L('.responseRow .primary').isDisabled(),true)
 assert.equal(await L('.responseRow .ghost').isEnabled(),true)
 const fusion=71143015
 assert.equal(await opts(fusion).count(),3)
 await opts(fusion).nth(0).click();await opts(fusion).nth(1).click()
 assert.equal(await L('.candidate.picked').count(),2)
 assert.equal(new Set(await L('.candidate.picked').evaluateAll(els=>els.map(e=>e.dataset.zone))).size,2)
 await opts(fusion).nth(2).click()
 assert.equal(await L('.candidate.picked').count(),2)
 assert.match(await txt('#toast'),/最多选择/)
 await opts(fusion).nth(0).click()
 assert.equal(await opts(fusion).nth(1).getAttribute('aria-pressed'),'true')
 await p.keyboard.press('Escape');assert.equal(await L('.candidate.picked').count(),0)
 await p.setViewportSize({width:390,height:844})
 await tap(opts(55410871))
 assert.equal(await L('.candidate.picked').count(),1)
 const row=L('.pickTray .optionRow')
 const off=await row.evaluate(e=>e.scrollLeft)
 await tap(op('foldDecision'));await tap(op('foldDecision'))
 assert(Math.abs(await row.evaluate(e=>e.scrollLeft)-off)<3)
 await image('many','.pickTray',55410871)
 await p.setViewportSize({width:1366,height:768})
 await choose('确认已选')
 assert.equal(await card(55410871).count(),1)
 assert.equal(await L('.logRail details').count(),0)
 console.log('OK · 10 viewports / trigger, chain, board / no auto-submit / card details / duplicate physical copies / scroll state / Chaos MAX')
})

