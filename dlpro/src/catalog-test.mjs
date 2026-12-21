import {C,S,core} from './cases.mjs'
import {createEngine} from './engine.mjs'
import {makeScript} from './skills.mjs'
import {writeFileSync} from 'node:fs'
let ids=Object.values(C).filter(x=>x.cid&&x.ok&&!x.hide).map(x=>x.id)
let errors={},n=0
const check=(a)=>{
 let o={main:[a,Array(10).fill(89631139)],ex:[[],[]],skills:['none','none'],lp:[4000,4000],seed:45678}
 const g=createEngine(core,C,S,o,makeScript)
 let err=g.ui.errs.slice()
 g.close()
 if(err.length){
  if(a.length===1)errors[a[0]]={name:C[a[0]].name,err:err.map(s=>s.slice(0,120))}
  else for(const id of a)check([id])
 }
}
for(let i=0;i<ids.length;i+=36){check(ids.slice(i,i+36));n+=ids.slice(i,i+36).length}
writeFileSync('catalog-report.json',JSON.stringify(errors,null,2))
console.log(n,'scripts initialized, issues',Object.keys(errors).length,'DL',Object.keys(errors).filter(k=>C[k].dl).length,Object.keys(errors).slice(0,12))
