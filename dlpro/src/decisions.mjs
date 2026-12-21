// A visible option is a specific script response, not a card ID. Two copies
// and even two effects on the same physical card must remain separate.
export const cardRequests=['SELECT_CARD','SELECT_TRIBUTE','SELECT_SUM','SELECT_UNSELECT_CARD','SORT_CARD','SORT_CHAIN']
export const locationKey=a=>[a.controller,a.location,a.sequence].join(':')
export const materials={511:'融合',512:'同调',513:'超量',533:'连接'}

export function decisionModel(k,m,choices,pile,attack=false){
 if(!m||attack)return null
 const cmd=(c,i)=>({card:c.source,index:i,op:'chooseOne',sub:c.sub})
 const available=choices.map(cmd).filter(x=>x.card&&!choices[x.index].off)
 const simple={single:true,undo:[],fixed:[],count:1}
 if(k==='SELECT_IDLECMD'||k==='SELECT_BATTLECMD'){
  if(!pile)return null
  const entries=available.filter(x=>x.card.controller===pile.p&&x.card.location===pile.l&&choices[x.index].r.action===pile.action)
  return entries.length?{...simple,entries,pile}:null
 }
 if(k==='SELECT_CHAIN')return {...simple,entries:available,chain:true}
 if(k==='SELECT_UNSELECT_CARD'){
  // Only select_cards are legal *new* choices. The core gives the exact
  // response indices for reverting committed picks in unselect_cards.
  return {...simple,entries:available.slice(0,m.select_cards.length),undo:available.slice(m.select_cards.length),sequential:true}
 }
 if(!cardRequests.includes(k))return null
 const set=m.selects||m.cards||[]
 const single=k!=='SELECT_SUM'&&!k.startsWith('SORT_')&&(m.max||set.length)===1
 return {...simple,single,entries:single?available:set.map((card,index)=>({card,index,op:'multi'})),
  fixed:m.selects_must||[],min:m.select_max?0:m.min??set.length,count:m.select_max?set.length:m.max||set.length,sort:k.startsWith('SORT_')}
}

export function isMarked(x,picking,selected){
 return x.op==='multi'?selected.includes(x.index):picking===x.index
}
export function isDraftValid(model,picking){
 return model?.single&&picking!==null&&model.entries.some(e=>e.index===picking)
}
// The engine may permit one of two contributions for a tuner or tribute.
// Mirror those alternatives when checking an exact SELECT_SUM prompt.
// The core still has the final say on any selection.
export function sumPossible(m,indices){
 const cards=m.selects_must.concat(indices.map(i=>m.selects[i]))
 if(m.select_max){
  const lo=cards.map(c=>Math.min(c.amount&65535,(c.amount>>>16)||Infinity))
  const hi=cards.map(c=>Math.max(c.amount&65535,c.amount>>>16))
  return hi.reduce((a,b)=>a+b,0)>=m.amount&&lo.reduce((a,b)=>a+b,0)-Math.min(...lo)<m.amount
 }
 let sums=new Set([0])
 for(const c of cards){
  const next=new Set(),lo=c.amount&65535,hi=c.amount>>>16
  for(const x of sums){
   if(x+lo<=m.amount)next.add(x+lo)
   if(hi&&x+hi<=m.amount)next.add(x+hi)
  }
  sums=next
 }
 return cards.length>0&&m.amount>0&&sums.has(m.amount)
}
export function menuGroups(k,choices,p,l){
 const out=new Map()
 for(const c of choices){
  const s=c.source
  if(!s||s.controller!==p||s.location!==l||c.off)continue
  const summon=k==='SELECT_IDLECMD'&&c.r.action===1
  const effect=k==='SELECT_IDLECMD'&&c.r.action===5||k==='SELECT_BATTLECMD'&&c.r.action===0
  const label=summon?'特殊召唤':effect?'发动效果':c.title.split(' · ')[0]
  out.set(c.r.action,label)
 }
 return out
}

