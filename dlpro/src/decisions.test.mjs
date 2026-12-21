import assert from 'node:assert/strict'
import {decisionModel,menuGroups,isDraftValid,sumPossible,locationKey} from './decisions.mjs'
const hand=(sequence,controller=0)=>({location:2,controller,sequence,code:111})
const cards=[hand(0),hand(1),hand(1,1)]
const choices=cards.map((source,index)=>({source,r:{index}}))
let d=decisionModel('SELECT_CARD',{selects:cards,min:1,max:1},choices)
assert.equal(d.single,true)
assert.equal(isDraftValid(d,null),false)
assert.equal(isDraftValid(d,1),true)
assert.equal(new Set(d.entries.map(x=>locationKey(x.card))).size,3)
assert.equal(decisionModel('SELECT_CARD',{selects:cards,min:1,max:1},choices,null,true),null)
d=decisionModel('SELECT_UNSELECT_CARD',{select_cards:[cards[0]],unselect_cards:cards.slice(1)},choices)
assert.deepEqual(d.undo.map(x=>x.index),[1,2])
assert.equal(isDraftValid(d,1),false)
assert.equal(isDraftValid(d,0),true)
d=decisionModel('SELECT_CHAIN',{forced:true},choices)
assert.equal(d.chain,true);assert.equal(d.entries.length,3)
const pileChoices=[{source:{...cards[0],location:64},r:{action:1}},{source:{...cards[1],location:64},r:{action:5}},{source:cards[2],r:{action:5}}]
assert.deepEqual([...menuGroups('SELECT_IDLECMD',pileChoices,0,64)],[[1,'特殊召唤'],[5,'发动效果']])
assert.equal(decisionModel('SELECT_IDLECMD',{},pileChoices),null)
d=decisionModel('SELECT_IDLECMD',{},pileChoices,{p:0,l:64,action:5})
assert.equal(d.entries.length,1);assert.equal(d.entries[0].index,1)
const sum={selects_must:[{amount:1}],selects:[{amount:4+(8<<16)},{amount:3}],amount:9}
assert.equal(sumPossible(sum,[0]),true)
assert.equal(sumPossible(sum,[1]),false)
assert.equal(sumPossible(sum,[0,1]),false)
assert.equal(sumPossible({...sum,select_max:1},[0]),true)
assert.equal(sumPossible({...sum,select_max:1,amount:4},[0,1]),false)
console.log('OK · exact response index / mandatory chains / pile filter / fixed + alternate material values')

