// Requires Zig 0.14.1; pass its executable path as argument, or use zig from PATH.
const fs = require('node:fs'), {execFileSync} = require('node:child_process')
const local='./zig-x86_64-windows-0.14.1/zig.exe'
const zig = process.argv[2] || (fs.existsSync(local)?local:'zig')
if (!fs.existsSync("dist")) fs.mkdirSync("dist")
const sources = ['deck_manager','deck_con','data_manager','dlpro'].map(f=>'ygopro/gframe/'+f+'.cpp')
execFileSync(zig,['c++','-target','wasm32-wasi','-mexec-model=reactor','-std=c++17','-DDLPRO_PORTABLE','-Oz','-fno-exceptions','-fno-rtti','-DNDEBUG','-Wl,--strip-all','-o','dist/gframe.wasm',...sources],
 {stdio:'inherit',env:{...process.env,ZIG_GLOBAL_CACHE_DIR:require('node:path').resolve('.zig-cache'),ZIG_LOCAL_CACHE_DIR:require('node:path').resolve('.zig-cache-local')}})
let mod=new WebAssembly.Module(fs.readFileSync('dist/gframe.wasm'))
console.log(WebAssembly.Module.imports(mod),WebAssembly.Module.exports(mod).map(x=>x.name))

