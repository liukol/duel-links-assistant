// Local card images. Reads only numeric card IDs, never executes files in a YPK.
// ZIP central directory is read in isolation. Large archives do not have to fit in memory.
import {inflateSync} from 'fflate'
const maxImage = 12*1024*1024
const getSlice = async(f,offset,size)=>new DataView(await f.slice(offset,offset+size).arrayBuffer())
const u16=(d,p)=>d.getUint16(p,true),u32=(d,p)=>d.getUint32(p,true)
export function fileInfo(name){
  name=name.replaceAll('\\','/')
  if(/(^|\/)(field|cover|sleeve|back|textures|__MACOSX)(\/|$)/i.test(name))return
  const hit=name.match(/(?:^|\/)(\d{1,9})\.(jpg|jpeg|webp|png|avif)$/i)
  if(!hit||!+hit[1])return
  const ext=hit[2].toLowerCase()
  return {id:+hit[1],mime:'image/'+(ext==='jpg'?'jpeg':ext),priority:/\/(?:thumbnail|thumb|small)\//i.test('/'+name)?0:/\/pics\//i.test('/'+name)?2:1}
}
export async function indexZip(file,accept){
  const n=Math.min(file.size,65557),tail=await getSlice(file,file.size-n,n)
  let j=n-22
  while(j>=0&&u32(tail,j)!==0x06054b50)j--
  if(j<0)throw Error('未找到 ZIP 目录，请先解压后选择图片文件夹')
  let entries=u16(tail,j+10),length=u32(tail,j+12),offset=u32(tail,j+16)
  if(entries===65535||offset===0xffffffff||length===0xffffffff){
    if(j<20||u32(tail,j-20)!==0x07064b50)throw Error('请先解压分卷包')
    const header=await getSlice(file,Number(tail.getBigUint64(j-12,true)),56)
    if(u32(header,0)!==0x06064b50)throw Error('ZIP64 目录损坏')
    entries=Number(header.getBigUint64(32,true))
    length=Number(header.getBigUint64(40,true))
    offset=Number(header.getBigUint64(48,true))
  }
  if(entries>250000||length>64*1024*1024||offset+length>file.size)throw Error('压缩目录异常或太大，请先解压')
  const dir=await getSlice(file,offset,length),decoder=new TextDecoder()
  let encrypted=false
  for(let i=0,idx=0;i<entries;i++){
    if(idx+46>length||u32(dir,idx)!==0x02014b50)throw Error('ZIP 索引不完整，请先解压')
    const flags=u16(dir,idx+8),method=u16(dir,idx+10),nameLen=u16(dir,idx+28),extra=u16(dir,idx+30),comment=u16(dir,idx+32)
    let packed=u32(dir,idx+20),size=u32(dir,idx+24),off=u32(dir,idx+42)
    const inf=fileInfo(decoder.decode(new Uint8Array(dir.buffer,idx+46,nameLen)))
    const start=idx+46+nameLen;idx=start+extra+comment
    if(!inf)continue
    if(flags&1){encrypted=true;continue}
    if(size===4294967295||packed===4294967295||off===4294967295){
      for(let a=start;a+4<=start+extra;){
        let id=u16(dir,a),l=u16(dir,a+2)
        if(id===1){let p=a+4;const read64=()=>{if(p+8>a+4+l)throw Error('ZIP64 目录错误');let x=Number(dir.getBigUint64(p,true));p+=8;return x}
          if(size===4294967295)size=read64()
          if(packed===4294967295)packed=read64()
          if(off===4294967295)off=read64()
          break
        }
        a+=l+4
      }
    }
    if(![0,8].includes(method)||packed>maxImage||size>maxImage||size<15||off+packed>offset)continue
    inf.read=async()=>{
      const head=await getSlice(file,off,30)
      if(u32(head,0)!==0x04034b50)throw Error('ZIP 数据损坏')
      const pos=off+30+u16(head,26)+u16(head,28)
      if(pos+packed>offset)throw Error('不合法的图像位置')
      const slice=file.slice(pos,pos+packed,inf.mime)
      if(!method&&packed===size)return slice
      if(!method)throw Error('ZIP 长度异常')
      const data=inflateSync(new Uint8Array(await slice.arrayBuffer()),{out:new Uint8Array(size)})
      if(data.length!==size)throw Error('解压长度错误')
      return new Blob([data],{type:inf.mime})
    }
    accept(inf)
  }
  return {encrypted}
}
function asPromise(req){
 return new Promise((resolve,reject)=>{req.onerror=()=>reject(req.error);req.onsuccess=()=>resolve(req.result)})
}
export async function imageStore(cards){
 const ids=new Set(),urls=new Map(),inflight=new Map(),temporary=new Map()
 let db=null
 try{
  let req=indexedDB.open('DLPRO.pics.v1',1)
  req.onupgradeneeded=()=>{if(!req.result.objectStoreNames.contains('pics'))req.result.createObjectStore('pics')}
  db=await asPromise(req)
  const keys=await asPromise(db.transaction('pics').objectStore('pics').getAllKeys())
  for(const id of keys) ids.add(id)
  db.onversionchange=()=>{db.close();db=null}
 }catch(e){db=null}
 function invalidate(id){const u=urls.get(id);if(u)URL.revokeObjectURL(u);urls.delete(id)}
 async function get(id){
  if(!ids.has(id))return
  if(urls.has(id)){const u=urls.get(id);urls.delete(id);urls.set(id,u);return u}
  if(inflight.has(id))return inflight.get(id)
  const run=(async()=>{
    let f=temporary.get(id)
    if(!f&&db)f=await asPromise(db.transaction('pics').objectStore('pics').get(id))
    if(f&&ids.has(id)){
      const u=URL.createObjectURL(f);urls.set(id,u)
      if(urls.size>400)invalidate(urls.keys().next().value)
      return u
    }
  })()
  inflight.set(id,run)
  try{return await run}finally{inflight.delete(id)}
 }
 function write(entries,clear=false){
  if(!db){if(clear)temporary.clear();for(const [id,f] of entries)temporary.set(id,f);return Promise.resolve()}
  return new Promise((ok,no)=>{
   const tx=db.transaction('pics','readwrite')
   tx.oncomplete=ok;tx.onabort=()=>no(tx.error||Error('写入中断'))
   const os=tx.objectStore('pics')
   if(clear)os.clear()
   for(const [id,f] of entries)os.put(f,id)
  })
 }
 async function clear(){await write([],true);for(const id of urls.keys())invalidate(id);ids.clear()}
 async function add(files,update=()=>{},cancelled=()=>false,override=0){
   const picked=new Map()
   const accept=f=>{
     let k=f.id
     if(!cards[k]?.cid&&cards[cards[k]?.alias]?.cid){k=cards[k].alias;f.priority-=3}
     if(!cards[k]?.cid)return
     if(!picked.has(k)||picked.get(k).priority<f.priority)picked.set(k,f)
   }
   for(const file of files){
    if(cancelled())break
    if(/\.(zip|ypk)$/i.test(file.name)&&!override){
     let {encrypted}=await indexZip(file,accept)
     if(encrypted&&!picked.size)throw Error('图包已加密，请先解压后选择文件夹')
    }else{
     const f=fileInfo(override?override+'.'+file.name.split('.').at(-1):file.webkitRelativePath||file.name)
     if(!f||file.size>maxImage||file.size<15)continue
     f.read=async()=>file.slice(0,file.size,f.mime)
     accept(f)
    }
   }
   if(!picked.size&&!cancelled())throw Error('没有匹配到卡图。请选用卡片密码命名的 JPG、PNG、WebP 或 AVIF 图片。')
   let items=[...picked],done=0,fail=0
   if(!db&&items.length>300)throw Error('浏览器未开放本机存储，单次只可临时载入 300 张图片')
   update(0,items.length)
   for(let start=0;start<items.length;start+=16){
    if(cancelled())break
    const rows=(await Promise.all(items.slice(start,start+16).map(async([id,f])=>{
      try{
       const blob=await f.read()
       const head=await getSlice(blob,0,16),sig=u32(head,0)
       if(u16(head,0)!==0xd8ff&&sig!==0x474e5089&&!(sig===0x46464952&&u32(head,8)===0x50424557)&&u32(head,4)!==0x70797466)throw Error('文件格式无效')
       if(override||items.length<40){const im=await createImageBitmap(blob);im.close()}
       return [id,blob]
      }catch(e){fail++;return null}
    }))).filter(Boolean)
    try{if(rows.length)await write(rows)}
    catch(e){throw Error('图片存储失败，已写入 '+done+' 张。请检查浏览器可用空间。')}
    for(const [id] of rows){invalidate(id);ids.add(id)}
    done+=rows.length;update(done+fail,items.length)
    if(start%128===0)await new Promise(r=>setTimeout(r,0))
   }
   if(!done&&fail)throw Error('没有可读取的有效图片')
   return {done,fail}
 }
 return {ids,get,add,clear,get persistent(){return !!db}}
}

