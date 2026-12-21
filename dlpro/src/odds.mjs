// Exact combinations for a 20–30 card DL deck. Repeated copies are physical cards.
export function choose(n,k){
 if(!Number.isInteger(n)||!Number.isInteger(k)||n<0||k<0||k>n)return 0
 k=Math.min(k,n-k)
 let x=1
 for(let i=1;i<=k;i++)x=x*(n-k+i)/i
 return Math.round(x)
}
export function opening(pool,a,b,count){
 // Four disjoint bins, so an overlap between A and B is counted only once.
 const bins=[[],[],[],[]]
 for(let id of pool)bins[(a.has(id)?1:0)+(b.has(id)?2:0)].push(id)
 const n=bins.map(x=>x.length),total=choose(pool.length,count),atLeastA=total-choose(n[0]+n[2],count)
 const atLeastB=total-choose(n[0]+n[1],count),both=atLeastA+atLeastB-total+choose(n[0],count)
 const nA=n[1]+n[3]
 const distribution=Array.from({length:count+1},(_,i)=>choose(nA,i)*choose(pool.length-nA,count-i))
 return {total,atLeastA,atLeastB,both,distribution,nA,nB:n[2]+n[3],overlap:n[3]}
}
// Reservoir sampling over physical-card combinations. Never loop forever on rare hands.
export function drawMatching(pool,a,b,n,rng=Math.random){
 let count=0,result=null,hand=[]
 const rec=(start,mask)=>{
  if(hand.length===n){
    if(mask===3&&rng()*++count<1)result=hand.slice()
    return
  }
  for(let i=start;i<=pool.length-(n-hand.length);i++){
    const id=pool[i];hand.push(id)
    rec(i+1,mask|(a.has(id)?1:0)|(b.has(id)?2:0))
    hand.pop()
  }
 }
 rec(0,(a.size?0:1)|(b.size?0:2))
 if(result)for(let i=result.length-1;i>0;i--){let j=Math.floor(rng()*(i+1));[result[i],result[j]]=[result[j],result[i]]}
 return result
}
