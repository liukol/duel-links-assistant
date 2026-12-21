process.env.TOUCH='1'
require('./board-test-lib.cjs')(async({p,start,click,op,card,move,L,txt,skill,assert,shot})=>{
 const tap=async b=>{await b.first().tap()}
 await start([8240199,89631139,80326401,62089826],'trap',0,'yes','auto')
 assert.match(await txt('.timingSwitch'),/AUTO/)
 for(const mode of ['ON','OFF','AUTO']){
  await tap(op('cycleTiming'));assert.match(await txt('.timingSwitch'),new RegExp(mode))
 }
 for(const [width,height] of [[1440,920],[1920,1080],[1366,768],[1200,800],[1024,768],[910,660],[820,390],[720,480],[660,375],[390,844],[360,740],[320,568],[768,1024]]){
  await p.setViewportSize({width,height})
  await p.mouse.move(2,2)
  const hidden=await p.evaluate(()=>{
   let bad=[]
   for(let el of document.querySelectorAll('.myHand .handcard, .tableSkill,.phaseOrb,.timingSwitch, .arena .pile')){
    let r=el.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2
    if(!el.contains(document.elementFromPoint(x,y)))bad.push(el.className+' center '+Math.round(x)+'/'+Math.round(y))
   }
   for(let a of document.querySelectorAll('.tableSkill,.phaseOrb,.timingSwitch'))for(let b of document.querySelectorAll('.arena .pileCards,.arena .space')){
    let x=a.getBoundingClientRect(),y=b.getBoundingClientRect()
    if(Math.min(x.right,y.right)-Math.max(x.left,y.left)>3&&Math.min(x.bottom,y.bottom)-Math.max(x.top,y.top)>3)bad.push(a.className+' vs '+b.className)
   }
   return bad
  })
  if(hidden.length){console.log(width+'x'+height,hidden);await shot('coverage-'+width)}
  assert.deepEqual(hidden,[])
  if([390,820,1440].includes(width))for(const id of [8240199,80326401,62089826]){
   await tap(card(id));await L('#cardMenu .moveItem').first().waitFor({state:'visible'})
   const r=await L('#cardMenu').boundingBox()
   assert(r.x>=0&&r.y>=0&&r.x+r.width<=width+1&&r.y+r.height<=height+1)
   await tap(card(id));assert.equal(await L('#cardMenu:visible').count(),0)
  }
 }
 await p.setViewportSize({width:390,height:844})
 await tap(card(8240199));await tap(L('#cardMenu [data-action="0"]'))
 await tap(L('#prompt button:has-text("是 · 发动")'))
 assert.match(await txt(),/效果遮蒙者/)
 assert.equal(await L('.opHand [data-inspect]').count(),0)
 await tap(L('.candidate[data-inspect="97268402"]'));await tap(op('confirmOne'));await tap(card(8240199,'.arena'));await tap(op('confirmOne'))
 assert.match(await txt('#eventFeed'),/C2 · 效果遮蒙者/)
 console.log('OK · touch menus / 13 viewports / chain toggle / manual hand-trap response')
})

