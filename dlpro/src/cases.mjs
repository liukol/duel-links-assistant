import {init,createEngine,M,T,R,skillId} from './engine.mjs'
import {makeScript} from './skills.mjs'
import {readFileSync} from 'node:fs'
export const C=JSON.parse(readFileSync('pool.json')),S=JSON.parse(readFileSync('scripts.json'))
const a=[80326401,89631139,8240199,24299458,71143015,55410871,17947697,89631139,89631139,80326401,80326401,62089826,97268402,54332792,30576089,71143015,71143015,43219114,97045737,17725109]
export const setup={lp:[4000,4000],main:[a,Array(20).fill(89631139)],ex:[[59822133,89604813,12381100,23995346,11443677,42097666,33698022,15982593,16699558],[]],seed:42,skills:['blue','none']}
export const core=await init()
export function run(setup,actions,verbose=true){
let g=createEngine(core,C,S,setup,makeScript)
let res=null,inputs=[],snap
for(let i=0;i<300;i++){
const result=g.step(res),m=g.ui.prompt,kind=T[m?.type],h=g.ui.hint
if(g.ui.errs.length||result.retry||!m){console.log('STOP',g.ui.errs,result.retry,g.ui.winner);break}
if(kind==='SELECT_CHAIN'&&!m.selects.length){res={type:R.SELECT_CHAIN,index:null};continue}
if(verbose)console.log(kind,h,kind==='SELECT_IDLECMD'?[m.activates.map(x=>x.code),m.special_summons.map(x=>x.code),m.pos_changes.map(x=>x.code)]:JSON.stringify(m,(_,v)=>typeof v==='bigint'?String(v):v))
let a=actions[inputs.length]
if(a===undefined)break
let ix=(arr,n)=>arr.findIndex(x=>x.code===n)
if(kind==='SELECT_IDLECMD'){
let [action,id]=a;let index=action>=6?null:ix(m[['summons','special_summons','pos_changes','monster_sets','spell_sets','activates'][action]],id);if(index===-1)break;res={type:R.SELECT_IDLECMD,action,index}
}else if(kind==='SELECT_CARD'||kind==='SELECT_TRIBUTE'){let indicies=a===null?null:[a].flat().map(n=>ix(m.selects,n));if(indicies?.includes(-1))break;res={type:R[kind],indicies}}
else if(kind==='SELECT_PLACE'){res={type:R[kind],places:[{player:m.player,location:a[0],sequence:a[1]}]}}
else if(kind==='SELECT_UNSELECT_CARD'||kind==='SELECT_CHAIN'){let index=a==null?null:ix(m.selects||m.select_cards,a);if(index===-1)break;res={type:R[kind],index}}
else if(kind==='SELECT_OPTION')res={type:R[kind],index:a}
else if(kind==='SELECT_POSITION')res={type:R[kind],position:a}
else if(kind==='SELECT_EFFECTYN'||kind==='SELECT_YESNO')res={type:R[kind],yes:!!a}
else break
inputs.push(res)
}
snap=g.board()
if(process.env.TRACE)console.log(snap[0][4],snap[0][8]);console.log('n',inputs.length,'hand',snap[0][2].map(x=>x.code),'field',snap[0][4].map(x=>x?.code),'gy',snap[0][16].map(x=>x.code))
g.close();return {snap,inputs}
}
if(process.argv[2])run(setup,JSON.parse(process.argv[2]))

