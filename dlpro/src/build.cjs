const fs=require('fs'),z=require('zlib'),es=require('esbuild')
const read=p=>fs.readFileSync(p,'utf8')
async function build(){
const out=await es.build({entryPoints:['app.mjs'],format:'iife',bundle:true,platform:'browser',target:'es2022',external:['node:module','node:fs','node:fs/promises','node:url','node:path','module'],define:{'import.meta.url':'location.href'},minify:true,write:false,legalComments:'inline'})
let html=read('index.html').replace('/*STYLE*/',()=>read('app.css')+read('field.css')+read('pictures.css')+read('table.css')+read('controls.css')+read('decisions.css')).replace('/*GFRAME*/',()=>fs.readFileSync('dist/gframe.wasm').toString('base64')).replace('/*PACK*/',()=>fs.readFileSync('pack.gz').toString('base64')).replace('/*JS*/',()=>out.outputFiles[0].text.replaceAll(/<\/script/gi,'<\\/script'))
fs.writeFileSync('../DLPRO.html',html)
console.log('offline',html.length)
}
if(!fs.existsSync('pack.gz')||process.argv.includes('--pack')){
let c=JSON.parse(read('pool.json'))
for(let x of Object.values(c)){
 if(!x.cid||x.hide){delete x.desc;delete x.cn}
 if(x.type&16&&!(x.type&0x1000000))x.desc='通常怪兽，没有怪兽效果。'
}
const data={c,s:JSON.parse(read('scripts.json')),license:read('libs/COPYING'),wasmLicense:read('node_modules/ocgcore-wasm/LICENSE.md')}
fs.writeFileSync('pack.gz',z.gzipSync(JSON.stringify(data),{level:6}))
}
if(!process.argv.includes('--onlypack'))build().catch(e=>{console.error(e);process.exit(1)})

