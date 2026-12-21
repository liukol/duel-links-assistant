const cp=require('node:child_process'),fs=require('node:fs'),assert=require('node:assert/strict')
const tests=['gframe.test.mjs','duel-rules.test.mjs','odds.test.mjs','decisions.test.mjs','catalog-test.mjs']
if(!process.argv.includes('--core'))tests.push('editor-test.cjs','image-test.cjs','custom-test.cjs','mobile-test.cjs','table-test.cjs','battle-test.cjs','combo-test.cjs','touch-test.cjs','gestures-test.cjs','both-test.cjs','decisions-test.cjs','link-test.cjs','targets-test.cjs')
for(const name of tests){

 console.log('CHECK '+name)
 const out=cp.execFileSync(process.execPath,[name],{encoding:'utf8',maxBuffer:1024*1024})
 if(name==='catalog-test.mjs')assert.deepEqual(JSON.parse(fs.readFileSync('catalog-report.json')), {})
 console.log(out.trim().split('\n').filter(t=>t.startsWith('OK')||t.includes('PASSED')).slice(-2).join(' / ')||out.trim().split('\n').at(-1).slice(0,150))
}
console.log('ALL CHECKS OK')
