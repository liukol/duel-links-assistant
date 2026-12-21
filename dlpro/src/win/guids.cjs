// Derive MinGW's GUID traits from the Microsoft WebView2 declarations.
const fs=require('fs')
const r=fs.readFileSync('webview2/build/native/include/WebView2.h','utf8')
let file='// Derived from WebView2.h, for MinGW builds.\n#ifdef __MINGW32__\n'
for(const m of r.matchAll(/MIDL_INTERFACE\("([\da-f-]+)"\)\s+(\w+Handler)\s*:\s*public\s+IUnknown/gi)){
 const [a,b,c,d,e]=m[1].split('-')
 const numbers=[a,b,c,...(d+e).match(/../g)]
 file+='__CRT_UUID_DECL('+m[2]+','+numbers.map(s=>'0x'+s).join(',')+')\n'
}
file+='#endif\n'
fs.writeFileSync('win/WebView2Uuid.h',file)
