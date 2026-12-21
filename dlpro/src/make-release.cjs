// Build from explicit launch files and source files only. Never read user profiles, deck/ or pics/.
const fs=require('node:fs'),{zipSync,unzipSync}=require('fflate'),assert=require('node:assert/strict'),crypto=require('node:crypto')
const read=f=>fs.readFileSync(f)
const bytes=s=>Buffer.from(s,'utf8')
const keys=s=>s.trim().split(/\s+/)
const src={},win={},put=(map,name,value)=>{if(!value.length||/(^|\/)\.{1,2}\//.test(name)||name.includes('\\'))throw Error(name);map[name]=[value,{level:6,mtime:new Date(2026,11,21,12)}]}
const copy=(map,name,file=name)=>put(map,name,read(file))
const walk=(folder)=>{
 for(const item of fs.readdirSync(folder,{withFileTypes:true})){
  if(['.git','.github','node_modules','.zig-cache','.zig-cache-local','llvm-strip','llvm-objcopy','_site'].includes(item.name))continue
  const f=folder+'/'+item.name
  if(item.isDirectory()){walk(f);continue}
  if(!item.isFile()||/\.(png|jpg|jpeg|mp3|mp4|gif|bmp|webp|exe|zip|pdb|log|ico)$/i.test(item.name))continue
  if(fs.statSync(f).size)copy(src,f)
 }
}
fs.copyFileSync('../DLPRO.html','desktop/DLPRO.html')
const doc=read('desktop/DLPRO.html').toString(),art=JSON.parse(read('assets/previews.json'))
assert.equal(Object.keys(art).length,0)
assert(!/示范|白爹示范|到终点|跳到对方交遮蒙者前/.test(doc))
assert.equal((doc.match(/data:image\//g)||[]).length,0)
for(const [kind,uri] of Object.values(art)){assert.equal(kind,'user');assert(doc.includes(uri))}
assert(!/原创示意图|illustrations\.png|data-origin=ill/.test(doc))
for(const f of keys('DLPRO.exe DLPRO.html WebView2Loader.dll WebView2-LICENSE.txt WebView2-NOTICE.txt'))copy(win,f,'desktop/'+f)
const txt=s=>bytes('\ufeff'+s.replace(/\r?\n/g,'\r\n'))
put(win,'先读我.txt',txt(read('使用说明.txt').toString()))
put(win,'pics/卡图放在这里.txt',txt('把你自己的数字卡号图片放在这个目录，例如 89631139.jpg 。支持 JPG、JPEG、PNG、WebP、AVIF。重启 DLPRO.exe 后生效。也可以在工具右上角「卡图」中导入文件夹、ZIP 或 YPK。'))
const decks=JSON.parse(read('templates.json'))
assert.deepEqual(decks.map(d=>d.main.length),[26,24,22])
for(const d of decks)put(win,'deck/'+d.name.replace(' · ','-')+'.ydk',bytes(['#created by DLPRO','#main',...d.main,'#extra',...d.ex,'!side',''].join('\r\n')))
put(win,'示例卡组含技能.json',bytes(JSON.stringify({decks},null,2)))
const notices={'YGOPro-GPLv2.txt':'ygopro/LICENSE','ProjectIgnis-AGPLv3.txt':'libs/COPYING','EDOPro-Core.txt':'engine-src/cpp/ygo/LICENSE','ocgcore-wasm-MIT.txt':'node_modules/ocgcore-wasm/LICENSE.md','fflate-MIT.txt':'node_modules/fflate/LICENSE','esbuild-MIT.txt':'node_modules/esbuild/LICENSE.md'}
for(const [n,f] of Object.entries(notices))copy(win,'LICENSES/'+n,f)
let lua=read('engine-src/cpp/ygo/lua/src/lua.h').toString()
put(win,'LICENSES/Lua.txt',bytes(lua.slice(lua.lastIndexOf('* Copyright (C) 1994-'),lua.lastIndexOf('#endif'))))
for(const f of keys(`app.mjs app.css field.css pictures.css table.css controls.css decisions.css decisions.mjs index.html skills.mjs skill-additions.mjs odds.mjs
 pictures.mjs image-packs.mjs engine.mjs gframe.mjs templates.json
 assets/previews.json libs/COPYING libs/README.md dist/gframe.wasm pool.json scripts.json notes.json data.cjs adapt-dl.cjs
 damage-scan.cjs dl-unique.tsv compile-desktop.cjs compile-ygopro.cjs webview-sdk.cjs package.json package-lock.json build.cjs
 make-patch.cjs make-release.cjs DLPRO.patch README.md 使用说明.txt
 ygopro/LICENSE ygopro/README.md ygopro/.gitmodules ygopro/premake5.lua
 decisions.test.mjs decisions-test.cjs link-test.cjs targets-test.cjs cases.mjs gframe.test.mjs duel-rules.test.mjs catalog-test.mjs testlib.cjs board-test-lib.cjs table-test.cjs battle-test.cjs combo-test.cjs touch-test.cjs gestures-test.cjs both-test.cjs
 online.cjs image-test.cjs editor-test.cjs custom-test.cjs mobile-test.cjs board-views.cjs test-all.cjs`))copy(src,f)
for(const f of keys('odds.test.mjs audit.mjs'))if(fs.existsSync(f))copy(src,f)
for(const f of keys('ygopro/gframe ygopro/ocgcore ygopro/premake win webview2 engine-src'))walk(f)
const release=(entries,base,file)=>{
 const files={}
 for(const [name,buf] of Object.entries(entries))files[base+name]=buf
 if(entries===src)files['DLPRO-source/README.md']=src['README.md']
 const data=zipSync(files)
 const replay=unzipSync(data)
 assert.deepEqual(Object.keys(replay).sort(),Object.keys(files).sort())
 for(const [name,v] of Object.entries(replay))assert(files[name][0].equals(v),name+' integrity')
 const hash=crypto.createHash('sha256').update(data).digest('hex')
 console.log(file, data.length,'bytes',Object.keys(files).length,'files',hash)
 fs.writeFileSync('../'+file,data)
}
release(win,'DLPRO/','DLPRO-Windows-x64.zip')
release(src,'DLPRO-source/src/','DLPRO-source.zip')
