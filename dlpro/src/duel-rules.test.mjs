import {C,S,core} from './cases.mjs'
import {createEngine,T,R,skillId} from './engine.mjs'
import {makeScript} from './skills.mjs'
import assert from 'node:assert/strict'
const knight=91152256,be=89631139,kite=511000011,magic=62279055,lava=102380
const basic=ids=>[...ids,...Array(20-ids.length).fill(knight)]
const place=(m)=>{
 for(let location of [4,8])for(let sequence of [2,1,3,5,6]){
  if((m.field_mask&(1<<((location===4?0:8)+sequence)))===0)
    return {type:R.SELECT_PLACE,places:[{player:m.player,location,sequence}]}
 }
 throw Error('No legal place')
}
function test(extra,run){
 let s={seed:123456,ex:[[],[]],main:[basic([]),basic([])],skills:['none','none'],lp:[4000,4000],...extra}
 let g=createEngine(core,C,S,s,makeScript)
 let log=[]
 try{
  let res=null
  for(let i=0;i<180;i++){
   let x=g.step(res);log.push(...x.log)
   assert.equal(!!x.retry,false,'rejected '+JSON.stringify(res))
   let {prompt:m,round,phase,winner,errs}=g.ui
   assert.deepEqual(errs,[])
   if(process.env.TRACE&&m&&!(m.type===T.SELECT_CHAIN&&!m.selects.length))console.log(round,phase,T[m.type],m.player,m.selects?.map(c=>c.code),m.activates?.map(c=>c.code),g.board().map(a=>a.lp))
   if(m?.type===T.SELECT_PLACE){res=place(m);continue}
   if(m?.type===T.SELECT_CHAIN&&!m.selects.length){res={type:R.SELECT_CHAIN,index:null};continue}
   res=run({m,g,s,round,phase,winner,log,f:g.board()})
   if(res==='done')return
   if(!res&&m?.type===T.SELECT_CHAIN)res={type:R.SELECT_CHAIN,index:null}
   if(!res)throw Error('Unhandled '+JSON.stringify(m,(_,v)=>typeof v==='bigint'?v.toString():v))
  }
  throw Error('test did not terminate')
 }finally{g.close()}
}
const idle=(action,index=null)=>({type:R.SELECT_IDLECMD,action,index})
const battle=(action,index=null)=>({type:R.SELECT_BATTLECMD,action,index})
const chain=index=>({type:R.SELECT_CHAIN,index})
const field=id=>({action:'put',id,times:1,condition:0})
const end=()=>idle(7),bp=()=>idle(6)
const card=index=>({type:R.SELECT_CARD,indicies:[index]})
let negates=0
test({main:[basic([kite]),basic([])],skills:['none','custom'],custom:[{},field(be)]},({m,g,round,f,log})=>{
 if(round===1&&m.type===T.SELECT_IDLECMD){
  assert.equal(f[0][2].length,4);assert.equal(f[1][2].length,4);assert.equal(m.to_bp,false);return end()
 }
 if(m.type===T.SELECT_IDLECMD&&round===2){
   if(!g.ui.used[skillId+10]){assert.equal(f[1][2].length,5);return idle(5,m.activates.findIndex(x=>x.code===skillId+10))}
   if(m.summons.length)return idle(0,0)
   return bp()
 }
 if(m.type===T.SELECT_BATTLECMD){
   assert.equal(m.to_m2,false)
   if(m.attacks.length)return battle(1,0)
   assert.equal(negates,2)
   assert.equal(f[0].lp,4000)
   assert.equal(f[0][32][0].code,kite)
   return 'done'
 }
 if(m.type===T.SELECT_CHAIN){
  const ix=m.selects.findIndex(x=>x.code===kite)
  if(ix>=0&&log.filter(e=>e.type===T.ATTACK).length>negates){negates++;return chain(ix)}
 }
})
console.log('OK · start 4000 / 4 then 5 / no MP2 / two attacks, hand and GY Kiteroid')
test({main:[basic([magic]),basic([])]},({m,round,f,log})=>{
 if(m.type===T.SELECT_IDLECMD){
  if(round===1)return m.spell_sets.length?idle(4,0):end()
  if(round===2)return m.summons.length?idle(0,0):bp()
 }
 if(m.type===T.SELECT_CHAIN&&m.selects.some(x=>x.code===magic))return chain(m.selects.findIndex(x=>x.code===magic))
 if(m.type===T.SELECT_CARD)return card(0)
 if(m.type===T.SELECT_BATTLECMD){
  if(m.attacks.length)return battle(1,0)
  assert.equal(f[0].lp,4000);assert.equal(f[1].lp,3300)
  return 'done'
 }
})
console.log('OK · 1400 direct attack redirected by Magic Cylinder, 700 effect damage')
test({skills:['custom','none'],custom:[field(lava),{}]},({m,g,round,f})=>{
 if(m.type===T.SELECT_IDLECMD){
  if(round===1&&!g.ui.used[skillId])return idle(5,0)
  if(round<3)return end()
  assert.equal(f[0].lp,3500)
  return 'done'
 }
 if(m.type===T.SELECT_CHAIN&&m.forced)return chain(0)
})
console.log('OK · Lava Golem standby, 500 effect damage')
test({skills:['master','none'],main:[basic([be,38517737,71143015,be,62089826]),basic([])]},({m,g,round,f})=>{
 if(m.type===T.SELECT_IDLECMD){
  if(!g.ui.used[skillId])return idle(5,m.activates.findIndex(x=>x.code===skillId))
  assert(f[0][16].some(x=>x.code===23995346));assert(f[0][16].some(x=>x.code===5405694))
  assert(f[0][2].some(x=>x.code===62089826))
  assert(!m.activates.some(x=>x.code===skillId));return 'done'
 }
 if(m.type===T.SELECT_CARD)return card(Math.max(0,m.selects.findIndex(x=>x.code===62089826)))
})
console.log('OK · Master of Blue-Eyes / search / two external GY cards / once per duel')

