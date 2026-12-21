// Optional Windows build dependency, deliberately omitted from the repository.
// Use the official NuGet package. No installer is launched.
const fs=require('node:fs')
const path=require('node:path')
const crypto=require('node:crypto')
const {unzipSync}=require('fflate')
const version='1.0.4402.50'
const url='https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/'+version+'/microsoft.web.webview2.'+version+'.nupkg'
const digest='ce932a5fc2e49a050839434eec3d31f8ff0b7cb8e2ffcc79cb541b256f4b1f2b'
const files=['LICENSE.txt','NOTICE.txt','build/native/include/WebView2.h','build/native/x64/WebView2Loader.dll']
async function main(){
 let pkg
 if(process.argv[2])pkg=fs.readFileSync(process.argv[2])
 else{
  for(let attempt=0;attempt<2;attempt++){
   try{
    const res=await fetch(url,{signal:AbortSignal.timeout(240000)})
    if(!res.ok)throw Error('NuGet HTTP '+res.status)
    pkg=Buffer.from(await res.arrayBuffer())
    break
   }catch(err){
    if(attempt)throw Error(err.message+'。也可下载 '+url+' 后运行 node webview-sdk.cjs 文件路径')
    console.warn('正在重试 WebView2 SDK 下载')
   }
  }
 }
 if(crypto.createHash('sha256').update(pkg).digest('hex')!==digest)throw Error('WebView2 SDK checksum mismatch')
 const parts=unzipSync(pkg,{filter:e=>files.includes(e.name)})
 for(const name of files){
  if(!parts[name])throw Error('Missing '+name)
  const output=path.join(__dirname,'webview2',name)
  fs.mkdirSync(path.dirname(output),{recursive:true})
  fs.writeFileSync(output,parts[name])
 }
 console.log('OK · Microsoft.Web.WebView2 '+version+' · Windows x64')
}
main().catch(err=>{console.error(err.message);process.exitCode=1})

