const {DatabaseSync}=require('node:sqlite'),db=new DatabaseSync('en.cdb'),cn=require('./cards.json'),C=require('./pool.json'),S=require('./scripts.json')
const dl=Array.from({length:7},(_,i)=>require('./full'+(i+1)+'.json')).flat(),rows={}
for(let x of dl){
 if(x.rush||!x.release||x.release.slice(0,10)>'2026-12-21')continue
 let id=cn[x.gameId]?.id||+x.konamiID
 if(!C[id])continue
 if(!rows[id]||x.release<rows[id].release)rows[id]=x
}
let lines=[],opp={},modes={}
const nrm=s=>s.replace(/[^a-z0-9]/ig,'').toLowerCase()
for(let [id,x] of Object.entries(rows)){
 const lua=S['c'+id+'.lua'];if(!lua?.includes('Duel.Damage('))continue
 const official=db.prepare('select desc from texts where id=?').get(+id).desc,dl=x.description||''
 if(x.release.slice(0,10)<'2020-09-29'&&+id!==102380)continue
 const hits=lua.split('\n').filter(x=>/Duel\.Damage\(/.test(x))
 const damages=s=>s.split(/[.;\n]/).filter(t=>/damage/i.test(t)&&(!/battle damage/i.test(t)||/inflict.+damage/.test(t))).join(' ')
 const old=damages(official),now=damages(dl)
 const mode= nrm(old)===nrm(now)?'same':/half|quarter|fourth|one quarter|1\/2|divided by/i.test(now)?'fraction':(old.match(/\d{2,}/g)||[]).some(n=>now.includes(n/2))?'numeric':'other'
 modes[mode]=(modes[mode]||0)+1
 lines.push({id:+id,name:x.name,release:x.release.slice(0,10),mode,old,now,hits})
 for(let h of hits){let who=h.match(/Damage\((.*?),/)?.[1]||'?';opp[who]=(opp[who]||0)+1}
}
require('fs').writeFileSync('damage-check.json',JSON.stringify(lines,null,2))
console.log(lines.length,opp,modes)
for(let x of lines.filter(x=>x.mode==='same'||x.mode==='other').slice(0,18))console.log(x.name,x.now.slice(-85),x.hits[0].trim().slice(0,55))