test({skills:['peak','power']},({m,f})=>{
 if(m.type===T.SELECT_IDLECMD){
  assert.equal(f[0][8][5].code,50913601)
  assert.equal(f[1][8][5].code,59197169)
  if(m.summons.length)return idle(0,0)
  return 'done'
 }
})
console.log('OK · two different starting field spells')
for(const k of ['destiny','drawLight','levelUp','levelDown','levelCopy','swap']){
 let decided=0
 test({skills:[k,'custom'],custom:[{},field(be)],main:[basic([knight,be,knight,knight,knight,17947697,knight]),basic([])]},({m,g,round,f})=>{
  if(round===1&&m.type===T.SELECT_IDLECMD)return end()
  if(round===2&&m.type===T.SELECT_IDLECMD){
    if(!g.ui.used[skillId+10])return idle(5,0)
    return bp()
  }
  if(round===2&&m.type===T.SELECT_BATTLECMD)return m.attacks.length?battle(1,0):battle(3)
  if(round===3){
    if(m.type===T.SELECT_YESNO){decided++;return {type:R.SELECT_YESNO,yes:true}}
    if(m.type===T.SELECT_CARD){
     let id=k==='destiny'?17947697:be
     const idx=m.selects.findIndex(x=>x.code===id)
     return card(Math.max(0,idx))
    }
    if(m.type===T.SELECT_IDLECMD){
     assert.equal(f[0].lp,1000)
     if(k==='destiny'||k==='drawLight'){
      assert.equal(decided,1,k)
      assert.equal(f[0][2].length,5)
      assert.equal(f[0][2].filter(x=>x.code===17947697).length,1,k+' choice')
      assert.equal(g.ui.used[skillId],1)
      assert.equal(f[0][1].length,15)
     }else{
      if(k!=='swap'&&m.summons.length)return idle(0,0)
      if(!g.ui.used[skillId]){
       const i=m.activates.findIndex(x=>x.code===skillId);assert(i>=0,'cannot choose '+k);return idle(5,i)
      }
      if(k==='swap')assert.equal(f[0][2].length,5)
      else assert.equal(f[0][4][2].level,{levelUp:12,levelDown:1,levelCopy:8}[k])
     }
     return 'done'
    }
  }
 })
 console.log('OK · skill',k)
}

