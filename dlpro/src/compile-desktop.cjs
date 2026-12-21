// Zig 0.14.1, Windows x64. Microsoft WebView2 SDK 1.0.4402.50.
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process')
const local='./zig-x86_64-windows-0.14.1/zig.exe'
const zig=process.env.ZIG || (fs.existsSync(local)?local:'zig')
const probe=process.argv.includes('--probe')
const source=probe?'win/probe.cpp':'ygopro/gframe/gframe.cpp'
const out=probe?'dist/probe.exe':'desktop/DLPRO.exe'
fs.mkdirSync('desktop',{recursive:true})
if(!probe){require('./win/guids.cjs');require('./win/brand.cjs')}
const args=['c++','-target','x86_64-windows-gnu','-std=c++17','-fms-extensions','-fno-exceptions','-fno-rtti','-DNDEBUG','-DDLPRO_DESKTOP','-DUNICODE','-D_UNICODE','-Iwin','-Iwebview2/build/native/include','-Wno-ignored-attributes','-Wno-pragma-pack','-Wno-unknown-pragmas','-Oz','-s','-municode','-Wl,--subsystem,windows','-o',out,source,'-lshell32','-luser32','-lgdi32','-lshlwapi','-lole32','-loleaut32','-luuid']
if(!probe)args.push('win/dlpro.rc')
cp.execFileSync(zig,args,{stdio:'inherit',env:{...process.env,ZIG_GLOBAL_CACHE_DIR:path.resolve('.zig-cache'),ZIG_LOCAL_CACHE_DIR:path.resolve('.zig-cache-local')}})
if(!probe){
 fs.copyFileSync('webview2/build/native/x64/WebView2Loader.dll','desktop/WebView2Loader.dll')
 for(const f of ['LICENSE','NOTICE'])fs.copyFileSync('webview2/'+f+'.txt','desktop/WebView2-'+f+'.txt')
 fs.copyFileSync('../DLPRO.html','desktop/DLPRO.html')
}
console.log(out,fs.statSync(out).size)
