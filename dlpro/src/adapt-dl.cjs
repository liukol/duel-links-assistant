// Run after data.cjs. Build input is a frozen source snapshot; no downloads at runtime.
const fs=require('node:fs'),z=require('fflate'),{DatabaseSync}=require('node:sqlite')
const C=require('./pool.json'),S=require('./scripts.json'),cn=require('./cards.json')
const db=new DatabaseSync('unofficial.cdb')
const dl=Array.from({length:7},(_,i)=>require('./full'+(i+1)+'.json')).flat().filter(x=>x.release&&x.release.slice(0,10)<='2026-12-21'&&!x.rush)
const names=fs.readFileSync('dl-unique.tsv','utf8').trim().split(/\r?\n/).map(v=>v.split(' '))
const zip=z.unzipSync(fs.readFileSync('lua.zip'),{filter:o=>/CardScripts-master\/(unofficial\/c\d+\.lua|pre-errata\/c88264978\.lua)$/.test(o.name)})
const sql=db.prepare('SELECT * FROM datas JOIN texts USING(id) WHERE id=?')
sql.setReadBigInts(true)
const findEn=(title)=>dl.find(d=>d.name===title)
function loadLua(id,folder='unofficial'){
 let k='c'+id+'.lua',b=zip['CardScripts-master/'+folder+'/'+k]
 if(!b)throw Error('Missing script '+k)
 S[k]=z.strFromU8(b).replace(/^\uFEFF/,'')
}
function setRelease(c,meta){
 if(!meta)throw Error('Missing release '+c.name)
 c.dl=meta.release.slice(0,10)
 c.rar=meta.rarity
 if(meta.banStatus)c.lim=meta.banStatus==='Forbidden'?0:Number(meta.banStatus.slice(-1))
 c.ok=true
}
for(const [code,name,...rest] of names){
 const id=+code,row=sql.get(id)
 if(!row)throw Error('Missing DB '+id)
 let set=BigInt.asUintN(64,row.setcode),sets=[]
 for(;set;set>>=16n)if(set&65535n)sets.push(Number(set&65535n))
 let strs=Array.from({length:16},(_,i)=>row['str'+(i+1)]);while(strs.length&&!strs.at(-1))strs.pop()
 const base=row.name.replace(/\s*\([^)]*\)$/i,'')
 const norm=x=>x.toLowerCase().replace(/\W/g,'')
 const d=dl.find(x=>norm(x.name)===norm(base))
 const c={id,name,en:d?.name||base,alias:0,type:Number(row.type),atk:Number(row.atk),def:Number(row.def),lv:Number(row.level),race:Number(row.race),attr:Number(row.attribute),sets,strs,cid:-id,special:true,desc:rest.join(' ')}
 setRelease(c,d);loadLua(id)
 C[id]=c
}
C[511000011].cn='风筝机人 风筝机器人 风筝人 风筝机'
C[511000011].strs=['让这次直击的战斗伤害变为0']
C[511000029].next=0
C[511000029].lim=0
loadLua(88264978,'pre-errata');C[88264978].ok=true
setRelease(C[35103106],findEn('Evolzar Lars'))
// Normal BLS uses ID 10000100 in this engine and ID 5405695 in the original YGOPro client.
// Do not attach the text of an unrelated preview card using the same temporary identifier.
const soldier=C[10000100]
Object.assign(soldier,{name:'混沌战士（通常）',cn:'混沌战士 通常怪兽',desc:'通常怪兽，没有怪兽效果。',special:true,cid:-10000100,blue:false,group:false})
setRelease(soldier,dl.find(x=>x.name==='Black Luster Soldier'&&x.monsterType?.includes('Normal')))
for(const meta of dl){
 const c=C[cn[meta.gameId]?.id||+meta.konamiID]
 if(!c||!c.dl||c.special)continue
 if(meta.release.slice(0,10)<c.dl)c.dl=meta.release.slice(0,10)
}
let changes=0
const adjust=(id,mode,old,now)=>{
 const c=C[id],key='c'+id+'.lua',script=S[key]
 if(!c||!script||!script.includes('Duel.Damage(')||script.includes('dlproHalf'))throw Error('Bad damage mapping '+id)
 // Keep battle damage, LP costs, recovery and explicit copies of already-applied damage intact.
 const hits=[65430834,76004142,83555666].includes(id)?/Duel\.Damage\((?!1-tp,\s*val,)/g:/Duel\.Damage\(/g
 let changed=script.replace(hits,'dlproHalf(')
 if(changed===script)throw Error('No eligible damage '+id)
 S[key]='-- Modified for DLPRO Speed Duel (2026-12-21). Only effect damage for this card.\nlocal function dlproHalf(p,d,...)\n return Duel.Damage(p,math.floor(d/2),...)\nend\n'+changed
 c.burn='本卡的效果伤害按通用脚本数值的 1/2 结算。'
 if(c.special)c.burn='下方已按 DL 效果伤害数值显示。'
 if(old&&now){
   const nums=[...new Set((old.match(/\d{2,}/g)||[]).filter(n=>now.includes(String(n/2))))]
   if(nums.length===1){let a=+nums[0];c.burn='效果伤害按 '+a/2+' 结算，通用卡文为 '+a+'。涉及计数时按每份计算。'}
   if(mode==='fraction')c.burn='本卡发动的效果伤害已按通用卡文的 1/2 结算。'
 }
 if([102380,44405066,62279055,83555666].includes(id)){
   if(id===102380)c.desc=c.desc.replace('1000伤害','500伤害')
   if(id===44405066)c.desc=c.desc.replace('500伤害','250伤害')
   if(id===62279055)c.desc=c.desc.replace('攻击力数值的伤害','攻击力一半数值的伤害')
   if(id===83555666)c.desc=c.desc.replace('原本攻击力数值的伤害','原本攻击力一半数值的伤害')
   c.burn='下方已按 DL 效果伤害数值显示。'
 }
 changes++
}
for(const row of require('./damage-check.json')){
 if(['fraction','numeric'].includes(row.mode))adjust(row.id,row.mode,row.old,row.now)
}
for(const id of [100000290,100004001,100004002,100004003,100000544])adjust(id,'manual')
const catalog=Object.values(C).filter(c=>c.cid&&c.ok&&!c.hide)
console.log('DL',catalog.filter(c=>c.dl).length,'preview',catalog.filter(c=>c.preview&&!c.dl).length,'total',catalog.length,'adjusted',changes)
fs.writeFileSync('pool.json',JSON.stringify(C));fs.writeFileSync('scripts.json',JSON.stringify(S))

