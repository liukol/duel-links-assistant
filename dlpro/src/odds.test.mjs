import {choose,opening,drawMatching} from './odds.mjs'
import assert from 'node:assert/strict'
assert.equal(choose(30,5),142506)
for(const n of [4,5]){
 const pool=[1,1,1,2,2,3,3,4,5,6,7,8,9,10,11,12,13,14,15,16]
 for(const [A,B] of [[[1,2],[1,3]],[[1,2],[1,2]],[[1],[5]],[[16],[]],[[],[]],[[1],[88]]]){
  const a=new Set(A),b=new Set(B),o=opening(pool,a,b,n)
  let count=0,na=0,nb=0,both=0,dist=Array(n+1).fill(0)
  const loop=(i,k,x,y)=>{
   if(!k){count++;dist[x]++;if(x)na++;if(y)nb++;if(x&&y)both++;return}
   for(let l=i;l<=pool.length-k;l++)loop(l+1,k-1,x+Number(a.has(pool[l])),y+Number(b.has(pool[l])))
  }
  loop(0,n,0,0)
  assert.deepEqual([o.total,o.atLeastA,o.atLeastB,o.both,o.distribution],[count,na,nb,both,dist])
  const hand=drawMatching(pool,a,b,n,()=>0.5)
  if(B.includes(88))assert.equal(hand,null)
  else{
   assert.equal(hand.length,n)
   if(a.size)assert(hand.some(x=>a.has(x)))
   if(b.size)assert(hand.some(x=>b.has(x)))
   for(const i of hand)assert(hand.filter(c=>i===c).length<=pool.filter(c=>i===c).length)
  }
 }
}
console.log('OK · exact opening odds confirmed by brute-force enumeration, overlaps / empty groups / impossible hand')
