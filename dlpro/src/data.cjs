const fs=require('fs'),z=require('fflate'),{DatabaseSync}=require('node:sqlite')
const db=new DatabaseSync('en.cdb'), cn=require('./cards.json'), tips=require('./notes.json')
const pages=Array.from({length:7},(_,i)=>require('./full'+(i+1)+'.json')).flat().filter(t=>!t.rush),released={},limits={},byname={},src={}
for(let t of pages){
 const id=cn[t.gameId]?.id||+t.konamiID
 if(!id)continue
 if(t.release&&t.release.slice(0,10)<='2026-12-21'){released[id]=t.release.slice(0,10);src[id]=t.rarity}
 if(t.banStatus)limits[id]=t.banStatus==='Forbidden'?0:Number(t.banStatus.slice(-1))
}
const scripts={}
let zip=z.unzipSync(fs.readFileSync('lua.zip'),{filter:x=>/^CardScripts-master\/(official\/c\d+\.lua|[^/]+\.lua)$/.test(x.name)})
for(let [n,b] of Object.entries(zip))scripts[n.split('/').pop()]=z.strFromU8(b).replace(/^\uFEFF/,'')
let q=db.prepare('SELECT * FROM datas JOIN texts USING(id)')
q.setReadBigInts(true)
let C={},shown=0,known=0
for(let row of q.iterate()){
 const {id,name}=row
 let n=Number(id),set=BigInt.asUintN(64,row.setcode),sets=[]
 for(;set;set>>=16n) if(set&65535n)sets.push(Number(set&65535n))
 let strs=Array.from({length:16},(_,i)=>row['str'+(i+1)]);while(strs.length&&!strs.at(-1))strs.pop()
 C[n]={id:n,en:name,name,alias:+String(row.alias),type:Number(row.type),atk:Number(row.atk),def:Number(row.def),lv:Number(row.level),race:Number(row.race),attr:Number(row.attribute),sets,strs,dl:released[n],lim:limits[n],rar:src[n]}
 byname[name]=n
}
for(let o of Object.values(cn)){
 let x=C[o.id]
 if(!x)continue
 const tip=tips.find(t=>t.id==o.cid)
 let t=(o.text?.desc||''),a=o.text?.pdesc||''
 x.name=tip?.name||o.cn_name||x.en
 x.cn=[...new Set([o.cn_name,o.sc_name,o.md_name,o.nwbbs_n].filter(n=>n&&n!==x.name))].join(' ')
 x.cid=o.cid
 x.blue=t.includes('青眼白龙')||t.includes('青眼白龍')||o.id==89631139
 x.group=t.includes('「青眼」')||t.includes('“青眼”')
 x.desc=tip?tip.effects.join('\n'):([a,t].filter(Boolean).join('\n'))
 if(tip && !(x.type&16))x.raw=[a,t].filter(Boolean).join('\n')
 x.tip=tip?.tip
 x.title=tip?.brief
 x.preview=!x.dl&&!!tip
 x.ok=!!scripts['c'+o.id+'.lua']||!!(x.type&16)||!!(x.type&64&&!(x.type&32))
 x.hide=!!(x.type&0x4000)
 if(!x.hide&&x.ok)known++
 if(!x.hide&&x.ok&&x.dl)shown++
}
const changes={'Lyrilusc - Assembled Nightingale':0,'Chain Close':0,Reprodocus:1,'Soul Servant':2,'Dark Magic Attack':2,'Mementotlan Dark Blade':2,'Mementotlan Ghattic':2,'Neo-Spacian Aqua Dolphin':2,'Elemental HERO Aqua Neos':2,'Elemental HERO Marine Neos':2,'Neo-Spacian Marine Dolphin':2,'Mementotlan Fusion':3,'Mirror Force':null,'Enemy Controller':null,'Aromaseraphy Jasmine':null}
for(let c of Object.values(C))if(Object.hasOwn(changes,c.en))c.next=changes[c.en]
console.log(shown,known,Object.keys(scripts).length)
console.log(tips.map(t=>{let c=C[cn[t.id].id];return [c?.name,c?.id,c?.dl||'test',c?.lim,c?.blue,c?.group,c?.ok].join(' ')}).join('\n'))
fs.writeFileSync('pool.json',JSON.stringify(C));fs.writeFileSync('scripts.json',JSON.stringify(scripts))
