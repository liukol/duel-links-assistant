// Run in a checkout of the fork that has the upstream Git history.
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process')
const git=(...args)=>cp.execFileSync('git',['-C','ygopro','-c','core.autocrlf=false',...args],{encoding:'utf8',maxBuffer:10000000})
const base='095d928e80f571ee40cc8867814062c662c2ac6c'
const changed=['deck_con.cpp','deck_con.h','deck_manager.cpp','deck_manager.h','data_manager.cpp','data_manager.h','gframe.cpp']
const additions=['dlpro.cpp','dlpro_windows.inc']
let patch=git('diff','--no-ext-diff','--ignore-space-at-eol',base,'--',...changed.map(f=>'gframe/'+f)).replaceAll('\r\n','\n')
for(const f of additions){
 const target='gframe/'+f
 const lines=fs.readFileSync('ygopro/'+target,'utf8').replaceAll('\r\n','\n').trimEnd().split('\n')
 patch+='diff --git a/'+target+' b/'+target+'\nnew file mode 100644\n--- /dev/null\n+++ b/'+target+'\n@@ -0,0 +1,'+lines.length+' @@\n'+lines.map(x=>'+'+x).join('\n')+'\n'
}
fs.writeFileSync('DLPRO.patch',patch)
const dest=fs.mkdtempSync(path.join(process.cwd(),'check-base-'))
fs.mkdirSync(dest+'/gframe')
for(const f of changed)fs.writeFileSync(dest+'/gframe/'+f,git('show',base+':gframe/'+f))
for(const flag of [['--check'],[]])cp.execFileSync('git',['apply',...flag,path.resolve('DLPRO.patch')],{cwd:dest,stdio:'inherit'})
const text=f=>fs.readFileSync(f,'utf8').replace(/\r\n/g,'\n').trimEnd()
for(const f of [...changed,...additions])if(text(dest+'/gframe/'+f)!==text('ygopro/gframe/'+f))throw Error('patch mismatch for '+f)
console.log('Patch applies cleanly and reproduces '+(changed.length+additions.length)+' files.',patch.length)

