import {imageStore} from './image-packs.mjs'
import previews from './assets/previews.json'
const valid=['ygopro','sc','jp','en','offline']
const onlineKey='DLPRO.card-ref.v1'
const localFolder=window.DLPRO_DESKTOP?.pics||{}
let mode='ygopro',pics,cards,controller,aborted=false,busy=false
const sourceName={ygopro:'百鸽',sc:'简中',jp:'日文',en:'英文',offline:'离线'}
const status=()=>{let n=document.getElementById('pictureSetting');if(n){n.textContent='卡图 · '+sourceName[mode];n.title=mode==='offline'?'离线模式 · 点击切回百鸽在线查卡':'组卡与练习场 · 百鸽在线卡图设置'}}
const textOf=id=>String(cards[id]?.name||id)
// Remember temporary failures by URL. Card references stay on the provider's CDN.
const cache=new Map()
const variants={big:'half',deck:'thumb2',hand:'half',field:'thumb2',option:'thumb2',list:'thumb',mini:'thumb',pile:'thumb2'}
function fallback(node,id){
 let p=previews[id]
 if(!p){
   node.dataset.origin='text'
   node.title=textOf(id)+(mode==='offline'?' · 离线，右上角可切回百鸽':' · 暂无参考图，点击查看卡文')
   return
 }
 paint(node,id,p[1],p[0],()=>{node.dataset.origin='text'})
}
function paint(node,id,url,origin,onError){
 if(!node.isConnected)return
 const im=new Image()
 im.decoding='async';im.draggable=false;im.alt='';im.referrerPolicy='no-referrer'
 const ready=()=>{
   if(!node.isConnected)return
   node.dataset.origin=origin
   node.title=textOf(id)+' · '+({user:'本机预览',local:'本机图片',desktop:'桌面 pics',ref:'百鸽卡片资料'}[origin])
   node.replaceChildren(im)
 }
 im.onload=ready
 im.onerror=()=>{if(node.isConnected)onError()}
 im.src=url
 if(im.complete&&im.naturalWidth){im.onload=null;ready()}
}
function reference(node,id,lang){
 const variant=variants[node.dataset.size]||'thumb'
 const key=lang+':'+id+':'+variant
 const next=()=>{if(lang!=='ygopro')reference(node,id,'ygopro');else fallback(node,id)}
 if(cache.get(key)>Date.now())return next()
 const url='https://cdn.233.momobako.com/ygoimg/'+lang+'/'+id+'.webp!'+variant
 paint(node,id,url,'ref',()=>{cache.set(key,Date.now()+60000);next()})
}
async function view(node){
 if(!node.isConnected)return
 const id=Number(node.dataset.pic),lang=mode
 if(!cards[id])return
 const local=()=>fallback(node,id)
 const online=()=>{
  if(!node.isConnected)return
  // The builder, practice table and action lists share the same live catalogue lookup.
  if(!cards[id].special&&lang!=='offline'&&navigator.onLine!==false) {
    reference(node,id,lang)
  } else local()
 }
 const next=()=>{
  const path=localFolder[id]
  if(path&&/^(expansions\/)?pics\/\d{1,9}\.(png|jpe?g|webp|avif)$/i.test(path))paint(node,id,path,'desktop',online)
  else online()
 }
 if(pics.ids.has(id)){
  try{
   let u=await pics.get(id)
   if(u)return paint(node,id,u,'local',next)
  }catch{}
 }
 next()
}
const obs=new IntersectionObserver(arr=>{for(const e of arr)if(e.isIntersecting){obs.unobserve(e.target);view(e.target)}},{rootMargin:'100px'})
const observe=(e,fn)=>{if(e.nodeType!==1)return;if(e.dataset.pic)fn(e);for(let n of e.querySelectorAll('[data-pic]'))fn(n)}
const watcher=new MutationObserver(list=>{for(const r of list){
 for(const node of r.removedNodes)observe(node,n=>obs.unobserve(n))
 for(const node of r.addedNodes)observe(node,n=>obs.observe(n))
}})
export function picture(id,size='deck',seal='◇',color='#adcef0'){
 return `<span class="pic p-${size}" data-pic="${Number(id)}" data-size="${size}" data-seal="${seal}" style="--tone:${color}" aria-hidden="true"></span>`
}
export function showPictures(){
 const {popup,btn,select,field,tag,esc}=controller
 const count=pics.ids.size,fromDisk=Object.keys(localFolder).length
 const sels=valid.map(k=>[k,({ygopro:'百鸽 · YGOPro 中文',sc:'百鸽 · 官方简中',jp:'百鸽 · 日文',en:'百鸽 · 英文',offline:'离线 · 只用本机图片'})[k]])
 popup('卡图设置',`<div class="stack"><div class="spread"><h3>组卡与练习场</h3>${tag(mode==='offline'?'离线':'按需加载',mode==='offline'?'warn':'good')}</div>
 ${field('卡图来源',select('imageMode',sels,mode))}
 <p class="desctext">手牌、场上、操作选项和卡片详情共用此设置。在线时按<a href="https://ygocdb.com/api" rel="noreferrer" target="_blank">百鸽接口说明 ↗</a>直接显示可见卡片的缩略图，无需导入图包。所选语言缺图时尝试 YGOPro 中文。</p>
 <div class="actions">${mode==='offline'?btn('picsOnline','使用百鸽在线卡图','','primary'):btn('picsRetry','重新请求缺图','','sm')}</div>
 <div class="line"></div><div class="spread"><h3>本地图库 · 可选</h3>${tag(count+' 张 · '+(pics.persistent?'本机保存':'仅本次使用'),pics.persistent?'good':'warn')}</div>
 ${window.DLPRO_DESKTOP?'<div class="note">同目录 pics 和 expansions/pics 共识别 '+fromDisk+' 个卡号。替换原图后重启即可刷新，清空图库不影响这些文件。</div>':''}
 <p class="desctext">可一次选择 YGOPro 的 <code>pics</code> 文件夹或 ZIP / YPK。支持用卡片密码命名的 JPG、PNG、WebP 和 AVIF，例如 <code>89631139.jpg</code>。只读取有效的图片，不执行图包内脚本。</p>
 <div class="actions">${btn('picsFolder','选择 pics 文件夹')+btn('picsFiles','选择图包或多张图片')+btn('picsAssign','替换当前预览图')}</div>
 <small>单张替换目标　${esc(textOf(controller.preview()))}　#${controller.preview()}</small>
 <label id="dropImages">也可以把自己的图片或图包拖到这里</label><div id="importProgress"></div>
 <p class="note">已有本机图片优先。离线或查不到图片时显示卡名与数值。导入的图片只存在本机，不随卡组备份导出。</p>
 <div class="spread">${btn('picsClear','清空本机图库','','sm danger',!count)}</div></div>`, btn('close','完成','','primary'))
 let drop=document.getElementById('dropImages')
 drop.ondragover=e=>{e.preventDefault();drop.classList.add('hover')}
 drop.ondragleave=()=>drop.classList.remove('hover')
 drop.ondrop=e=>{e.preventDefault();e.stopPropagation();drop.classList.remove('hover');importFiles([...e.dataTransfer.files])}
}
function refresh(){
 status()
 for(const n of document.querySelectorAll('[data-pic]')){
   const fresh=n.cloneNode(false)
   delete fresh.dataset.origin;fresh.title=''
   n.replaceWith(fresh)
 }
}
async function importFiles(files,override=0){
 if(busy||!files.length)return
 busy=true;aborted=false
 const {btn,toast,esc}=controller
 const p=document.getElementById('importProgress')
 try{
  if(p)p.innerHTML='<div class="row"><span id="importResult">读取本机图库目录…</span>'+btn('picsStop','停止','','sm')+'</div><progress id="imgProgress"></progress>'
  const data=await pics.add(files,(a,n)=>{
   let t=document.getElementById('importResult'),pg=document.getElementById('imgProgress')
   if(t&&pg){t.textContent='检查卡图　'+a+' / '+n;pg.max=n;pg.value=a}
  },()=>aborted,override)
  if(p?.isConnected)showPictures()
  toast((aborted?'已停止 · ':'')+'成功导入 '+data.done+' 张'+(data.fail?'，已跳过 '+data.fail+' 张无效图':''))
 }catch(e){
  if(p?.isConnected)p.innerHTML='<p class="note err">'+esc(e.message)+'</p>'
  else toast(e.message,true)
 }finally{busy=false;refresh()}
}
export async function initPictures(C,ui){
 cards=C;controller=ui
 try{let m=localStorage.getItem(onlineKey);if(valid.includes(m))mode=m}catch{}
 pics=await imageStore(C);status()
 watcher.observe(document.body,{childList:true,subtree:true})
 document.addEventListener('change',e=>{
   if(e.target.id==='imageMode'){
    if(!valid.includes(e.target.value))return
    mode=e.target.value;try{localStorage.setItem(onlineKey,mode)}catch{}
    cache.clear();refresh();showPictures()
   }
 })
 document.addEventListener('click',async e=>{
  const el=e.target.closest('[data-op]'),op=el?.dataset.op
  if(!op?.startsWith('pics'))return
  if(op==='picsStop'){aborted=true;return}
  if(busy)return ui.toast('正在导入图片，稍等片刻')
  if(op==='pics')return showPictures()
  if(op==='picsOnline'){mode='ygopro';try{localStorage.setItem(onlineKey,mode)}catch{}cache.clear();refresh();ui.close();return}
  if(op==='picsClear')return ui.popup('清空本机图库？','仅移除此浏览器已导入的卡图。保留原始文件、卡组和练习记录。',ui.btn('pics','取消')+ui.btn('picsClearYes','确认清空','','danger'))
  if(op==='picsClearYes'){try{await pics.clear();refresh();showPictures()}catch{ui.toast('浏览器未能清空图片，请重试',true)}return}
  if(op==='picsRetry'){cache.clear();refresh();ui.close();return}
  const inp=document.createElement('input')
  inp.type='file';inp.accept='.jpg,.jpeg,.webp,.png,.avif'+(op==='picsAssign'?'':',.zip,.ypk')
  inp.multiple=op!=='picsAssign'
  if(op==='picsFolder')inp.webkitdirectory=true
  inp.onchange=()=>importFiles([...inp.files],op==='picsAssign'?ui.preview():0)
  inp.click()
 })
 window.addEventListener('online',()=>{cache.clear();refresh()})
}

