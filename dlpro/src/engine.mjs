import createCore,{OcgDuelMode as M,OcgMessageType as T,OcgResponseType as R,OcgQueryFlags as Q} from 'ocgcore-wasm'
import {fieldSkills} from './skill-additions.mjs'
export {M,T,R,Q}
export async function init(){return createCore({sync:true})}
const DEF=0x4000000
export const skillId=399908001
export const BLUE=89631139
export function createEngine(core,C,scripts,setup,script){
let errs=[],info=[],prompt=null,winner=null,handle,round=0,turn=0,phase=0,hint=0,last=null,used={},turnUsed={},flags=M.MODE_MR5|M.THREE_COLUMNS_FIELD|M.NO_MAIN_PHASE_2
const team=p=>({startingLP:setup.lp[p],startingDrawCount:4,drawCountPerTurn:1})
const cardReader=code=>{
 if(code>=skillId&&code<skillId+50)return {code,alias:0,setcodes:[],type:0x8000000,level:0,attribute:0,race:1n,attack:0,defense:0,lscale:0,rscale:0,link_marker:0}
 const c=C[code];if(!c)return null
 return {code,alias:c.alias,setcodes:c.sets,type:c.type,level:c.lv&255,attribute:c.attr,race:BigInt(c.race),attack:c.atk,defense:c.type&DEF?0:c.def,lscale:c.lv>>>24,rscale:(c.lv>>>16)&255,link_marker:c.type&DEF?c.def:0}
}
const custom=script(setup,C,skillId)
const scriptReader=key=>custom[key]??scripts[key]??null
const errorHandler=(kind,msg)=>{errs.push(msg);if(globalThis.DLPDEBUG)console.warn(kind,msg)}
let x=BigInt(setup.seed||1)
handle=core.createDuel({flags,seed:[x+1n,123456789n+x,270217123n,81930391319n+x],team1:team(0),team2:team(1),cardReader,scriptReader,errorHandler})
if(!handle)throw Error('引擎初始化失败')
for(const name of ['constant.lua','utility.lua'])core.loadScript(handle,name,scripts[name])
const add=(code,p,location,seq=0,position=8)=>core.duelNewCard(handle,{team:p,duelist:0,code,controller:p,location,sequence:seq,position})
for(let p of [0,1]){
 if(Object.hasOwn(fieldSkills,setup.skills[p]))add(fieldSkills[setup.skills[p]],p,8,5,1)
 for(let i=0;i<10;i++){let k=skillId+10*p+i;if(custom['c'+k+'.lua'])add(k,p,1)}
 for(let id of setup.main[p].slice().reverse())add(id,p,1)
 for(let id of setup.ex[p])add(id,p,64)
}
core.startDuel(handle)
function step(res){
 let log=[],pre=prompt
 if(res)core.duelSetResponse(handle,res)
 prompt=null;hint=0
 for(let i=0;i<5000;i++){
 let status=core.duelProcess(handle),msgs=core.duelGetMessage(handle)
 for(const a of msgs){
 const name=T[a.type]
 if(globalThis.DLPDEBUG)console.log(name,a)
 if(a.type===T.NEW_TURN){turn=a.player;round++;turnUsed={}}
 if(a.type===T.NEW_PHASE)phase=a.phase
 if(a.type===T.WIN)winner=a.player
 if(a.type===T.HINT){
 if(a.hint_type===3)hint=Number(a.hint)
 if(a.hint_type===202){let id=Number(a.hint&0xffffffffn);used[id]=(used[id]||0)+1;turnUsed[id]=1}
 }
 if(name?.startsWith('SELECT_')||name?.startsWith('ANNOUNCE_')||['SORT_CARD','SORT_CHAIN','ROCK_PAPER_SCISSORS'].includes(name))prompt=a
 log.push(a)
 if(a.type===T.RETRY){prompt=pre;return {retry:true,log}}
 }
 if(status===0){if(winner===null)winner=2;break}
 if(status===1)break
 }
 return {prompt,log}
}
function board(){const f=core.duelQueryField(handle)
return f.players.map((a,p)=>{
 // WebAssembly returns uint32, but overkill LP can be negative inside the core.
 let z={lp:Math.max(0,a.lp|0)}
 for(let location of [1,2,4,8,16,32,64]){
 const flags=location===4||location===8?Q.CODE|Q.POSITION|Q.ATTACK|Q.DEFENSE|Q.LEVEL|Q.RANK|Q.OVERLAY_CARD|Q.STATUS|Q.EQUIP_CARD|Q.COUNTERS:Q.CODE|Q.POSITION
 z[location]=core.duelQueryLocation(handle,{controller:p,location,flags})
 }return z
})}
return {step,board,get ui(){return {round,turn,phase,used,turnUsed,prompt,hint,winner,errs}},close(){if(handle){core.destroyDuel(handle);handle=null}}}
}


