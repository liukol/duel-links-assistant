const run=require('./testlib.cjs')
module.exports=fn=>run(async t=>{
 const {p,click,op,txt,state,assert}=t,L=s=>p.locator(s)
 const start=async(hand,mode='solo',first=0,place='yes',chain='skip',seed='387',opponent=[])=>{
  await click('config');await p.selectOption('#mode',mode);await p.selectOption('#first',String(first))
  for(const id of hand)await click('pick','0:'+id)
  if(mode==='both')for(const id of opponent)await click('pick','1:'+id)
  await L('#dialog details summary').last().click()
  await p.selectOption('#place',place);await p.selectOption('#auto',chain)
  await p.fill('#seed',seed);await click('start')
  await L('.myHand').waitFor()
 }
 const card=(id,area='.myHand')=>L(area+' [data-inspect="'+id+'"]').first()
 const use=async(id,area)=>{
  if(await L('.pickTray').count()){
   if(!area||area==='.myHand')return pick(id)
   await card(id,area).click()
   if(await op('confirmOne').count())await confirm()
   return
  }
  await card(id,area).click()
 }
 const move=async(id,a,area)=>{await use(id,area);await L('#cardMenu [data-action="'+a+'"]').first().click()}
 const skill=async n=>{await click('skillsHere');await L('#cardMenu .skillMove').filter({hasText:n}).first().click()}
 const phase=async(n='结束回合')=>{await click('phaseMenu');await L('#cardMenu .phaseMove').filter({hasText:n}).first().click()}
 const choose=async label=>{
  const el=L('#prompt button').filter({hasText:label}).first()
  const pos=await el.getAttribute('data-op')==='choosePos'
  await el.click()
  if(pos)await confirm()
 }
 const confirm=async()=>{await click('confirmOne')}
 const pick=async id=>{const el=L('.optionRow .candidate[data-inspect="'+id+'"]').first();const one=await el.getAttribute('data-op')==='chooseOne';await el.click();if(one)await confirm()}
 const pile=async(l,id,p0=0)=>{await click('pile',p0+':'+l);await L('#cardMenu .pileAction').first().click();await pick(id)}
 const summary=async()=>console.log('prompt:',(await txt()).replaceAll('\n',' | ').slice(0,250),'menu:',(await txt('#cardMenu')).slice(0,100),'toast:', (await txt('#toast')).slice(0,80),'log:',(await txt('#eventFeed')).slice(-140))
 try{await fn({...t,start,card,use,move,skill,phase,choose,pick,pile,L,summary})}
 catch(e){await summary();await t.shot('debug-'+require('node:path').basename(process.argv[1],'.cjs'));throw e}
})

