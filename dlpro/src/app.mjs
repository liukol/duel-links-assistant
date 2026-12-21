import {decisionModel,isMarked,isDraftValid,sumPossible,menuGroups,locationKey,materials} from './decisions.mjs'
import {opening,drawMatching} from './odds.mjs'
import {init,createEngine,T,R,skillId} from './engine.mjs'
import {skills,makeScript,int} from './skills.mjs'
import {gunzipSync,strFromU8} from 'fflate'

import {loadGFrame} from './gframe.mjs'
import {drawSkills,fieldSkills} from './skill-additions.mjs'
import {picture,initPictures} from './pictures.mjs'
let frame,lastScope='',singleCards=false,dragging=null
const $=x=>document.getElementById(x),app=$('app'),dlg=$('dialog')
const esc=x=>String(x??'').replace(/[&<>"']/g,a=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[a]))
const fmt=n=>Number(n).toLocaleString('en-US'),rep=(x,n)=>Array(n).fill(x),uniq=arr=>[...new Set(arr)],qty=(arr,x)=>arr.filter(i=>i===x).length
const btn=(op,title,v='',cls='',off=false)=>`<button data-op="${op}" data-v="${esc(v)}" class="${cls}" ${off?'disabled':''}>${title}</button>`
const opt=(value,name,sel)=>`<option value="${esc(value)}" ${String(value)===String(sel)?'selected':''}>${esc(name)}</option>`
const select=(id,arr,sel,cls='')=>`<select id="${id}" class="${cls}">${arr.map(([v,l])=>opt(v,l,sel)).join('')}</select>`
const sec=(title,right='')=>`<div class="spread mb"><h2>${title}</h2>${right}</div>`
const tag=(t,c='')=>`<span class="tag ${c}">${esc(t)}</span>`
const empty=t=>`<div class="empty">${t}</div>`
const note=(t,c='')=>`<div class="note ${c}">${t}</div>`
const kv=(k,v)=>`<div class="spread"><small>${k}</small><b>${v}</b></div>`
const field=(n,x)=>`<label>${n}${x}</label>`
const input=(id,v='',ph='',type='text')=>`<input id="${id}" type="${type}" value="${esc(v)}" placeholder="${esc(ph)}" autocomplete="off">`
function popup(title,body,foot='',wide=false){$('modal').innerHTML=`<div class="spread dlghead"><h2>${esc(title)}</h2>${btn('close','×','','round')}</div><div class="dlgbody">${body}</div>${foot?'<div class="row dlgfoot">'+foot+'</div>':''}`;dlg.className=wide?'wide':'';if(!dlg.open)dlg.showModal();dlg.scrollTop=0}
function close(){if(dlg.open)dlg.close()}
let timer;function toast(t,bad=false){clearTimeout(timer);let el=$('toast')||toastNode;if(dlg.open){$('modal').append(el);el.style.bottom='6px'}else{document.body.append(el);el.style.bottom='22px'}el.textContent=t;el.className=bad?'show bad':'show';timer=setTimeout(()=>{el.className='';document.body.append(el)},3000)}
dlg.onclose=()=>{document.body.append($('toast')||toastNode)}
let toastNode=$('toast')
function saveFile(n,data){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type:'text/plain;charset=utf-8'}));a.download=n.replace(/[\\/:*?"<>|]/g,'_');a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)}
const newId=()=>Math.random().toString(36).slice(2)+Date.now().toString(36)
const clone=o=>JSON.parse(JSON.stringify(o,(_,v)=>typeof v==='bigint'?String(v):v))
let C,S,core,license,wasmLicense,pool=[],catalog=[],favs=[],decks=[],active,route='edit',sessions=[],config,tab='all',q='',scope='test',kind='all',attr=0,preview=80326401,show=60,saved=true
const desktop=window.DLPRO_DESKTOP
const KEY='DLPRO.local.1'
function persist(){
 try{localStorage.setItem(KEY,JSON.stringify({decks,active,scope,favs,sessions}));saved=true}catch(e){saved=false;toast('浏览器无法保存，请导出备份。',true)}
}
const defCustom=()=>({name:'调试技能',action:'give',times:1,condition:0,amount:1,id:21082832,lp:2000,round:2})
const deck=(name,main=[],ex=[],skill='none')=>({id:newId(),name,main,ex,skill,custom:defCustom()})
const sample=()=>deck('青眼 · 混沌双龙',[89631139,89631139,89631139,55410871,30576089,54332792,8240199,17947697,97268402,97268402,73642296,59438930,80326401,80326401,80326401,71143015,71143015,71143015,17725109,93437091,24299458,24299458,62089826,43219114,97045737,97045737],[12381100,23995346,11443677,59822133,89604813,33698022,15982593,16699558,42097666],'blue')
const classic=()=>deck('青眼之主 · 旧卡池',[...rep(89631139,3),...rep(38517737,3),...rep(30576089,2),45467446,64202399,...rep(71143015,3),...rep(62089826,2),43219114,93437091,...rep(8240199,2),97268402,...rep(48800175,2),24299458,24299458],[2129638,11443677,23995346,56532353,59822133,40908371,63767246,64332231,93854893],'master')
const dm=()=>deck('黑魔导 · 魔阵与永魂',[46986414,46986414,38033121,7084129,7084129,7084129,97631303,97631303,30603688,97268402,97268402,47222536,47222536,47222536,48680970,48680970,2314238,59514116,1784686,14087893,14087893,5318639],[73452089,41721210,50237654,96471335,85551711],'tie')
const blank=()=>deck('训练靶',[...rep(91152256,3),...rep(15025844,3),...rep(43096270,3),...rep(14898066,3),...rep(69140098,3),...rep(5053103,3),...rep(48305365,2)])
const current=()=>decks.find(x=>x.id===active)||decks[0]
const isEx=c=>!!(c.type&(64|8192|8388608|67108864))
const baseId=id=>C[id]?.alias||id
const isSkill=id=>id>=skillId&&id<skillId+20
const name=id=>isSkill(id)?skillTitle(id):C[id]?.name||'卡片 '+id
const classOf=c=>c.type&2?'魔法':c.type&4?'陷阱':c.type&67108864?'连接':c.type&8388608?'超量':c.type&8192?'同调':c.type&64?'融合':c.type&128?'仪式':c.type&16777216?'灵摆':c.type&4096?'协调':c.type&16?'通常':'效果'
const subtype=c=>c.type&0x10000?'速攻':c.type&0x20000?'永续':c.type&0x40000?'装备':c.type&0x80000?'场地':c.type&0x100000?'反击':c.type&128?'仪式':'通常'
const colors={'魔法':'#54d6b2','陷阱':'#fa90b8','融合':'#c8a4ff','同调':'#d7e8fa','超量':'#acb7d6','连接':'#7eb7ff','仪式':'#87cefa','灵摆':'#97d494','协调':'#ffb77e','通常':'#f7d478','效果':'#f7a475'}
const hue=c=>colors[classOf(c)]||'#aab9ce'
const attrs=['地','水','炎','风','光','暗','神'],races='战士 魔法师 天使 恶魔 不死 机械 水 炎 岩石 鸟兽 植物 昆虫 雷 龙 兽 兽战士 恐龙 鱼 海龙 爬虫 念动力 幻神兽 创造神 幻龙 电子界 幻想魔'.split(' ')
const level=c=>(c.type&67108864?'L':c.type&8388608?'阶':'★')+(c.lv&255)
const atk=n=>n<0||n>500000?'?':n
const stats=c=>c.type&1?atk(c.atk)+(c.type&67108864?'':' / '+atk(c.def)):subtype(c)+classOf(c)
const trait=c=>c.type&1?[attrs[Math.log2(c.attr)],(races[Math.log2(c.race)]||'其他')+'族',level(c),classOf(c),c.type&4096&&classOf(c)!=='协调'?'协调':'',c.type&16777216?'刻度 '+(c.lv>>>24):''].filter(Boolean).join(' · '):stats(c)
const cat=c=>c.type&1?classOf(c)+' '+level(c):classOf(c)
function available(c){return scope==='all'||!!c.dl||scope==='test'&&c.preview}
const changeBefore={'Lyrilusc - Assembled Nightingale':1,'Mirror Force':2,'Enemy Controller':3,'Aromaseraphy Jasmine':3}
const limit=c=>scope==='all'?null:scope==='dl'&&c.next!==undefined?(changeBefore[c.en]??null):c.lim
function badge(c){let b=limit(c);return (!c.dl?tag(c.preview?'测试':'扩展','warn'):'')+(b==null?'':tag(b?'限 '+b:'禁用','err'))}
function validate(d){
 if(lastScope!==scope){
  frame.setList(catalog.filter(c=>limit(c)!=null).map(c=>[baseId(c.id),limit(c)]))
  lastScope=scope
 }
 const check=frame.check(d)
 let issues=[],ids=[...d.main,...d.ex],counts={},b=[0,0,0,0],invalid=[],wrong=[]
 if(d.main.length<20||d.main.length>30)issues.push('主卡组须为20–30张')
 if(d.ex.length>9)issues.push('额外最多9张')
 for(let id of ids){
 let c=C[id];if(!c?.ok||c.hide){issues.push('无可用规则脚本 '+id);continue}
 if(!available(c))invalid.push(c.name)
 let key=baseId(id);counts[key]=(counts[key]||0)+1
 if(counts[key]===4)issues.push(c.name+' 超过3张')
 let l=limit(c);if(l===0)issues.push(c.name+' 已禁用');else if(l)b[l]++
 }
 for(let i=1;i<=3;i++)if(b[i]>i)issues.push('限 '+i+' 组共 '+b[i]+' 张，需减 '+(b[i]-i)+' 张')
 if(invalid.length)issues.push('当前卡池外 '+invalid.length+' 张 · '+uniq(invalid).slice(0,3).join('、'))
 if(d.skill==='master'&&d.main.filter(id=>C[id]?.blue).length<15)issues.push('青眼之主需要主卡中至少15张白龙或记述白龙的卡')
 if(d.skill==='blue'&&!d.main.includes(89631139))issues.push('青眼测试技能需要青眼白龙')
 if(d.skill==='drawST'&&uniq(d.main.filter(id=>C[id].type&6).map(baseId)).length<3)issues.push('魔陷预感要求至少3种不同名魔法或陷阱')
 if(d.skill==='custom'&&customIssue(d.custom))issues.push(customIssue(d.custom))
 if(check.status&&!issues.length)issues.push('YGOPro 校验失败 · '+check.status+' / '+check.detail)
 return {issues,b}
}
const pic=(id,size)=>C[id]?picture(id,size,classOf(C[id])[0],hue(C[id])):''
function detail(id,act=false){
 const c=C[id];if(!c)return empty('选择卡片查看详情')
 let d=current(),k=isEx(c)?'ex':'main',num=qty(d[k],c.id)
 return `<div class="detail" style="--h:${hue(c)}"><div class="spread"><span class="trait">${cat(c)}</span><div class="actions">${badge(c)} ${btn('fav',favs.includes(c.id)?'★':'☆',id,'sm ghost')}</div></div><div class="detailArt">${pic(id,"big")}</div><h2>${esc(c.name)}</h2><small>${esc(c.en)}</small><div class="line"></div><div class="trait">${trait(c)}</div>${c.type&1?'<div class="num mt">'+stats(c)+'</div>':''}</div>
 <div class="spread"><small class="mono"># ${String(id).padStart(8,'0')}</small>${c.dl?tag('DL · '+(c.rar||'已发行'),'good'):''}${c.special?tag('社区卡号'):c.cid>0?'<a target="_blank" rel="noreferrer" href="https://www.db.yugioh-card.com/yugiohdb/card_search.action?cid='+c.cid+'&amp;ope=2&amp;request_locale=cn">官方 ↗</a> <a href="https://ygocdb.com/card/cid/'+c.cid+'" target="_blank" rel="noreferrer">百鸽 ↗</a>':''}</div>
 ${act?'<div class="actions mt">'+btn('minus','−',id,'',!num)+'<b>已放 '+num+'</b>'+btn('plus','＋ 加入'+(k==='ex'?'额外':'主卡'),id,'end primary',num>=3||!c.ok)+'</div>':''}
 ${c.burn?note('<strong>DL　</strong>'+esc(c.burn),'warn'):''}<div class="effect">${esc(c.desc||'此卡没有额外效果说明。')}</div>${c.raw?'<details class="rawText"><summary>查看完整卡文</summary><div class="effect">'+esc(c.raw)+'</div></details>':''}${c.tip?note('<strong>实战　</strong>'+esc(c.tip)):''}`
}
function nav(){
 $('nav').innerHTML=[['edit','组卡'],['play','练习场'],['skills','技能库'],['history','练习记录']].map(([v,s])=>btn('go',s,v,route===v?'active':'')).join('')
}
const skillName=d=>d.skill==='custom'?d.custom.name:skills[d.skill]?.[0]||'无技能'
function cardTile(id,n,index,section){
 const c=C[id];if(!c)return ''
 const l=limit(c),badgeText=!c.dl?'测':l!=null?l?'限'+l:'禁':''
 return `<div class="tile ${id===preview?'cur':''}" style="--h:${hue(c)}" data-card="${id}" data-ix="${index}" data-part="${section}" draggable="true">
  <button class="core" data-op="inspect" data-v="${id}" title="${esc(c.name)} · ${stats(c)}">${pic(id,'deck')}${badgeText?'<span class="tileBadge '+(!c.dl?'preview':'')+'">'+badgeText+'</span>':''}<span class="tit">${esc(c.name)}</span></button>
  <div class="qty">${btn('minus','−',id)}<b>${singleCards?'#'+(index+1):'×'+n}</b>${btn('plus','＋',id,'',n>=3)}</div></div>`
}
function deckPanel(){
 let d=current(),v=validate(d),count=t=>d.main.filter(id=>C[id].type&t).length,tiles=k=>(singleCards?d[k]:uniq(d[k])).map((id,i)=>cardTile(id,qty(d[k],id),singleCards?i:d[k].indexOf(id),k)).join('')
 return `<div class="skillbar"><span class="sigil">◇</span><div class="stretch"><small>已选技能</small><b>${esc(skillName(d))}</b></div>${btn('odds','起手率','','sm')+btn('sort','排序','0','sm')+btn('tileMode',singleCards?'合并同名':'展开全部','','sm')+btn('go','换技能','skills','sm')}</div>
 <div class="sectionhead"><h2>主卡组</h2><strong class="mono">${d.main.length} / 30</strong><small>怪兽 ${count(1)}　魔法 ${count(2)}　陷阱 ${count(4)}</small></div>
 ${d.main.length?'<div class="tiles">'+tiles('main')+'</div>':empty('从卡池点 ＋ 加入主卡')}
 <div class="sectionhead"><h2>额外卡组</h2><strong class="mono">${d.ex.length} / 9</strong><small>融合 · 同调 · 超量 · 连接</small></div>
 ${d.ex.length?'<div class="tiles">'+tiles('ex')+'</div>':empty('额外怪兽自动放到这里')}
 <div class="line"></div><div class="row mb">${v.issues.length?tag('构筑待调整','err'):tag(scope==='dl'?'基础检查通过':'测试构筑','good')}${[1,2,3].map(i=>tag('限'+i+'　'+v.b[i]+'/'+i,v.b[i]>i?'err':'')).join('')}</div>
 ${v.issues.length?note(v.issues.map(esc).join('<br>'),'err'):'<small>'+scopeText()+'</small>'}`
}
const scopes=[['test','国际服 ＋ 测试卡'],['dl','国际服 · 12/21'],['all','扩展卡池 · 自由测试']]
function scopeText(){return scope==='test'?'含周年预览卡。使用 2027/01/08 预告表，测试卡暂按无限制处理。':scope==='dl'?'2026/12/21 发行与限卡快照，仅检查已匹配的卡。':'扩展卡池关闭共享限卡表，保留同名与格数上限。'}
function editor(){
 let d=current()
 app.innerHTML=`<div class="bar"><div class="row">${select('deckPick',decks.map(x=>[x.id,x.name]),d.id,'short')}${btn('decks','管理')+btn('new','＋ 新建')+btn('io','导入 / 导出')+(desktop?btn('folderDeck','本地 YDK · '+desktop.decks.length):'')}</div><div class="actions">${btn('config','指定手牌')+btn('quick','▶　随机练牌','','primary')}</div></div>
 <div class="layout"><div class="panel left"><div class="spread"><h2>卡池</h2><small id="match"></small></div>${select('scope',scopes,scope)}${input('search',q,'卡名、效果、卡号或英文名','search')}<div class="filters">
 ${select('kind',[['all','全部类型'],['monster','全部怪兽'],['extra','额外怪兽'],...['效果','通常','协调','仪式','融合','同调','超量','连接','灵摆','魔法','陷阱'].map(x=>[x,x])],kind)}
 ${select('attr',[[0,'全部属性'],...attrs.map((x,i)=>[1<<i,x+'属性'])],attr)}</div>
 <div class="actions">${[['all','全部'],['engine','青眼相关'],['staple','常用'],['fav','收藏']].map(([v,l])=>btn('tab',l,v,'sm '+(tab===v?'active':''))).join('')}</div><div id="results"></div></div>
 <div class="panel" id="deckpane">${deckPanel()}</div>
 <aside class="panel right"><div class="spread"><h2>卡片详情</h2>${tag(saved?'本机保存':'临时模式')}</div><div id="detail">${detail(preview,true)}</div></aside></div>`
 results()
}
const staples=[97268402,511000011,10045474,97045737,73642296,59438930,94145021,24508238,34267821,27204311,24299458,14087893,5318639,98045062,18144506,83764718,44095762,33854624,6637331,60242223,72656408,65681983,29401950,53582587]
const simple=s=>String(s).toLowerCase().replace(/[\s“”·「」'’._-]/g,'')
function match(c,word){return !word||c.search.includes(word)||simple(c.desc||'').includes(word)||(c.raw&&simple(c.raw).includes(word))}
function results(more=false){
 if(!$('results'))return
 let t=simple(q),root=$('results'),old=more?root.scrollTop:0
 let list=catalog.filter(c=>available(c)&&(!attr||c.attr===attr)&&(kind==='all'||(kind==='monster'?c.type&1:kind==='extra'?isEx(c):kind==='协调'?c.type&4096:kind==='灵摆'?c.type&0x1000000:kind==='仪式'?c.type&128:classOf(c)===kind))&&(tab==='all'||tab==='engine'&&(c.blue||c.group||c.sets.includes(221)||c.name.includes('青眼')||c.name.includes('青之眼'))||tab==='fav'&&favs.includes(c.id)||tab==='staple'&&staples.includes(c.id))&&match(c,t))
 if(t)list.sort((a,b)=>rank(b,t)-rank(a,t))
 $('match').textContent=fmt(list.length)+' 种'
 root.innerHTML=list.slice(0,show).map(c=>`<div class="item" draggable="true" data-entry="${c.id}"><button class="info" data-op="inspect" data-v="${c.id}">${pic(c.id,'list')}<span class="stretch"><span class="name">${esc(c.name)}</span><small>${c.type&1?level(c)+'　'+stats(c):stats(c)} ${!c.dl?'· 测试':limit(c)!=null?'· 限'+limit(c):''}</small></span></button>${btn('plus','＋',c.id,'plus')}</div>`).join('')+(list.length>show?btn('more','加载更多','','ghost'):list.length?'':empty('没有匹配卡片，试试放宽条件'))
 root.scrollTop=old
}
function rank(c,t){return simple(c.name)===t||String(c.id)===t?4:c.search.startsWith(t)?3:c.search.includes(t)?2:1}
function refreshPane(){
 $('deckpane').innerHTML=deckPanel();$('detail').innerHTML=detail(preview,true)
}
function editCard(id,delta){
 let c=C[id],d=current()
 if(!c?.ok||c.hide)return
 const error=frame.edit(d,id,delta)
 if(error)return toast(error,true)
 preview=id;persist();refreshPane()
 if(dlg.open)popup(c.name,detail(id,true))
}

const actions={give:'卡组外加入手牌',find:'从牌组检索指定卡',returnHand:'选一张手牌洗回牌组',discard:'选一张手牌送墓',toGrave:'从牌组送墓指定卡',mill:'卡组外送墓',extra:'卡组外加入额外卡组',put:'卡组外放置表侧怪兽',setDeck:'从牌组盖放魔陷 · 当回合可用',set:'卡组外盖魔陷 · 当回合可用',activateField:'卡组外放置场地魔法',draw:'抽卡',swap:'回一张手牌并抽一',atk:'全体表侧怪兽本回合加攻',life:'增加 LP'}
const conds=['自己主要阶段','对方有怪兽','自己无怪兽','自己 LP 不高于指定值','全局回合数达到指定值']
const plainActions=['swap','discard','returnHand'],numericActions=['draw','atk','life']
function cleanCustom(u={}){
 const pick=o=>({action:Object.hasOwn(actions,o?.action)?o.action:'give',amount:int(o?.amount,4000,1),id:int(o?.id||21082832,999999999)})
 const part=o=>({...pick(o),times:int(o.times,99,1),condition:int(o.condition,4),lp:int(o.lp??2000,16000),round:int(o.round,99,1),after:Array.isArray(o.after)?o.after.slice(0,2).map(pick):[]})
 const v={...part(u),name:String(u.name||'自定义技能').slice(0,24)}
 if(u.second)v.second=part(u.second)
 return v
}
function actionIssue(c){
 const x=C[c.id]
 if(!Object.hasOwn(actions,c.action))return '请选择动作'
 if([...plainActions,...numericActions].includes(c.action))return ''
 if(!x?.ok||x.hide||!x.cid)return '请输入受支持的卡片密码'
 if(c.action==='put'&&(!(x.type&1)||isEx(x)))return '放置请选择主卡组怪兽'
 if(['set','setDeck'].includes(c.action)&&(!(x.type&6)||x.type&0x80000))return '盖放请选择非场地魔陷'
 if(c.action==='activateField'&&!(x.type&0x80000))return '请选择场地魔法'
 if(c.action==='extra'&&!isEx(x))return '请选择额外卡组怪兽'
 if(['find','give','toGrave'].includes(c.action)&&isEx(x))return '请选择主卡组的卡'
 return ''
}
function customIssue(c){
 for(let [i,entry] of [c,c.second].entries()){
   if(!entry)continue
   for(let [j,action] of [entry,...entry.after||[]].entries()){
    const err=actionIssue(action)
    if(err)return '效果'+(i?'②':'①')+' 第 '+(j+1)+' 步 · '+err
   }
 }
 return ''
}
const actionText=c=>actions[c.action]+(numericActions.includes(c.action)?' '+(c.action==='draw'?Math.min(3,c.amount):c.amount):plainActions.includes(c.action)?'':'「'+name(c.id)+'」')
function customDesc(c){
 return [c,c.second].filter(Boolean).map((o,i)=>(i?'② ':'① ')+conds[o.condition]+(o.condition===3?' '+o.lp:o.condition===4?' '+o.round:'')+'，'+[o,...o.after||[]].map(actionText).join(' → ')+'。每回合一次，每场最多 '+o.times+' 次。').join(' ')
}
const skillGroup=k=>k==='none'?'基础':k==='blue'?'周年测试':k==='custom'?'自定义':Object.hasOwn(drawSkills,k)?'抽卡阶段':Object.hasOwn(fieldSkills,k)?'开局场地':k==='lp'?'被动':'主要阶段'
const effectLabels=(k,c)=>k==='custom'?[c,c?.second].filter(Boolean).map((o,i)=>(i?'② ':'① ')+actionText(o)):skills[k][2]
let skillFilter='all'
function skillPage(){
 const d=current()
 const options=[['all','全部'],['main','主动'],['draw','抽卡'],['field','场地'],['custom','自定义']]
 const matches=k=>skillFilter==='all'||(skillFilter==='field'?Object.hasOwn(fieldSkills,k):skillFilter==='draw'?Object.hasOwn(drawSkills,k):skillFilter==='custom'?k==='custom':!Object.hasOwn(drawSkills,k)&&!Object.hasOwn(fieldSkills,k))
 const rows=Object.entries(skills).filter(([k])=>matches(k)).sort(([a],[b])=>(b===d.skill)-(a===d.skill)||(b==='custom')-(a==='custom'))
 app.innerHTML=`<div class="bar"><div><div class="kicker">Skill Lab</div><h1>技能库</h1></div><div class="row">${esc(d.name)}${btn('go','返回组卡','edit')+btn('config','开始练习','','primary')}</div></div>
 <div class="actions mb">${options.map(([k,t])=>btn('filterSkill',t,k,k===skillFilter?'active':'')).join('')}<small class="end">当前装备　${esc(skillName(d))}</small></div>
 <div class="skillgrid">${rows.map(([k,[n,t,parts]])=>`<div class="panel ${k===d.skill?'chosen':''}"><div class="spread">${tag(skillGroup(k),k==='blue'?'warn':'good')}<small>${k===d.skill?'◉ 已装备':parts.length?'主动':'被动'}</small></div><h2>${esc(k==='custom'?d.custom.name:n)}</h2><p>${esc(k==='custom'?customDesc(d.custom):t)}</p><div class="row">${k==='custom'?btn('custom','编辑技能'):''}${btn('equip',d.skill===k?'已选中':'装备技能',k,'end '+(d.skill===k?'active':''),d.skill===k)}</div></div>`).join('')}</div>
 <div class="mt">${note('每副卡组单独装备技能。主要阶段的主动技能须在自己的空连锁时使用。抽卡技能满足条件时会在通常抽牌前询问。青眼②可以在练习设置切换字段范围。')}</div>`
}
let draft=null,editingPart=0,editingStep=0
const editPart=()=>editingPart?draft.second:draft
const editStep=()=>editingStep?editPart().after[editingStep-1]:editPart()
function customPopup(reset=true){
 if(reset){draft=cleanCustom(current().custom);editingPart=0;editingStep=0}
 const c=editPart(),a=editStep(),list=[c,...c.after]
 popup('编辑自定义技能',`<div class="stack">
 ${field('技能名称',input('cn',draft.name))}
 <div class="actions">${btn('editPart','效果①',0,editingPart?'':'active')+btn('editPart',draft.second?'效果②':'＋ 效果②',1,editingPart?'active':'')+ (editingPart?btn('removePart','删除效果②','','sm danger end'):'')}</div>
 <div class="two">${field('使用条件',select('cc',conds.map((x,i)=>[i,x]),c.condition))}${field('每场上限 · 每回合一次',input('ct',c.times,'','number'))}</div><div id="param"></div>
 <div class="actions">${list.map((x,i)=>btn('editStep','动作 '+(i+1),i,editingStep===i?'active':'')).join('')}${list.length<3?btn('addAction','＋ 后续动作','','sm'):''}${editingStep?btn('removeStep','移除此步','','sm danger end'):''}</div>
 ${field('第 '+(editingStep+1)+' 步',select('ca',Object.entries(actions),a.action))}<div id="extraParam"></div><div id="customHelp"></div>
 <small>最多两个独立效果，每个效果可顺序执行一到三个动作。第一步须满足发动条件，后续若缺目标或没有可用位置则跳过。此模板仅使用固定指令。</small></div>`,btn('close','取消')+btn('saveCustom','保存并装备','','primary'))
 renderCustom('both')
}
function syncCustom(){
 let c=editPart(),a=editStep()
 draft.name=$('cn').value.trim().slice(0,24)||'自定义技能'
 c.condition=int($('cc').value,4);c.times=int($('ct').value,99,1)
 if($('cl'))c.lp=int($('cl').value,16000)
 if($('cr'))c.round=int($('cr').value,99,1)
 a.action=$('ca').value
 if($('ci'))a.id=int($('ci').value,999999999)
 if($('cm'))a.amount=int($('cm').value,a.action==='draw'?3:4000,1)
}
function renderCustom(what){
 if(what!=='both')syncCustom()
 let c=editPart(),step=editStep(),k=c.condition,a=step.action
 if(what!=='ca')$('param').innerHTML=k===3?field('LP 阈值',input('cl',c.lp,'','number')):k===4?field('从全局第几回合开始',input('cr',c.round,'','number')):''
 if(what!=='cc')$('extraParam').innerHTML=numericActions.includes(a)?field(a==='draw'?'抽卡数量 · 1–3':'数值 · 1–4000',input('cm',a==='draw'?Math.min(step.amount,3):step.amount,'','number')):plainActions.includes(a)?'':field('卡片密码或搜索卡名',input('ci',step.id||'','例如 青眼白龙'))+'<div id="cidOpts" class="pillset mt"></div>'
 customStatus()
}
function readCustom(){syncCustom();return clone(draft)}
function customStatus(){
 let c=readCustom(),error=customIssue(c)
 if($('ci')){let t=simple($('ci').value);$('cidOpts').innerHTML=(t&&!C[editStep().id]?catalog.filter(x=>x.search.includes(t)).slice(0,8):[]).map(c=>btn('chooseID',esc(c.name),c.id)).join('')}
 $('customHelp').innerHTML=note(esc(error||customDesc(c)),error?'err':'')
}

function nativeList(){
 if(!desktop)return
 popup('本地 YDK · deck 目录','<div class="stack">'+note('从程序同目录的 deck 文件夹识别。只读入卡号并创建副本，不改动原文件。新文件重启后可见。')+(desktop.decks.map((d,i)=>'<div class="spread"><b class="stretch wrap">'+esc(d.name)+'</b>'+tag(d.cards.length+' 张')+btn('folderLoad','导入副本',i,'sm')+'</div>').join('')||empty('未发现有效的 YDK 文件。可把文件直接拖到组卡页面。'))+'</div>')
}
function nativeOpen(d){
 if(!d||!Array.isArray(d.cards))return
 readImport(d.cards.join('\n'),d.name)
}
function manage(){
 let d=current()
 popup('卡组管理',`<div class="stack">${field('当前卡组名称',input('rename',d.name))}<div class="actions">${btn('rename','修改名称')+btn('copy','另存副本')+btn('sort','整理顺序')+btn('delete','删除当前卡组','','danger',decks.length===1)}</div><div class="line"></div>${decks.map(a=>`<div class="spread"><div class="stretch wrap"><b>${esc(a.name)}</b><br><small>${a.main.length} ＋ ${a.ex.length}　·　${esc(skillName(a))}</small></div>${btn('switch',a.id===active?'当前':'使用',a.id,'sm',a.id===active)}</div>`).join('')}<div class="row">${btn('template','添加三白龙示例','blue')+btn('template','添加旧卡青眼','classic')+btn('template','添加黑魔导示例','dm')}</div></div>`)
}
function chooseDeck(d){active=d.id;preview=d.main[0]||d.ex[0]||80326401;persist();close();go('edit')}
function newDeck(d){decks.push(d);chooseDeck(d)}
function io(){
 let d=current()
 popup('导入与导出',`<div class="stack"><h3>${esc(d.name)}</h3><div class="row">${btn('ydk','导出 .ydk')+btn('json','卡组 ＋ 技能 .json')+btn('backup','全部备份')}</div><small>YDK 仅含卡号与主卡、额外分区；技能、记录请用 JSON。备份包含全部卡组、收藏和练习记录。</small><div class="line"></div><h3>导入为新卡组</h3>${btn('file','选择 YDK、TXT 或 DLPRO JSON')}<textarea rows="6" id="paste" placeholder="粘贴 YDK（每行一个卡号），或粘贴 DLPRO JSON"></textarea><div id="importStatus"></div>${note('按卡号识别额外怪兽。Speed Duel 不使用副卡组，!side 部分会忽略。未知卡号会提示，不会覆盖已有卡组。')}</div>`,btn('close','关闭')+btn('readPaste','导入粘贴内容','','primary'))
}
function downloadDeck(ydk){
 let d=current()
 saveFile(d.name+(ydk?'.ydk':'.json'),ydk?frame.ydk(d):JSON.stringify({format:'DLPRO/1',decks:[d]},null,2))
}
function cleanDeck(d){
 if(!Array.isArray(d.main)||!Array.isArray(d.ex))throw Error('缺少主卡或额外数据')
 const z=deck(String(d.name||'导入卡组').slice(0,48))
 z.skill=Object.hasOwn(skills,d.skill)?d.skill:'none'
 const u=d.custom||{}
 z.custom=cleanCustom(u)
 if(Array.isArray(d.odds))z.odds=[0,1].map(i=>Array.isArray(d.odds[i])?uniq(d.odds[i].slice(0,100).map(Number).filter(k=>C[k]?.ok)):[])
 let missing=[]
 for(let n of [...d.main,...d.ex]){
  let id=Number(n);if((!C[id]?.ok||!C[id]?.cid)&&C[C[id]?.alias]?.ok)id=C[id].alias
  if(!C[id]?.ok||C[id].hide||!C[id].cid){missing.push(n);continue}
  ;(isEx(C[id])?z.ex:z.main).push(id)
 }
 if(missing.length)throw Error('不支持的卡号或卡片脚本缺失：'+missing.slice(0,10).join('、'))
 if(z.main.length+z.ex.length>100)throw Error('导入数量过大')
 return z
}
function parseYdk(arr){
 if(arr.length>200)throw Error('导入数量过大')
 const ids=arr.map(Number).map(n=>n===5405695?10000100:n).map(id=>!C[id]?.cid&&C[C[id]?.alias]?.cid?C[id].alias:id)
 const bad=ids.filter(id=>!C[id]?.cid||!C[id].ok||C[id].hide)
 if(bad.length)throw Error('未知或不可用卡号 '+uniq(bad).slice(0,10).join('、'))
 return frame.parse('#main\n'+ids.join('\n')+'\n!side\n')
}
function readImport(raw,title='粘贴导入'){
 try{
 const s=raw.trim()
 if(!s)throw Error('未检测到卡号')
 let data
 if(s.startsWith('{'))data=JSON.parse(s)
 else{
 const arr=s.split(/!side/i)[0].split(/\r?\n/).map(x=>x.trim()).filter(x=>x&&!x.startsWith('#'))
 if(!arr.length||arr.some(i=>!/^\d{1,9}$/.test(i)))throw Error('YDK 每行应为一张卡的数字密码')
 data={decks:[{name:title.replace(/\.(ydk|txt)$/i,''),...parseYdk(arr)}]}
 }
 const next=(data.decks||[]).slice(0,200).map(cleanDeck)
 const rec=(data.sessions||[]).slice(0,25).map(s=>cleanSession(s))
 if(!next.length&&!rec.length)throw Error('未找到卡组或练习记录')
 if(Array.isArray(data.favs))favs=uniq(favs.concat(data.favs.map(Number).filter(i=>C[i]?.ok)))
 sessions=[...rec,...sessions];decks.push(...next);close()
 if(next.length)chooseDeck(next[0]);else{persist();go('history')}
 toast('已添加 '+next.length+' 套卡组、'+rec.length+' 条记录')
 }catch(e){if($('importStatus'))$('importStatus').innerHTML=note(esc(e.message),'err');else toast(e.message,true)}
}
function help(){
 popup('关于 DLPRO',`<div class="stack"><div class="kicker">DLPRO　/　0.6　·　国际服 Speed 练习版</div><p>本地单人练习工具，不连接游戏客户端或对战服务器。选择一副卡组，直接随机练牌或指定手牌与对手。
</p><h3>操作</h3><p>选卡时可用卡号、中英文名、效果词。组卡区点击卡名查看效果，＋ / − 调整数量。右键卡池加入、右键卡组移除。可从卡池拖入，展开全部后可拖动排序。支持拖入 YDK 文件。练习时直接点牌，或将手牌拖向场上再选动作。点左下技能发动，点场边阶段按钮进入战斗或结束回合。战斗时可以拖动攻击，也可点卡选攻击再点对方怪兽。点额外或墓地，选「列表」查看全部，或选「特殊召唤」「发动效果」只看可用卡。</p><h3>选择与确认</h3><p>点场上亮起的牌，或横向滑动底栏选牌。看清来源和卡文后再确认。多选时再点一次可取消，点「看场地」会保留勾选。选素材时，每次确认后引擎会重新筛选。只有一张候选时仍要确认。允许撤回时会显示「撤回素材」。选择表示形式时，点竖放或横放的卡，再点「确认」。</p><p>可选诱发效果用「否／是」。响应连锁时，选要发动的牌，再点「发动效果」。选择「不连锁」放过这次时点。左下「连锁」在 AUTO、ON、OFF 间切换，分别按引擎提示、询问所有可用时点、略过可选连锁。已弹出的窗口仍须作答。
Ctrl + Z 撤回，Ctrl + Y 重做。</p><h3>练习范围</h3><p>4000 LP、四张起手、先攻首回合不抽卡且不能进战阶，三怪三魔陷、共用额外怪兽区、场地魔法区、无主要阶段2。额外上限按已解锁9格。默认只展示自己的手牌。可在设置开启练习透视。练习靶不会自主展开，双手操控由一人作双方决策。</p><p>规则依据开放的 OCG 引擎与社区卡片脚本。部分 DL 特有伤害调整、技能触发时序、角色专属区、客户端个别裁定和特殊选卡提示可能有差异。不含 Rush、联网对战和自动对手。卡池为匹配快照，无法保证所有卡名、限卡或获取张数完整。</p>
 <h3>保存</h3><p>浏览器按文件位置保存本机数据。换设备、换浏览器或移动文件前请导出全部备份。导入会新增，不会覆盖。</p>
 <h3>数据与许可</h3><p class="desctext"><a href="https://github.com/Fluorohydride/ygopro" target="_blank" rel="noreferrer">YGOPro</a> gframe 组卡模块改自 095d928，GPL v2。<a href="https://ygocdb.com/api" target="_blank" rel="noreferrer">百鸽 API</a> 提供中文卡查与按需在线缩略图。组卡与练习场均使用按需在线卡查。可切为离线，只用本机卡图或卡名。<a href="https://github.com/n1xx1/ocgcore-wasm" target="_blank" rel="noopener">ocgcore-wasm</a> 0.1.7 · <a href="https://github.com/edo9300/ygopro-core" target="_blank" rel="noopener">EDOPro Core</a> · <a href="https://github.com/ProjectIgnis/CardScripts" target="_blank" rel="noopener">Project Ignis 脚本</a> · <a href="https://github.com/ProjectIgnis/BabelCDB" target="_blank" rel="noopener">BabelCDB</a> · <a href="https://ygocdb.com" target="_blank" rel="noopener">百鸽卡查</a> · <a href="https://www.duellinksmeta.com/forbidden-limited-list" target="_blank" rel="noopener">Duel Links Meta</a>。界面与练习部分按 GNU AGPL v3 提供，可读源代码与依赖见配套源码包。</p><details><summary>许可证文本</summary><pre>${esc(wasmLicense+'\n'+license)}</pre></details></div>`)
}

const trapIds=[97268402,511000011,10045474,73642296,59438930,97045737,24508238,33854624,27204311,94145021,34267821]
const trapPractice={
 97268402:['在贤士通召效果发动后连锁，指定贤士。','技能先拿极龙和究极融合。贤士即使检索失败，仍可与白龙同调。'],
 511000011:['等直接攻击的伤害计算。手牌丢弃、墓地除外各能防一次。','极龙攻击守备怪兽造成的贯穿不是直接攻击。保留合适的守备目标，避免先清空对方场面。'],
 10045474:['对方空场时可从手牌发动，试着无效贤士或精灵龙。','无效贤士后仍能用它同调。若对面先盖过泡影，发动关键魔法前注意纵列。'],
 73642296:['连锁能把墓地素材洗回去的究极融合，尝试无效发动。','先做青眼精灵龙能保住一层干扰。后攻能用手牌或场上白龙出极龙时，可先走仪式路线。'],
 59438930:['连锁场上贤士的检索效果，破坏这只协调。','贤士通常仍能检索，问题在于失去协调。提前保留可特殊召唤的真帝王海马，或留好白之少女的复活条件。'],
 97045737:['我方场上有卡时，试着从手牌连锁祈祷或贤士的检索。','技能先调度缺少的组件。对方墓地已有陷阱时，检索被无效的卡还可能被破坏。注意从手发后的属性限制。'],
 24508238:['等青眼究极龙进入墓地，连锁究极融合把它除外。','若凑不齐三只青眼替代素材，优先保留场上的精灵龙与手牌资源。还可改用混沌形态出极龙。'],
 33854624:['我方有怪兽时，试着除外墓地的光或暗属性融合素材。','对方从手牌发动，精灵龙的墓地无效管不到。尽量保留手牌或场上的素材，并留意对方会多出一只怪兽。'],
 27204311:['主要阶段检查对方本回合召唤、特殊召唤是否累计达五只。','技能盖放、反转召唤不计入通常召唤和特殊召唤。先做能无效怪兽效果的白爹，再决定是否继续铺场。'],
 94145021:['抽牌阶段以外，等第一次从主卡组加手成功后找时点。','祈祷可一次拿两张，把最关键的检索放在前面。锁鸟生效后转向已有手牌、场上与墓地的资源。'],
 34267821:['在祈祷发动墓地效果前使用，防止除外。','祈祷已为发动支付的除外不会被撤回。圣枪生效后，混沌形态可改为解放手牌或场上的 8 星怪兽。']
}
function trapOverview(){
 const el=$('trapHint'),id=Number($('trap')?.value),c=C[id]
 if(!el||!c)return
 const [timing,plan]=trapPractice[id]
 el.innerHTML=note('<strong>交坑时点　</strong>'+esc(timing)+'<br><strong>青眼应对　</strong>'+esc(plan))+
 '<details class="rawText"><summary>'+esc(c.name)+' · 查看卡文 '+badge(c)+'</summary><div class="effect">'+esc(c.raw||c.desc)+'</div></details>'
}
let picks=[[],[]],game=null,rec=null,at=0,events=[],zones,selected=[],choices=[],chain=[],deckPeek=false,autoPlace=true,timing='auto'
const chainModes=[['auto','AUTO · 引擎提示的时点'],['all','ON · 所有可用时点'],['skip','OFF · 略过可选连锁']]
const chainLabel=()=>timing==='auto'?'AUTO':timing==='all'?'ON':'OFF'
const placementChoices=[['yes','自动 · 连接怪兽选位置'],['mon','手动选择怪兽区'],['no','每次都选位置']]
const modes=[['solo','空场 · 对方自动过'],['wall','靶场 · 对方通召守卫'],['trap','抗坑 · 对方指定手坑'],['both','双手操控 · 两套卡组']]
let groups=[new Set(),new Set()],markGroup=0
function oddsOpen(reset=false){
 const d=current()
 if(d.main.length<4)return toast('加入至少4张主卡再统计',true)
 if(reset){
  const skillBlue=d.skill==='blue'||d.skill==='master'
  const starters=uniq(d.main).filter(i=>{
    const c=C[i];return (c.type&1&&c.sets.some(s=>(s&4095)===221))||(d.skill==='blue'&&c.type&2&&c.blue)
  })
  const stored=d.odds||[skillBlue?starters:[],skillBlue?[89631139]:[]]
  groups=[0,1].map((k)=>new Set((stored[k]||[]).filter(id=>d.main.includes(id))))
  markGroup=0
 }
 const [a,b]=groups
 const rate=(n,t)=>t?(n*100/t).toFixed(2)+'%':'—'
 const view=n=>{
   const o=opening(d.main,a,b,n)
   function row(t,v){return '<div class="oddsRow"><span>'+t+'</span><div><i style="width:'+rate(v,o.total)+'"></i></div><b class="mono">'+rate(v,o.total)+'</b></div>'}
   return `<section class="panel odds"><div class="spread"><b>${n===4?'先攻 · 4 张':'后攻 · 含第 5 抽'}</b><small>${fmt(o.total)} 种组合</small></div>
   ${row('抽到 A',o.atLeastA)}${row('抽到 B',o.atLeastB)}${row('同时 A、B',o.both)}${row('至少 2 张 A',o.total-o.distribution[0]-o.distribution[1])}
   ${btn('oddsPractice','用命中起手练习',n,'sm',!o.total||(!a.size&&!b.size)||(a.size>0&&b.size>0&&o.both===0)||!!validate(d).issues.length)}</section>`
 }
 const cards=uniq(d.main).map(id=>{
  let g=(a.has(id)?'A':'')+(b.has(id)?'B':'')
  return btn('markOdds',pic(id,'mini')+esc(name(id))+' ×'+qty(d.main,id)+(g?'　'+tag(g,'good'):''),id,groups[markGroup].has(id)?'active':'')
 }).join('')
 const amount=s=>d.main.filter(id=>s.has(id)).length
 const issues=validate(d).issues
 popup('起手率 · '+d.name,`<div class="stack"><div class="spread"><p>主卡 ${d.main.length} 张　·　选中卡名会计入全部同名副本</p>${btn('resetOdds','恢复默认','','sm ghost')}</div>
 <div class="two">${view(4)}${view(5)}</div>
 <div class="row">${[a,b].map((s,i)=>btn('selectOdds',(i?'B':'A')+' 组 · '+amount(s)+' 张',i,i===markGroup?'active':'')).join('')}${btn('clearOdds','清空本组','','ghost sm')+btn('flipOdds','反选','','ghost sm')}</div>
 <div class="pillset oddsPick">${cards}</div>${issues.length?note('卡组尚未通过检查，仍可统计。'+esc(issues[0]),'warn'):''}
 <small>按实体张数不放回精确计算。A 和 B 可重叠，一张卡可同时满足两组。「命中起手」保证每个非空组至少一张，再随机打乱手牌顺序。它只统计抽到卡的概率，不保证通过对方干扰或最终展开成功。</small>
 ${(d.skill==='blue'||d.skill==='master')?note('青眼默认 A 为可展示的起手，B 为青眼白龙。可以按自己的启动条件改选。'):''}</div>`,btn('close','完成','','primary'),true)
}
function changeOdds(op,id){
 const d=current(),group=groups[markGroup]
 if(op==='resetOdds'){delete d.odds;persist();return oddsOpen(true)}
 if(op==='selectOdds')markGroup=id
 if(op==='markOdds')group.has(id)?group.delete(id):group.add(id)
 if(op==='clearOdds')group.clear()
 if(op==='flipOdds')groups[markGroup]=new Set(uniq(d.main).filter(n=>!group.has(n)))
 d.odds=groups.map(x=>[...x]);persist();oddsOpen()
}
function oddsPractice(n){
 const hand=drawMatching(current().main,groups[0],groups[1],n)
 if(!hand)return toast('没有同时满足两个条件的起手',true)
 configDialog()
 if(!$('first'))return
 $('first').value=n===5?'1':'0';picks[0]=hand;renderPicks()
}

function configDialog(){
 const d=current(),issues=validate(d).issues
 if(issues.length){popup('请先调整卡组',note(issues.map(esc).join('<br>'),'err'),btn('go','查看卡组','edit','primary'));return}
 picks=[[],[]]
 popup('练习设置',`<div class="stack"><div class="row"><b>${esc(d.name)}</b>${tag(skillName(d),'good')}${tag(d.main.length+' ＋ '+d.ex.length)}</div>
 <div class="two">${field('先后攻',select('first',[[0,'我方先攻'],[1,'我方后攻']],0))}${field('练习模式',select('mode',modes,'solo'))}</div>
 <div id="opponent"></div>
 <div id="picks0"></div><div id="picks1"></div>
 <details><summary>窗口、技能与随机设置</summary><div class="two mt">${field('自方连锁',select('auto',chainModes,timing))}${field('选择格子',select('place',placementChoices,placeMode))}${field('青眼②检索口径',select('strict',[['no','包含记述白龙的魔陷'],['yes','仅明确记述青眼系列']],'no'))}${field('随机种子（可留空）',input('seed','','固定牌序','number'))}</div></details>
 <small>仅本地操控。后攻第5张在抽牌阶段取得。靶场会在对方首个主要阶段通召一只守卫。抗坑模式由你决定对方何时交手坑。</small></div>`,btn('close','取消')+btn('start','开始练习','','primary'),true)
 setMode()
}
function setMode(){
 const mode=$('mode').value
 picks[1]=[]
 $('opponent').innerHTML=mode==='trap'?field('对方起手保证有这张卡',select('trap',trapIds.map(i=>[i,name(i)]),97268402)):mode==='both'?field('对方卡组（同一人操控）',select('opp',decks.map(x=>[x.id,x.name]),decks.find(x=>x.id!==active)?.id||active)):mode==='wall'?field('训练靶 · 对方会通常召唤',select('wall',[91152256,15025844,43096270,14898066].map(i=>[i,name(i)+'　'+stats(C[i])]),91152256)):''
 if(mode==='trap'){
  $('opponent').insertAdjacentHTML('beforeend','<div id="trapHint" class="mt"></div>')
  trapOverview()
 }
 renderPicks()
}
function pickDeck(p){return p?decks.find(d=>d.id===$('opp')?.value)||current():current()}
function renderPicks(){
 let second=+$('first').value
 for(let p=0;p<2;p++){
 let a=pickDeck(p).main,cap=4+(p===second?0:1)
 picks[p]=picks[p].slice(0,cap)
 $('picks'+p).innerHTML=p&&$('mode').value!=='both'?'':`<div class="panel"><div class="spread mb"><b>${p?'对方':'我方'}指定手牌 · ${picks[p].length}/${cap}</b>${btn('resetPick','清空',p,'sm ghost')}</div><div class="pillset">${uniq(a).map(id=>btn('pick',pic(id,'mini')+esc(name(id))+(qty(a,id)>1?' ×'+qty(a,id):''),p+':'+id,qty(picks[p],id)?'active':'',picks[p].length>=cap||qty(picks[p],id)>=qty(a,id))).join('')}</div><div class="pillset mt">${picks[p].map((id,i)=>btn('unpick',(i===4?'第5抽 · ':'')+esc(name(id))+' ×',p+':'+i,'active')).join('')||'<small>点卡名固定，空位随机补齐。</small>'}</div></div>`
 }
}
function rng(seed){let x=seed>>>0;return ()=>{x=(Math.imul(x,1664525)+1013904223)>>>0;return x/4294967296}}
function order(ids,first,roll){
 let a=ids.slice()
 for(let n of first){let i=a.indexOf(n);if(i<0)throw Error('指定卡不在该卡组');a.splice(i,1)}
 for(let i=a.length-1;i>0;i--){let j=Math.floor(roll()*(i+1));[a[i],a[j]]=[a[j],a[i]]}
 return first.concat(a)
}
function start(quick){
 let d=current(),v=validate(d).issues
 if(v.length)return configDialog()
 const me=quick?0:+$('first').value,mode=quick?'solo':$('mode').value,opp=mode==='both'?pickDeck(1):blank()
 if(mode==='both'&&validate(opp).issues.length)return toast('对方卡组未通过当前检查，请更换',true)
 let pin=quick?[[],[]]:clone(picks)
 if(mode==='wall')pin[1]=[+$('wall').value]
 if(mode==='trap'){pin[1]=[+$('trap').value];opp.main[0]=pin[1][0];opp.name='手坑 · '+name(pin[1][0])}
 const sd=(!quick&&$('seed').value?int($('seed').value,4294967295,1):1+Math.floor(Math.random()*4294967000))
 const roll=rng(sd)
 if(me)pin.reverse()
 const pair=me?[opp,d]:[d,opp]
 const setup={seed:sd,me,mode,lp:pair.map(x=>x.skill==='lp'?5000:4000),main:pair.map((x,p)=>order(x.main,pin[p],roll)),ex:pair.map(x=>x.ex.slice()),skills:pair.map(x=>x.skill),custom:pair.map(x=>clone(x.custom)),names:pair.map(x=>x.name),strictField:!quick&&$('strict').value==='yes',wall:mode==='wall'?+$('wall').value:0,fast:(quick?placeMode:$('place').value)!=='no',placement:quick?placeMode:$('place').value,timing:quick?timing:$('auto').value,skip:(quick?timing:$('auto').value)==='skip',pin}
 launch({title:d.name,setup,steps:[]})
}
const phases={1:'抽牌',2:'准备',4:'主要',8:'战斗开始',16:'战斗',32:'伤害步骤',64:'伤害计算',128:'战斗',256:'主要2',512:'结束'}
const locs={1:'牌组',2:'手牌',4:'怪兽区',8:'魔陷区',16:'墓地',32:'除外',64:'额外',128:'素材'}
const pos={1:'正面攻击',2:'盖放攻击',4:'正面守备',8:'里侧守备'}
const hints={500:'解放怪兽',501:'丢弃手牌',502:'破坏卡片',503:'除外卡片',504:'送去墓地',505:'返回手牌',506:'加入手牌',507:'回到牌组',508:'通常召唤',509:'特殊召唤',510:'盖放卡片',511:'选择融合素材',512:'选择同调素材',513:'选择超量素材',514:'选择表侧卡片',515:'选择里侧卡片',516:'选择攻击表示怪兽',517:'选择守备表示怪兽',521:'选择代替破坏的卡',522:'选择表侧攻击表示',523:'选择表侧守备表示',524:'选择里侧攻击表示',525:'选择里侧守备表示',518:'选择装备卡',519:'去除超量素材',520:'转移控制权',526:'展示卡片',527:'放到场上',528:'改变表示形式',531:'选择祭品',532:'去除素材',533:'选择连接素材',549:'选择攻击对象',550:'选择效果',551:'选择对象',555:'选择效果',556:'选择先结算的效果',560:'选择卡片',561:'选择表示形式',701:'技能 · 展示手牌',702:'技能 · 将手牌放回牌组',703:'技能 · 从牌组加入手牌',704:'技能 · 从牌组盖放魔陷',705:'技能 · 选择要转表示形式的对手怪兽',706:'技能 · 选择调整等级的怪兽',707:'命运抽卡 · 选择要抽取的牌',708:'技能 · 选手牌送墓',709:'技能 · 从牌组送墓'}
const loc=c=>!c?'':(locs[c.location]||'')+([4,8].includes(c.location)?(c.sequence===5?(c.location===8?'·场地':'·额外左'):c.sequence===6?'·额外右':c.sequence):'')
const me=()=>rec.setup.me
const who=p=>p===me()?'我方':'对方'
const sk=p=>rec.setup.skills[p]
function skillTitle(id){
 if(!rec)return '技能'
 let i=id-skillId,p=Math.floor(i/10)
 return sk(p)==='custom'?rec.setup.custom[p].name+' '+(i%10?'②':'①'):skills[sk(p)]?.[2][i%10]||'技能'
}
function stepLog(msg){
 const a=msg,code=a.code||a.card
 switch(a.type){
 case T.NEW_TURN:events.push('回合 '+game.ui.round+' · '+who(a.player));chain=[];break
 case T.NEW_PHASE:if(a.phase===4||a.phase===8||a.phase===512)events.push(phases[a.phase]+'阶段');break
 case T.DRAW:events.push(who(a.player)+'抽卡 · '+(a.player===me()||deckPeek||rec.setup.mode==='both'?a.drawn.map(x=>name(x.code)).join('、'):a.drawn.length+' 张'));break
 case T.SUMMONING:events.push('通召 · '+name(code));break
 case T.FLIPSUMMONING:events.push('反转召唤 · '+name(code));break
 case T.SPSUMMONING:events.push('特召 · '+name(code));break
 case T.CHAINING:chain.push(code);events.push('C'+chain.length+' · '+name(code));break
 case T.CHAIN_SOLVED:chain.pop();break
 case T.CHAIN_END:chain=[];break
 case T.CHAIN_NEGATED:events.push('发动被无效');break
 case T.CHAIN_DISABLED:events.push('效果被无效');break
 case T.MOVE:if(a.to?.location&&a.from?.location!==a.to.location&&!isSkill(code))events.push(who(a.to.controller)+' · '+(a.to.controller!==me()&&!deckPeek&&rec.setup.mode!=='both'&&(a.to.location===2||a.to.location===1||a.to.position&10)?'卡片':name(code))+' → '+loc(a.to));break
 case T.DAMAGE:events.push(who(a.player)+'受到 '+a.amount+' 伤害');break
 case T.RECOVER:events.push(who(a.player)+'回复 '+a.amount+' LP');break
 case T.HINT:if(a.hint_type===202)events.push('发动技能 · '+skillTitle(Number(a.hint&0xffffffffn)));break
 case T.ATTACK:events.push(who(a.card.controller)+(a.target?'发动攻击':'直接攻击'));break
 case T.POS_CHANGE:events.push(name(code)+' → '+pos[a.position]);break
 case T.CONFIRM_CARDS:events.push('展示 · '+a.cards.map(x=>name(x.code)).join('、'));break
 case T.WIN:events.push(a.player===2?'平局':who(a.player)+'获胜')
 }
}
const msg=()=>game?.ui.prompt
const kindOf=m=>T[m?.type]
const serialize=o=>JSON.stringify(o,(_,v)=>typeof v==='bigint'?String(v):v)
function places(m){
 let arr=[]
 for(let p of [0,1])for(let l of [4,8])for(let i of (l===4?[1,2,3,5,6]:[1,2,3,5,6,7])){
 let b=(p===m.player?0:16)+(l===8?8:0)+i
 if(!((m.field_mask>>>b)&1))arr.push({player:p,location:l,sequence:i})
 }
 return arr
}
function automation(m){
 if(!m||game.ui.winner!==null)return null
 let a=rec.setup,other=m.player!==me()&&a.mode!=='both'
 if(m.type===T.SELECT_CHAIN&&!m.forced){
 // The core counts relevant responses separately from free-chain actions.
 // The simulated opponent's hand trap is always a manual decision.
 const skip=!other&&(timing==='skip'||timing==='auto'&&!m.spe_count&&!chain.length)
 if(!m.selects.length||other&&a.mode!=='trap'||skip)return {type:R.SELECT_CHAIN,index:null}
 }
 if(m.type===T.SELECT_IDLECMD&&other){
 if(a.mode==='wall'&&game.ui.round<=2&&m.summons.some(x=>x.code===a.wall))return {type:R.SELECT_IDLECMD,action:0,index:m.summons.findIndex(x=>x.code===a.wall)}
 if(m.to_ep)return {type:R.SELECT_IDLECMD,action:7,index:null}
 }
 if(m.type===T.SELECT_PLACE&&m.count===1&&(autoPlace||other&&a.mode==='wall')){
 const v=places(m),monster=v.some(x=>x.location===4),link=!!(C[game.ui.hint]?.type&67108864)
 if(v.length>1&&monster&&!other&&(placeMode==='mon'||link))return null
 if(v.length)return {type:R.SELECT_PLACE,places:[v.find(x=>x.sequence===2)||v[0]]}
 }
 return null
}
function tick(r){
 if(r?.type===R.ANNOUNCE_RACE)r={...r,races:r.races.map(BigInt)}
 const prev=msg()
 if(prev?.type===T.SELECT_IDLECMD&&r?.action===1)summonTarget=prev.special_summons[r.index]?.code||null
 if(prev?.type===T.SELECT_CARD&&game.ui.hint===509&&r?.indicies?.length===1){
  const a=prev.selects[r.indicies[0]]
  if(a?.location===64)summonTarget=a.code
 }
 let result=game.step(r)
 if(result.retry)throw Error('当前选择不满足条件，请更换对象、素材或数量')
 attackTarget=msg()?.type===T.SELECT_CARD&&(game.ui.hint===549||r?.type===R.SELECT_BATTLECMD&&r.action===1||prev?.type===T.SELECT_YESNO&&Number(prev.description)===30&&r?.yes)
 if(idleRequest()||result.log.some(a=>a.type===T.SPSUMMONING))summonTarget=null
 const win=result.log.find(a=>a.type===T.WIN)
 for(const a of result.log)if(a.type!==T.WIN)stepLog(a)
 if(win)stepLog(win)
}
function autoRun(){
 let list=[]
 for(let i=0;i<120;i++){
  let a=automation(msg());if(!a)return list
  list.push(a);tick(a)
 }
 throw Error('自动步骤已暂停')
}
function fresh(){
 if(game)game.close()
 clearDraft();stageKey='';summonTarget=null;attackTarget=false
 events=[];chain=[];game=createEngine(core,C,S,rec.setup,makeScript);tick(null)
}
function launch(r,pos=0){
 close();rec=clone(r);at=0;selected=[];stageKey='';shownCard=0;attackGesture=null
 placeMode=rec.setup.placement||(rec.setup.fast?'yes':'no');autoPlace=placeMode!=='no';timing=chainModes.some(([v])=>v===rec.setup.timing)?rec.setup.timing:rec.setup.skip?'skip':'all'
 fresh()
 if(!rec.begin)rec.begin=autoRun();else for(const x of rec.begin)tick(x)
 at=0
 for(;at<pos;at++)for(let a of rec.steps[at].list)tick(a)
 route='play';nav();play();window.scrollTo(0,0)
}
function perform(r,label){

 try{tick(r);let list=[clone(r),...autoRun()];rec.steps.splice(at,Infinity,{list,label});at++;selected=[];play()}
 catch(e){rewind(at);toast(e.message,true)}
}
function rewind(n){
 n=Math.max(0,Math.min(n,rec.steps.length))
 selected=[];
 try{
 if(n<=at){fresh();for(const a of rec.begin)tick(a);at=0}
 while(at<n){for(let a of rec.steps[at].list)tick(a);at++}
 play()
 }catch(e){toast('无法重现该步骤：'+e.message,true);play()}
}
function nextStep(){
 if(at>=rec.steps.length)return
 try{for(const r of rec.steps[at].list)tick(r);at++;selected=[];play()}
 catch(e){rewind(at);toast(e.message,true)}
}
function reDeal(){
 let a=clone(rec.setup);a.seed=Math.floor(Math.random()*4000000000)+1
 let roll=rng(a.seed)
 a.main=a.main.map((x,i)=>order(x,(i!==a.me&&['trap','wall'].includes(a.mode))?a.pin?.[i]||[]:[],roll))
 launch({setup:a,steps:[],title:rec.title})
}

const cnPrompts={
12381100:['使用原版青眼究极龙融合','使用三只青眼怪兽融合','无效发动并破坏','离场后特殊召唤'],
59822133:['无效墓地发动','解放自身换光龙同调'],62089826:['破坏己方怪兽','复活或从手牌特召白龙','从牌组盖相关魔陷'],
54332792:['从手特召','给光协调调星','从牌组送墓','等级提高1','等级降低1'],
80326401:['弃一张，拿协调和魔陷','除外并装备额外青眼'],71143015:['是否追加破坏对手的表侧卡？'],
17947697:['放置真之光','从墓地特召自己','特召白龙或1星光协调'],89604813:['无效场上发动','复活光属性龙族'],42097666:['调度光之灵堂','特召青眼怪兽','拿到手中或送墓'],
17725109:['守备特召青眼','用青眼融合召唤'],43219114:['破坏对方场上的卡','仪式召唤'],8240199:['检索光协调','从牌组拉青眼'],16699558:['无效对手全部表侧卡','拉通常怪兽并加攻'],11443677:['盖回一张陷阱'],30576089:['特召自己','弹回手牌'],97045737:['无效检索','从手牌发动圣王','圣王生效后不能发动暗、水、炎属性怪兽效果'],
97268402:['直到回合结束，无效对方一只效果怪兽的效果'],10045474:['发动无限泡影'],24508238:['除外对手墓地的一张卡'],33854624:['除外并特殊召唤','结束阶段检索龙族'],27204311:['尽可能解放场上的表侧怪兽'],94145021:['双方本回合不能再从主卡组加手','锁鸟的加手限制生效中'],34267821:['特殊召唤','本回合不能除外卡片','圣枪的除外限制生效中']}
function desc(n){
 if(n==null)return ''
 let id=Number(BigInt(n)>>20n),i=Number(BigInt(n)&1048575n)
 if(isSkill(id))return '是否使用「'+skillTitle(id)+'」替换本次通常抽牌？'
 return cnPrompts[id]?.[i]||C[id]?.strs?.[i]||({30:'是否重选攻击对象？',31:'是否直接攻击？',200:'是否继续？',221:'是否发动可选效果？',1160:'发动效果',1170:'发动卡片',1190:'特殊召唤'})[i]||''
}
function placeName(a){return who(a.player)+' · '+(a.location===4?(a.sequence>4?'额外怪兽区 '+(a.sequence===5?'左':'右'):'怪兽区 '+a.sequence):(a.sequence===5?'场地魔法区':'魔陷区 '+a.sequence))}
// Each shortcut points back to the existing response for this exact physical card.
// A duplicate in hand must not light up a copy on the field or in the other hand.
const byLocation=new Map()
function linkCard(source,op,index,label){
 if(!source?.location||source.sequence==null)return
 const key=[source.controller,source.location,source.sequence].join(':')
 if(!byLocation.has(key))byLocation.set(key,[])
 byLocation.get(key).push({op,index,label,code:source.code})
}
function linked(p,l,i){
 return (byLocation.get([p,l,i].join(':'))||[]).filter(x=>x.code===zones[p][l][i]?.code)
}
function choice(r,t,sub='',code=0,cls='',off=false,source=null){
 const n=choices.push({r,label:t+(sub?' · '+sub:''),code,source,sub,off,title:t})-1
 if(!off&&source)linkCard(source,'act',n,t)
 const preview=r.position&10?backFace():code&&C[code]?pic(code,'mini'):''
 const el=btn('act',preview+'<span>'+esc(t)+'</span>'+(sub?'<small>'+esc(sub)+'</small>':''),n,'choice '+cls,off)
 return r.position?el.replace('<button ','<button data-pos="'+r.position+'" '):el
}
function multi(i,c,sub=''){
 let on=selected.includes(i)
 linkCard(c,'multi',i,(on?'取消选择 · ':'选中 · ')+name(c.code))
 return btn('multi',pic(c.code,'mini')+esc((on?'✓ ':'')+name(c.code))+'<small>'+esc(who(c.controller)+' · '+loc(c)+sub)+'</small>',i,'choice '+(on?'active':''))
}

// Decisions stay in the engine's current state until the player confirms.
// Neither previewing a card nor inspecting the field writes a route step.
const idleRequest=()=>[T.SELECT_IDLECMD,T.SELECT_BATTLECMD].includes(msg()?.type)
const controlSeat=()=>rec.setup.mode==='both'?game.ui.turn:me()
const revealHand=p=>p===controlSeat()||deckPeek||(msg()?.player===p&&rec.setup.mode==='both')
let picking=null, folded=false, shownCard=0, displayedSeat=null, placeMode='yes',stageKey=''
let tray=null,pileChoice=null,scrollOffset=0,summonTarget=null,attackTarget=false
function clearDraft(){
 picking=null;selected=[];folded=false;tray=null;pileChoice=null;scrollOffset=0
}
function concealedChoice(a){
 if(!a||deckPeek||a.controller===controlSeat())return false
 // The training partner can choose its own response without turning over
 // any other private cards or exposing their names on the table.
 if(a.controller===msg()?.player&&[T.SELECT_CHAIN,T.SELECT_EFFECTYN].includes(msg().type))return false
 const c=zones[a.controller]?.[a.location]?.[a.sequence]||a
 return !!(c.position&10)&&[4,8,32].includes(a.location)||a.location===2&&!revealHand(a.controller)
}
function previewCode(x){
 return x&&!concealedChoice(x.card)?x.card.code:0
}
function focusEntry(){
 if(!tray)return null
 return tray.entries.find(e=>tray.single?e.index===picking:e.index===selected.at(-1))
}
function locationLabel(a){
 return who(a.controller)+' · '+(loc(a)||'卡片')
}
function optionStats(a){
 const c=C[a.code]
 if(!c||!(c.type&1))return ''
 const field=a.location===4?zones[a.controller][4][a.sequence]:null
 const v=(c.lv&255)
 return c.type&67108864?'L'+v:c.type&8388608?'阶 '+(field?.rank||v):'★'+(field?.level||v)
}
function optionCard(x,n){
 const a=x.card,on=isMarked(x,picking,selected),id=previewCode(x),hidden=!id
 const title=hidden?(a.location===2?'未知手牌':'里侧卡片'):name(id)
 const defense=a.location===4&&!!((zones[a.controller]?.[4]?.[a.sequence]?.position??a.position)&12)
 const stat=hidden?'':optionStats(a)
 const amount=!hidden&&a.amount?(a.amount&65535)+(a.amount>>>16?' / '+(a.amount>>>16):''):''
 const detail=!hidden&&(tray.chain||tray.pile)&&desc(a.description)
 const repeat=tray.entries.some(y=>y!==x&&locationKey(y.card)===locationKey(a))
 const origin=locationLabel(a)
 const extra=repeat?(detail||'效果 '+(tray.entries.filter(y=>locationKey(y.card)===locationKey(a)).indexOf(x)+1)):''
 const label=title+'　'+origin+(extra?'　'+extra:'')
 const tick=on?'<b>✓'+(tray.single?'':(selected.indexOf(x.index)+1))+'</b>':''
 const img=hidden?backFace():pic(id,'option')
 return `<button type="button" class="candidate ${on?'picked':''} ${a.controller===me()?'friendly':'opposing'} ${defense?'horizontal':''}" data-op="${x.op}" data-v="${x.index}" data-ix="${n}" data-zone="${locationKey(a)}" ${hidden?'':'data-inspect="'+id+'"'} aria-label="${esc(label)}" title="${esc(label)}" aria-pressed="${on}">
  <span class="optionPic">${img}${stat?'<i>'+esc(stat)+'</i>':''}${tick}</span>
  <b>${esc(title)}</b><small>${esc(origin)}${amount?'　'+amount:''}</small>${extra?'<em>'+esc(extra)+'</em>':''}
 </button>`
}
function chainNote(){
 if(!chain.length)return ''
 return '<div class="chainFlow" aria-label="当前连锁">'+chain.map((x,i)=>'<span><b>C'+(i+1)+'</b> '+esc(name(x))+'</span>').join(' → ')+'</div>'
}
function choiceInfo(){
 const x=focusEntry(),id=previewCode(x),c=C[id]
 if(!c)return ''
 const effect=desc(x.card.description)||trait(c)
 return `<button data-op="refDetail" data-v="${id}" class="pickDetail"><span><b>${esc(name(id))}</b><small>${esc(effect)} ${c.type&1?esc(stats(c)):''}　详情 ↗</small></span><span class="mobileEffect">${esc(c.raw||c.desc||'')}</span></button>`
}
function tally(m){
 const {sequential,undo,count,min,sort,fixed}=tray
 const material=materials[game.ui.hint]
 const names=undo.map(x=>previewCode(x)?name(x.card.code):'里侧卡片')
 const fixedNames=fixed.map(a=>concealedChoice(a)?'里侧卡片':name(a.code))
 const pinned=names.concat(fixedNames)
 const what=material?'素材':'已选'
 let progress=''
 if(material&&summonTarget&&C[summonTarget]){
  const to=C[summonTarget],rating=to.lv&255
  progress='<span class="toSummon">'+esc(optionStats({code:summonTarget})+' '+name(summonTarget))+'</span>'
  if(material==='连接'&&to.type&67108864&&rating>0&&rating<=8){
   const n=pinned.length
   // Each selected monster contributes at least 1. A Link monster can
   // also contribute its rating, as decided by the summoning procedure.
   progress+='<span class="linkGauge" aria-label="已选 '+n+' 张，连接值 '+rating+'">'+Array.from({length:rating},(_,i)=>'<i class="'+(i<n?'lit':'')+'"></i>').join('')+'</span>'
  }
 }
 if(!tray.single){
  const amount=m.type===T.SELECT_SUM?'目标数值 '+m.amount+'　':''
  const need=min===count||sort?count+' 张':min?'需 '+min+'–'+count+' 张':'最多 '+count+' 张'
  progress+='<b class="pickCount">'+amount+'已选 '+selected.length+' / '+need+'</b>'
 }else if(sequential){
  const total=m.max===m.min&&m.max>1&&m.max>=undo.length+1?m.max:null
  const n=pinned.length
  progress+='<b class="pickCount">'+(total?'已选 '+n+' / '+total:'第 '+(n+1)+' 张')+'</b>'
 }
 if(!progress&&!pinned.length)return ''
 return '<div class="materialProgress">'+progress+(pinned.length?'<span class="taken" title="'+esc(pinned.join('、'))+'">'+what+'　'+esc(pinned.join('、'))+'</span>':'')+'</div>'
}
function trayButtons(){
 const m=msg()
 let controls='',commit=''
 if(tray.pile)controls=btn('dismissPile','取消','','ghost')
 if(tray.chain&&!m.forced)controls=btn('act',chain.length?'不连锁':'不发动',choices.findIndex(c=>c.r.index===null),'ghost')
 if(!tray.pile&&!tray.chain){
  // The response at a given index is supplied by ask(). Never synthesize
  // an extra "cancel" for a forced target or a mandatory trigger.
  choices.forEach((c,i)=>{
   if(c.source)return
   const submit=Array.isArray(c.r.order)||Array.isArray(c.r.indicies)&&i===0&&!tray.single
   if(submit)commit=btn('act',esc(c.title),i,'primary',c.off)
   else if(c.r.index===null&&m.can_finish){
    if(picking===null)commit=btn('act','完成选择',i,'primary',c.off)
   }else controls+=btn('act',esc(c.title),i,'ghost',c.off)
  })
 }
 if(tray.undo.length){
  const undo=tray.undo.at(-1)
  controls+=btn('act',materials[game.ui.hint]?'撤回素材':'撤回上张',undo.index,'ghost')
 }
 if(tray.single&&!commit){
  const label=tray.chain?'发动效果':tray.pile?.label==='发动效果'?'发动效果':'确认'
  commit=btn('confirmOne',label,'','primary',!isDraftValid(tray,picking))
 }
 return controls+commit
}
function renderTray(k,caption){
 const m=msg(),p=m.player
 const title=tray.pile?.label|| (tray.chain?(m.forced?'选择必须发动的效果':chain.length?'要连锁发动卡片或效果吗？':'要发动卡片或效果吗？'):caption)
 const body=tray.entries.map(optionCard).join('')||'<span class="noCards">没有更多候选卡</span>'
 const role=tag(who(p)+(tray.chain?'响应':'选择'),p===me()?'good':'warn')
 const chainInfo=tray.chain?chainNote():''
 return `<section class="decision pickTray" role="region" aria-label="${esc(title)}" data-request="${tray.pile?'PILE_ACTION':k}" data-mode="${tray.single?'single':'multi'}">
  <div class="trayHeader"><div class="trayCaption"><strong>${esc(title)}</strong>${role}</div>${tally(m)}${chainInfo}${btn('foldDecision','看场地','','sm ghost')}</div>
  <div class="pickScroller"><button class="slidePick prev" data-op="slidePick" data-v="-1" aria-label="向左翻看">‹</button><div class="optionRow" role="group" aria-label="候选卡">${body}</div><button class="slidePick next" data-op="slidePick" data-v="1" aria-label="向右翻看">›</button></div>
  <div class="responseRow">${trayButtons()}</div>
 </section>${choiceInfo()}`
}
function effectConfirm(m){
 const id=m.code||Number(BigInt(m.description||0)>>20n),card=C[id]
 const hint=desc(m.description)||'是否执行当前效果？'
 const yn=m.type===T.SELECT_EFFECTYN
 const title=yn?'发动'+who(m.controller)+loc(m)+'「'+name(id)+'」的效果吗？':hint
 const extra=yn&&hint!=='是否发动可选效果？'?'<b>'+esc(hint)+'</b>':''
 const info=card?`<div class="triggerText"><button class="effectPic" data-op="refDetail" data-v="${id}" aria-label="查看卡片详情">${pic(id,'big')}</button><div>${extra}<p>${esc(card.raw||card.desc||'')}</p></div></div>`:''
 const answer=v=>choices.findIndex(a=>a.r.yes===v)
 return chainNote()+'<div class="effectQuestion">'+esc(title)+'</div>'+info+'<div class="choices yesNo">'+btn('act',yn?'否 · 放弃':'否',answer(false),'ghost')+btn('act',yn?'是 · 发动':'是',answer(true),'primary')+'</div>'
}
function positionConfirm(m){
 const options=choices.map(({r},i)=>{
  const on=picking===i,img=r.position&10?backFace():pic(m.code,'mini')
  return `<button class="choice ${on?'picked':''}" data-op="choosePos" data-v="${i}" data-pos="${r.position}" aria-pressed="${on}"><span class="posImage">${img}</span><span>${esc(pos[r.position])}</span></button>`
 }).join('')
 return '<div class="posName">'+esc(name(m.code))+'</div><div class="choices positionOptions">'+options+'</div>'+btn('confirmOne','确认','','primary posCommit',picking===null)
}
function normalDecision(k,caption,prefix,body,end){
 const m=msg(),p=m.player,role=tag(who(p)+'操作',p===me()?'good':'warn')
 const place=k==='SELECT_PLACE'||k==='SELECT_DISFIELD'
 const attacking=k==='SELECT_CARD'&&attackTarget
 tray=decisionModel(k,m,choices,pileChoice,attacking)
 if(idleRequest()&&!tray)return ''
 if(attacking)caption='选择攻击对象'
 if(tray?.pile)caption=tray.pile.label
 if(tray?.chain)caption='连锁确认'
 const label=esc(caption)
 const head='<div class="decisionTitle"><strong>'+label+'</strong>'+role+'</div>'
 if(place||attacking){
  const controls=prefix?'<div class="boardResponses">'+prefix+'</div>':''
  return '<div class="decision onBoard" data-request="'+k+'"><div class="cue">'+head+'<small>'+(place?'点亮起的空格':'点攻击目标')+'</small></div>'+controls+'</div>'
 }
 if(folded)return btn('foldDecision','返回选择　'+label,'','primary reopenDecision')
 if(tray)return renderTray(k,caption)
 const compact=['SELECT_EFFECTYN','SELECT_YESNO','SELECT_POSITION','SELECT_OPTION'].includes(k)
 const content=k==='SELECT_POSITION'?positionConfirm(m):k==='SELECT_EFFECTYN'||k==='SELECT_YESNO'?effectConfirm(m):chainNote()+'<div class="choices">'+prefix+body+end+'</div>'
 return `<section class="decision windowReq ${compact?'compact':''}" role="region" data-request="${k}"><div class="reqTitle">${head}${btn('foldDecision','看场地','','sm ghost')}</div>${content}</section>`
}


function closeCardMenu(){
 const menu=$('cardMenu')
 if(menu){menu.hidden=true;menu.replaceChildren()}
 document.querySelectorAll('.duel .armed').forEach(x=>x.classList.remove('armed'))
}
function menuAt(anchor,inner){
 closeCardMenu()
 const menu=$('cardMenu')
 if(!menu||!anchor)return
 anchor.classList.add('armed')
 menu.innerHTML=inner
 menu.hidden=false
 const r=anchor.getBoundingClientRect(),pad=9,w=menu.offsetWidth,h=menu.offsetHeight
 let x=r.left+(r.width-w)/2,y=r.top-h-pad
 if(y<52){y=r.bottom+pad}
 if(y+h>innerHeight-6||anchor.closest('.arena')&&Math.max(r.left,innerWidth-r.right)>w+20){
  x=r.right+w+14<innerWidth?r.right+pad:r.left-w-pad
  y=r.top+(r.height-h)/2
 }
 menu.style.left=Math.round(Math.max(7,Math.min(innerWidth-w-7,x)))+'px'
 menu.style.top=Math.round(Math.max(8,Math.min(innerHeight-h-8,y)))+'px'
}
function moveItems(access){
 return access.map((x,i)=>{
  const a=choices[x.index],r=a?.r
  const text=x.label.split(' · ')[0]
  let move=text==='通召'?'通常召唤':text==='盖怪兽'||text==='盖魔陷'?'盖放':text
  if(text==='发动')move='发动效果'
  if(text==='变更表示'&&a?.source?.location===4){
   const s=a.source,c=zones[s.controller][4][s.sequence]
   move=c?.position===1?'变为守备表示':'变为攻击表示'
  }
  const sub=access.filter(v=>v.label===x.label).length>1?(a?.sub||'效果 '+(i+1)):''
  return `<button data-op="cardMove" data-action="${r?.action??'pick'}" data-v="${x.op}:${x.index}" class="moveItem ${move.includes('攻击')?'sword':''}"><span>${esc(move)}</span>${sub?'<small>'+esc(sub)+'</small>':''}</button>`
 }).join('')
}
function rememberRow(){
 const row=document.querySelector('.pickTray .optionRow')
 if(row)scrollOffset=row.scrollLeft
}
function sizeRow(){
 const row=document.querySelector('.pickTray .optionRow')
 if(!row)return
 row.scrollLeft=scrollOffset
 const update=()=>{
  scrollOffset=row.scrollLeft
  const end=row.scrollWidth-row.clientWidth
  row.previousElementSibling.disabled=row.scrollLeft<2
  row.nextElementSibling.disabled=row.scrollLeft>=end-2
  row.parentElement.classList.toggle('fits',end<2)
 }
 row.addEventListener('scroll',update,{passive:true})
 row.addEventListener('wheel',ev=>{
  if(ev.ctrlKey||ev.shiftKey||Math.abs(ev.deltaX)>=Math.abs(ev.deltaY)||row.scrollWidth<=row.clientWidth)return
  ev.preventDefault()
  row.scrollLeft+=ev.deltaY*(ev.deltaMode?22:1)
 },{passive:false})
 let drag=null
 row.addEventListener('pointerdown',ev=>{
  if(ev.pointerType!=='mouse'||ev.button!==0||!ev.isPrimary)return
  drag={x:ev.clientX,s:row.scrollLeft,id:ev.pointerId}
 })
 row.addEventListener('pointermove',ev=>{
  if(!drag||ev.pointerId!==drag.id)return
  if(!(ev.buttons&1)){drag=null;return}
  const d=drag.x-ev.clientX
  if(!drag.active&&Math.abs(d)<7)return
  if(!drag.active){row.setPointerCapture(ev.pointerId);drag.active=true}
  row.scrollLeft=drag.s+d
 })
 row.addEventListener('pointerup',ev=>{
  if(drag?.active)blockedTap={until:performance.now()+360,x:ev.clientX,y:ev.clientY}
  drag=null
 })
 row.addEventListener('pointercancel',()=>{drag=null})
 row.addEventListener('dragstart',e=>e.preventDefault())
 update()
}
function afterPick(scrollTo=false){
 if($('toast')?.textContent.startsWith('最多选择 '))$('toast').className=''
 rememberRow();folded=false
 const focus=focusEntry(),sel=previewCode(focus)
 if(sel)shownCard=sel
 const keyboard=document.activeElement?.matches('.candidate:focus-visible,.positionOptions button:focus-visible')
 play()
 const current=document.querySelector('.pickTray .picked[data-v="'+(tray?.single?picking:selected.at(-1))+'"],.positionOptions .picked')
 if(scrollTo&&current)current.scrollIntoView({block:'nearest',inline:'nearest'})
 if(keyboard)current?.focus({preventScroll:true})
}
function markSingle(ix,fromTable=false){
 if(!tray?.single||!tray.entries.some(e=>e.index===ix))return
 picking=picking===ix?null:ix
 afterPick(fromTable)
}
function chooseMulti(ix,fromTable=false){
 const m=msg()
 if(tray&&!tray.entries.some(e=>e.op==='multi'&&e.index===ix))return
 if(!selected.includes(ix)&&!m?.select_max&&m?.max&&selected.length>=m.max)return toast('最多选择 '+m.max+' 张，点已选卡可以取消')
 selected=selected.includes(ix)?selected.filter(i=>i!==ix):selected.concat(ix)
 afterPick(fromTable)
}
function stageFromTable(p,l,i){
 const matches=tray.entries.filter(e=>locationKey(e.card)===[p,l,i].join(':')&&e.card.code===zones[p][l][i]?.code)
 if(!matches.length)return false
 if(matches.length>1){
  // Multiple legal effects from the same copy need distinct prompts.
  folded=false;play()
  document.querySelector('.candidate[data-ix="'+tray.entries.findIndex(x=>x.index===matches[0].index)+'"]')?.scrollIntoView({block:'nearest',inline:'center'})
  toast('这张卡有多个效果，请在下方选一个')
 }else if(matches[0].op==='multi')chooseMulti(matches[0].index,true)
 else markSingle(matches[0].index,true)
 return true
}
function menuOrBack(){
 if(attackGesture)return finishGesture({pointerId:attackGesture.id},true)
 if($('cardMenu')&&!$('cardMenu').hidden)return closeCardMenu()
 if(folded){folded=false;return play()}
 if(picking!==null||selected.length){picking=null;selected=[];return afterPick()}
 if(pileChoice)return closePileAction()
 if(tray||document.querySelector('.windowReq:not(.endGame)'))run('foldDecision')
}
function closePileAction(){
 clearDraft();closeCardMenu();play()
}
function actionPile(v){
 const [p,l,action]=v.split(':').map(Number)
 const label=menuGroups(kindOf(msg()),choices,p,l).get(action)
 if(!label||!idleRequest())return
 clearDraft()
 closeCardMenu()
 pileChoice={p,l,action,label}
 play()
}
function openPile(v){
 const [p,l]=v.split(':').map(Number),a=zones[p][l]
 if(!a.length)return toast(locs[l]+'为空')
 const anchor=document.querySelector('.arena [data-op="pile"][data-v="'+v+'"]')
 if(!anchor||!idleRequest()||tray)return listPile(v)
 if(anchor.classList.contains('armed'))return closeCardMenu()
 const groups=menuGroups(kindOf(msg()),choices,p,l)
 if(!groups.size&&l!==64)return listPile(v)
 const label='<div class="menuLabel">'+esc(who(p)+' · '+locs[l]+'　'+a.length+' 张')+'</div>'
 const buttons=Array.from(groups,([a,t])=>btn('pileAction',esc(t),v+':'+a,'moveItem pileAction')).join('')
 menuAt(anchor,label+btn('listPile','列表',v,'moveItem')+buttons+btn('cancelMenu','取消','','menuMinor'))
}
function listPile(v){
 closeCardMenu()
 const [p,l]=v.split(':').map(Number),a=zones[p][l]
 const rows=a.map((c,i)=>({c,i})).reverse()
 const body=rows.map(({c,i})=>{
   const hidden=offField(p,l,c),title=hidden?'里侧卡片':name(c.code)
   return `<article class="pileRow"><button data-op="zoneDetails" data-v="${p}:${l}:${i}" ${hidden?'disabled':''} class="pileView">${hidden?backFace():pic(c.code,'list')}<span><b>${esc(title)}</b><small>${hidden?'':esc(C[c.code]?stats(C[c.code]):'')}</small></span></button></article>`
 }).join('')
 popup(who(p)+' · '+locs[l]+'（'+a.length+'）',(l===1?note('仅供练习查看，第一张为牌组顶。'):'')+body,btn('close','返回'))
}


function ask(){
 choices=[];tray=null;byLocation.clear()
 const m=msg(),u=game.ui
 if(u.winner!==null)return '<h2>'+[who(0)+'获胜',who(1)+'获胜','平局'][u.winner]+'</h2><p class="muted">可以回退重试，或保存这条路线。</p>'
 if(!m)return note('未能生成下一步，请撤回或重新开局。','err')
 const k=kindOf(m),type=R[k],p=m.player,choicesFor=(a,f)=>a.map(f).join('')
 let html='',caption=hints[u.hint]||'请选择',body='',end='',prefix='',zactive=''
 const entry=(a,action,i,title)=>choice({type,action,index:i},title+' · '+name(a.code),[loc(a),desc(a.description)].filter(Boolean).join(' ・ '),a.code,'',false,a)
 const idle=k==='SELECT_IDLECMD',bat=k==='SELECT_BATTLECMD'
 if(idle||bat){
 caption=idle?'主要阶段行动':'战斗阶段行动'
 if(idle){
 let groups=[m.summons,m.special_summons,m.pos_changes,m.monster_sets,m.spell_sets,m.activates]
 const labels=['通召','特殊召唤','变更表示','盖怪兽','盖魔陷','发动']
 for(let act of [5,1,0,2,3,4]){
 groups[act].forEach((a,i)=>{
 let t=labels[act],c=C[a.code]
 if(isSkill(a.code)){prefix+=choice({type,action:5,index:i},'发动技能 · '+name(a.code),'不进入连锁',a.code,'skill');return}
 if(act===2&&zones[p][4][a.sequence]?.position===8)t='反转召唤'
 if(act===1&&c&&isEx(c))t=classOf(c)+'召唤'
 if(act===5&&a.location===16)t='墓地效果'
 body+=entry(a,act,i,t)
 })
 }

 if(m.to_bp)end+=choice({type,action:6,index:null},'进入战阶','','','next')
 if(m.to_ep)end+=choice({type,action:7,index:null},'结束回合','','','next')
 }else{
 body=m.attacks.map((a,i)=>entry(a,1,i,a.can_direct?'直接攻击':'攻击')).join('')+m.chains.map((a,i)=>entry(a,0,i,'发动')).join('')
 if(m.to_ep)end=choice({type,action:3,index:null},'结束回合','','','next')
 }
 }else if(k==='SELECT_CHAIN'){
 caption=m.forced?'必须连锁':'是否连锁？'
 if(!m.forced)prefix=choice({type,index:null},'不连锁 · 继续结算','',0,'active')
 body=m.selects.map((a,i)=>choice({type,index:i},'发动 · '+name(a.code),[loc(a),desc(a.description)].filter(Boolean).join(' / '),a.code,'',false,a)).join('')
 }else if(k==='SELECT_EFFECTYN'||k==='SELECT_YESNO'){
 caption=k==='SELECT_EFFECTYN'?'发动确认':'确认效果'
 choice({type,yes:false},'否 · 放弃');choice({type,yes:true},'是 · 发动')
 }else if(k==='SELECT_OPTION'){
 caption='选择效果'
 body=m.options.map((x,i)=>choice({type,index:i},desc(x)||'选项 '+(i+1),nameFromDescription(x))).join('')
 }else if(k==='SELECT_POSITION'){
 caption='选择表示形式'
 body=Object.keys(pos).map(Number).filter(x=>m.positions&x).map(position=>choice({type,position},pos[position],name(m.code),m.code)).join('')
 }else if(k==='SELECT_PLACE'||k==='SELECT_DISFIELD'){
 caption='选择区域 · '+m.count+' 格'
 let arr=places(m)
 if(m.count===1)body=arr.map((v,i)=>choice({type,places:[v]},placeName(v))).join('')
 else {body=arr.map((a,i)=>btn('multi',placeName(a),i,selected.includes(i)?'active':'')).join('');prefix=choice({type,places:selected.map(i=>arr[i])},'确认区域','',0,'active',selected.length!==m.count)}
 }else if(k==='SELECT_UNSELECT_CARD'){
 const arr=m.select_cards.concat(m.unselect_cards)
 body=arr.map((a,i)=>choice({type,index:i},(i>=m.select_cards.length?'撤销 · ':'')+name(a.code),who(a.controller)+' · '+loc(a),a.code,'',false,a)).join('')
 if(m.can_finish||m.can_cancel)prefix+=choice({type,index:null},m.can_finish?'完成选择':'取消选择','',0,'active')
 }else if(['SELECT_CARD','SELECT_TRIBUTE','SELECT_SUM'].includes(k)){
 const arr=m.selects,cap=m.select_max?arr.length:m.max||arr.length,one=cap===1&&k!=='SELECT_SUM'

 if(!one){
 const count=selected.reduce((t,i)=>t+(arr[i].release_param||1),0)
 prefix+=choice({type,indicies:selected.slice()},'确认已选 '+selected.length+' 张',m.min+' 至 '+cap+' 张',0,'active',(!selected.length&&k!=='SELECT_SUM')||(!m.select_max&&count<m.min)||selected.length>cap||k==='SELECT_SUM'&&!sumPossible(m,selected))
 }
 if(m.can_cancel||m.min===0&&k!=='SELECT_SUM')prefix+=choice({type,indicies:m.min===0?[]:null},m.min===0?'不选 · 跳过':'取消')
 body=arr.map((a,i)=>one?choice({type,indicies:[i]},name(a.code),who(a.controller)+' · '+loc(a),a.code,'',false,a):multi(i,a,a.amount?' · '+(a.amount&65535):'')).join('')
 }else if(k==='SORT_CARD'||k==='SORT_CHAIN'){
 caption='按顺序选择'
 body=m.cards.map((a,i)=>multi(i,a,selected.includes(i)?' · 第'+(selected.indexOf(i)+1):'')).join('')
 prefix=choice({type:R.SORT_CARD,order:null},'默认顺序')+choice({type:R.SORT_CARD,order:m.cards.map((_,i)=>selected.indexOf(i))},'确认顺序','',0,'active',selected.length!==m.cards.length)
 }else if(k==='SELECT_COUNTER'){
 caption='分配指示物 · '+m.count
 body=m.cards.map((a,i)=>field(name(a.code)+'（最多 '+a.count+'）',input('counter'+i,0,'','number'))).join('')+btn('counters','确认分配')
 }else if(k==='ANNOUNCE_NUMBER')body=m.options.map((a,i)=>choice({type,value:i},String(a))).join('')
 else if(k==='ANNOUNCE_CARD')body=field('宣言卡名',input('announce','','卡名或密码'))+'<div id="announceList" class="stack"></div>'
 else if(k==='ANNOUNCE_ATTRIB'||k==='ANNOUNCE_RACE'){
 const isR=k==='ANNOUNCE_RACE'
 caption='选择'+m.count+'个'+(isR?'种族':'属性')
 body=(isR?races:attrs).map((v,i)=>BigInt(m.available)&(1n<<BigInt(i))?btn('multi',v,i,selected.includes(i)?'active':''):'').join('')
 prefix=choice({type,[isR?'races':'attributes']:selected.map(i=>2**i)},'确认','',0,'active',selected.length!==m.count)
 }else if(k==='ROCK_PAPER_SCISSORS')body=['剪刀','石头','布'].map((t,i)=>choice({type,value:i+1},t)).join('')
 else body=note('暂未支持的选择 '+esc(k)+'，可撤回或重试。','err')
 return normalDecision(k,caption,prefix,body,end)
}
function nameFromDescription(x){let c=C[Number(BigInt(x)>>20n)];return c?.name||''}

const backFace=()=>'<span class="cardBack" aria-hidden="true"><span class="backSigil"><i></i></span></span>'
const offField=(p,l,c)=>!deckPeek&&p!==controlSeat()&&(l===1||l===64&&!(c?.position&1)||l===2&&!revealHand(p)||[4,8,32].includes(l)&&!!(c?.position&10))
function printFace(c,kind='field'){
 const d=C[c.code]
 return `<span class="printFace" style="--tone:${d?hue(d):'#b8d5ed'}">${pic(c.code,kind)}<span class="nameOnly">${esc(name(c.code))}</span></span>`
}
function duelCard(c,p,l,i,klass='',style=''){
 if(!c?.code)return ''
 const own=p===controlSeat(),hand=l===2,down=!!(c.position&10)&&[4,8,32].includes(l),isM=l===4,def=isM&&!!(c.position&12)
 const hidden=offField(p,l,c),showBack=down||hand&&hidden
 const link=!!(C[c.code]?.type&67108864)
 const e=linked(p,l,i)
 const match=x=>locationKey(x.card)===[p,l,i].join(':')&&x.card.code===c.code
 const live=!(hand&&hidden)&&(tray?tray.entries.some(match):e.length>0)
 const marked=live&&!!tray?.entries.some(x=>match(x)&&isMarked(x,picking,selected))
 const attached=!hidden&&!!tray?.undo.some(match)
 const battle=e.some(x=>x.op==='act'&&choices[x.index]?.r?.type===R.SELECT_BATTLECMD&&choices[x.index]?.r?.action===1)
 const info=isM&&!down?`<span class="statLine ${def?'def':'atk'}"><strong>${def?'DEF':'ATK'} ${atk(def?c.defense:c.attack)}</strong>${!link?'<small>'+atk(def?c.attack:c.defense)+'</small>':''}</span>`:''
 const rank=c.rank?'阶 '+c.rank:c.level?'★'+c.level:link?'L'+(C[c.code].lv&255):''
 const counter=Object.values(c.counters||{}).reduce((a,b)=>a+Number(b),0)
 const data=hidden?'':` data-inspect="${c.code}"`
 const title=hidden?(hand?'对方手牌':def?'里侧守备':'对方盖卡'):name(c.code)+(live?' · '+(idleRequest()?'可操作':'可选'):'')
 const icon=attached?'●':marked?'✓':battle?'↗':!idleRequest()&&live?'＋':''
 return `<button type="button" aria-label="${esc(title)}" title="${esc(title)}" data-op="zoneCard" data-v="${p}:${l}:${i}"${data} class="dc ${klass} ${showBack?'down':'faceUp'} ${def?'defense':''} ${own?'myCard':'theirCard'} ${live?'usable':''} ${marked?'marked':''} ${attached?'attached':''} ${battle?'canAttack':''}" style="${style}">
 <span class="physical">${showBack?backFace():printFace(c,hand?'hand':'field')}</span>
 ${isM&&!down?'<span class="cardLevel">'+rank+'</span>':''}
 ${info}${icon?'<b class="touchFlag">'+icon+'</b>':''}
 ${!down&&c.overlayCards?.length?'<span class="overlayN">×'+c.overlayCards.length+'</span>':''}
 ${counter?'<span class="counterN">'+counter+'</span>':''}
 </button>`
}
function openZone(p,l,i){
 const c=zones[p]?.[l]?.[i];if(!c)return
 const atHand=l===2,hidden=offField(p,l,c),access=linked(p,l,i)
 const anchor=document.querySelector('.duel [data-op="zoneCard"][data-v="'+[p,l,i].join(':')+'"]')
 if(!hidden)updateInspection(c.code)
 if(tray&&!(hidden&&atHand)&&stageFromTable(p,l,i))return
 if(attackTarget&&access.length&&msg()?.type===T.SELECT_CARD){
  const x=access.find(x=>x.op==='act')
  if(x)return run('act',String(x.index))
 }
 if(hidden)return toast(atHand?'对方手牌已隐藏':'对方盖卡 · 信息未公开')
 if(!idleRequest()||tray||!anchor)return cardSheet(p,l,i)
 if(anchor.classList.contains('armed'))return closeCardMenu()
 if(!access.length){closeCardMenu();return cardSheet(p,l,i)}
 const card=C[c.code]
 const label='<div class="menuLabel"><span>'+esc(name(c.code))+'</span><small>'+esc(card?.type&1?stats(card):card?trait(card):'')+'</small></div>'
 menuAt(anchor, label+moveItems(access)+btn('zoneDetails','卡片详情',p+':'+l+':'+i,'menuMinor'))
}
function cardSheet(p,l,i){
 const c=zones[p]?.[l]?.[i]
 if(!c||offField(p,l,c))return
 const materials=c.overlayCards||[],access=linked(p,l,i)
 const moves=idleRequest()&&!tray&&[2,4,8].includes(l)&&access.length?'<div class="sheetMoves">'+moveItems(access)+'</div>':''
 const state=l===4?note('当前 '+pos[c.position]+'　攻 '+atk(c.attack)+((C[c.code]?.type&67108864)?'':' / 守 '+atk(c.defense))+(materials.length?'<br>素材 · '+materials.map(v=>esc(name(v))).join('、'):'')+(Object.keys(c.counters||{}).length?'<br>指示物 · '+Object.values(c.counters).join(' / '):'')):''
 popup(name(c.code),moves+state+detail(c.code),btn('close','返回'))
}
function zoneCell(p,l,i,label,c=zones[p][l][i]){
 const m=msg(),side=p===controlSeat()?'myZone':'theirZone'
 if([T.SELECT_PLACE,T.SELECT_DISFIELD].includes(m?.type)){
  let arr=places(m),ix=arr.findIndex(a=>a.player===p&&a.location===l&&a.sequence===i||l===4&&i>=5&&a.location===4&&a.player!==p&&a.sequence===11-i)
  if(ix>=0)return btn('place','<b>'+(selected.includes(ix)?'✓':'＋')+'</b><small>'+label+'</small>',ix,'zc target '+side)
 }
 if(c?.code)return duelCard(c,p,l,i,'zc')
 return `<div class="zc space ${side} ${l===4?'monsterSlot':'magicSlot'} ${i>=5?'extraSlot':''}" aria-label="${label}"><span>${esc(label)}</span></div>`
}
function pile(p,l){
 const a=zones[p][l],top=a.at(-1),own=p===controlSeat()
 const publicTop=top&&[16,32].includes(l),back=!publicTop||l===32&&!!(top?.position&10)
 const visible=publicTop&&!back,usable=a.some((c,i)=>c&&linked(p,l,i).length)
 const image=top?(back?backFace():printFace(top,'pile')):''
 const label=locs[l]
 return `<button data-op="pile" data-v="${p}:${l}" class="zc pile loc${l} ${own?'myZone':'theirZone'} ${top?'stacked':''} ${usable?'usable':''}" title="${who(p)} · ${label} ${a.length} 张" ${visible?'data-inspect="'+top.code+'"':''}>
 <span class="pileCards">${image}</span><span class="pileLabel"><span>${label}</span><b>${a.length}</b></span>
 ${usable?'<span class="pileReady">◆</span>':''}</button>`
}
function rowOf(p,mon){
 const own=p===controlSeat(),l=mon?4:8
 let cells=[1,2,3].map(i=>zoneCell(p,l,i,mon?'怪兽':'魔陷'))
 cells=mon?[zoneCell(p,8,5,'场地'),...cells,pile(p,16)]:[pile(p,64),...cells,pile(p,1)]
 return '<div class="lane '+(own?'rowMe':'rowOpp')+' '+(mon?'monRow':'spellRow')+'">'+(own?cells:cells.reverse()).join('')+'</div>'
}
function extraZones(){
 const p=controlSeat()
 const extra=i=>zones[1-p][4][11-i]?.code?zoneCell(1-p,4,11-i,'EX'):zoneCell(p,4,i,'EX')
 return '<div class="lane sharedLane">'+pile(1-p,32)+extra(5)+'<div class="dividerMark" aria-hidden="true"><span></span></div>'+extra(6)+pile(p,32)+'</div>'
}
function hand(p){
 const own=controlSeat()===p,a=zones[p][2],n=a.length
 const angle=Math.min(5.8,31/Math.max(1,n-1))
 return `<div class="hands ${own?'myHand':'opHand'}" style="--cards:${n};--gaps:${Math.max(n-1,1)}" aria-label="${who(p)}手牌 · ${n} 张">${a.map((c,i)=>{
  const dx=i-(n-1)/2,deg=dx*angle
  return duelCard(c,p,2,i,'handcard','--idx:'+i+';--offset:'+dx+';--angle:'+deg+'deg;--arc:'+((deg*deg)/2000).toFixed(4)+';')
 }).join('')||'<small class="noHand">手牌 0</small>'}</div>`
}
function pilot(p){
 const own=p===controlSeat(),d=sk(p),lp=zones[p].lp
 const value=Math.min(100,Math.max(0,lp*100/(rec.setup.lp[p]||4000)))
 return `<div class="pilot ${own?'self':'opp'}"><div class="lpCaption"><span>${who(p)}</span><small>LP</small><b class="num">${lp}</b></div><div class="lifeBar"><i style="width:${value}%"></i></div></div>`
}
function skillControl(p){
 const d=sk(p),title=d==='custom'?rec.setup.custom[p].name:skills[d]?.[0]||'无技能'
 const ready=choices.filter(x=>isSkill(x.code)&&Math.floor((x.code-skillId)/10)===p)
 const tip=effectLabels(d,rec.setup.custom[p]).map((n,i)=>(i?'②':'①')+(ready.some(x=>x.code===skillId+p*10+i)?' 可用':game.ui.used[skillId+p*10+i]?' 已用':' 待机')).join('　')
 return `<button data-op="skillsHere" data-v="${p}" class="tableSkill ${ready.length?'isReady':''}"><span>${ready.length?'发动技能':'技能'}</span><b>${esc(title)}</b><small>${tip||'查看说明'}</small></button>`
}
function skillActions(p){
 const anchor=document.querySelector('.tableSkill')
 const live=choices.map((x,i)=>({...x,i})).filter(x=>isSkill(x.code)&&Math.floor((x.code-skillId)/10)===p)
 if(!live.length)return run('skillInfo',String(p))
 if(anchor.classList.contains('armed'))return closeCardMenu()
 menuAt(anchor,'<div class="menuLabel">选择技能效果</div>'+live.map(x=>btn('act',esc(name(x.code)),x.i,'moveItem skillMove')).join('')+btn('skillInfo','技能说明',p,'menuMinor'))
}
function phaseControl(){
 const turns=game.ui
 const ix=choices.map((x,i)=>({...x,i})).filter(x=>x.r.type===R.SELECT_IDLECMD&&[6,7].includes(x.r.action)||x.r.type===R.SELECT_BATTLECMD&&x.r.action===3)
 if(!ix.length)return ''
 return `<button class="phaseOrb" data-op="phaseMenu" title="选择阶段"><span class="phaseSymbol">↻</span><b>${ix.some(x=>x.r.action===6)?'阶段':'结束'}</b></button>`
}
function phaseMenu(){
 const anchor=document.querySelector('.phaseOrb')
 if(!anchor)return
 if(anchor.classList.contains('armed'))return closeCardMenu()
 const cmds=choices.map((x,i)=>({...x,i})).filter(x=>x.r.type===R.SELECT_IDLECMD&&[6,7].includes(x.r.action)||x.r.type===R.SELECT_BATTLECMD&&x.r.action===3)
 menuAt(anchor,'<div class="menuLabel">选择阶段</div>'+cmds.map(x=>btn('act',x.r.action===6?'进入战斗阶段':'结束回合',x.i,'moveItem phaseMove')).join('')+btn('cancelMenu','取消','','menuMinor'))
}

function cardInfoMarkup(id){
 const c=C[id]
 if(!c)return '<div class="inspectionBlank">点一张牌查看卡文</div>'
 const raw=c.raw||c.desc||''
 return `<div class="inspectImage">${pic(id,'big')}</div><div class="inspectBody">
 <h2>${esc(name(id))}</h2><small>${esc(trait(c))}</small>
 ${c.type&1?'<div class="insStats">'+(c.type&67108864?'ATK '+atk(c.atk):'ATK '+atk(c.atk)+'　DEF '+atk(c.def))+'</div>':''}
 ${c.burn?note(esc(c.burn),'warn'):''}<div class="effect">${esc(raw)}</div>
 </div>`
}
function updateInspection(id){
 const panel=$('inspection')
 if(!panel||!C[id]||panel.dataset.id===String(id))return
 shownCard=id
 panel.dataset.id=String(id);panel.innerHTML=cardInfoMarkup(id)
 panel.scrollTop=0
}
function recentLog(){
 return events.length?events.slice(-120).map(e=>'<div class="eventEntry">'+esc(e)+'</div>').join(''):empty('暂时没有记录。')
}
function recordWindow(){
 const steps=rec.steps.map((x,i)=>btn('jump',(i+1)+'　'+esc(x.label),i+1,'choice '+(at===i+1?'active':''))).join('')
 popup('本局记录',`<div class="stack"><div class="spread">${tag('步骤 '+at+' / '+rec.steps.length,'good')}<small>种子 ${rec.setup.seed}</small></div>
 <details><summary>查看操作步骤并跳转</summary><div class="stack mt">${btn('jump','回到起手',0,'sm')+steps}</div></details>
 <div class="logBook">${recentLog()}</div></div>`,btn('downloadRec','导出路线')+btn('saveRec','保存路线','','primary')+btn('close','关闭'))
}
function play(){
 if(route!=='play'||!game)return
 document.body.classList.add('playing')
 const u=game.ui,p=controlSeat(),other=1-p
 if(displayedSeat!==p){shownCard=0;displayedSeat=p}
 zones=game.board()
 const state=[at,u.round,u.phase,rec.setup.seed,u.prompt?.type].join(':')
 if(state!==stageKey){clearDraft();stageKey=state}
 const question=ask(),waiting=msg()?.player,ending=u.winner!==null
 const shown=previewCode(focusEntry())||(tray?.chain&&chain.at(-1))||(msg()?.code&&C[msg().code]?msg().code:shownCard&&C[shownCard]?shownCard:zones[p][2][0]?.code)
 const label=phases[u.phase]||'准备'
 const currentSkill=sk(p)
 const skInfo=currentSkill==='custom'?rec.setup.custom[p].name:(skills[currentSkill]?.[0]||'无技能')
 const whose=waiting!==undefined&&waiting!==p?tag(who(waiting)+'响应','warn'):''
 const result=ending?`<div class="decision windowReq compact endGame">${question}<div class="actions">${btn('undo','撤回')+btn('restart','重来')+btn('saveRec','保存路线','','primary')}</div></div>`:question
 app.innerHTML=`<div class="duelToolbar"><div class="duelTitle"><b>${esc(rec.title)}</b>${tag(rec.setup.mode==='both'?'双手操控':rec.setup.mode==='trap'?'抗坑练习':rec.setup.mode==='wall'?'靶场练习':'单人练习','good')}</div>
 <div class="toolsPlay">${btn('undo','↶ 撤回','','sm',!at)+btn('redo','↷ 重做','','sm',at>=rec.steps.length)+btn('restart','重来','','sm')+btn('redeal','换手','','sm')+btn('timing','设置','','sm')+btn('recordWindow','记录','','sm')+btn('saveRec','保存','','sm')+btn('config','新开局','','sm active')}</div></div>
 <div class="duel">
 <aside class="infoRail"><div class="railHead">卡片详情</div><div id="inspection" data-id="${shown||''}">${cardInfoMarkup(shown)}</div></aside>
 <section class="table" aria-label="练习场">
 <div class="playMat" aria-hidden="true"></div>
 ${pilot(other)}${hand(other)}
 <div class="turnBadge"><b>TURN　${u.round}</b><span>${who(u.turn)} · ${label}阶段</span></div>
 <div class="arena">${rowOf(other,false)}${rowOf(other,true)}${extraZones()}${rowOf(p,true)}${rowOf(p,false)}</div>
 ${hand(p)}${pilot(p)}${skillControl(p)}${phaseControl()}
 <button type="button" data-op="cycleTiming" class="timingSwitch" data-mode="${timing}" title="切换连锁确认，当前 ${chainLabel()}"><span>连锁</span><b>${chainLabel()}</b></button>
 <div id="prompt">${result}</div>
 <div id="cardMenu" role="group" aria-label="卡片操作" hidden></div>
 <svg id="attackLine" aria-hidden="true" hidden><defs><marker id="point" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 1L11 6 1 11 4 6Z" fill="#ffb665"/></marker></defs><line stroke="#ffb665" stroke-width="4" stroke-linecap="round" marker-end="url(#point)"/></svg>
 </section>
 <aside class="logRail"><div class="railHead">决斗记录<span>${at} 步</span></div>
 <div class="feed" id="eventFeed">${recentLog()}</div>
 ${u.errs.length?'<details><summary class="red">脚本提示 · '+u.errs.length+'</summary><pre>'+esc(u.errs.slice(-4).join('\n'))+'</pre></details>':''}
 <div class="railFoot"><span>${autoPlace?placeMode==='mon'?'怪兽手动放置':'自动放置':'手动放置'}</span><span>连锁 ${chainLabel()}</span></div></aside>
 </div>`
 app.append($('cardMenu'),$('attackLine'))
 if(tray&&!folded)sizeRow()
 const log=$('eventFeed');log.scrollTop=log.scrollHeight
}
function homePlay(){
 if(game){play();return}
 const d=current(),v=validate(d)
 app.innerHTML=`<div class="startRoom">
 <div class="startInfo"><small>DLPRO　/　练习场</small><h1>${esc(d.name)}</h1><p>${d.main.length} 张主卡　·　${d.ex.length} 张额外　·　${esc(skillName(d))}</p></div>
 <div class="startCards">${uniq([...d.main,...d.ex]).slice(0,5).map((id,i)=>'<span style="--n:'+(i-2)+'">'+pic(id,'big')+'</span>').join('')}</div>
 ${v.issues.length?note(v.issues.map(esc).join('<br>'),'err'):''}
 <div class="actions">${btn('go','返回组卡','edit','ghost')+btn('config','指定手牌 / 对手')+btn('quick','开始练习','','primary',!!v.issues.length)}</div>
 </div>`
}
function timingPopup(){
 popup('练习设置',`<div class="stack">
 ${field('自方连锁',select('timing1',chainModes,timing))}
 ${field('卡片位置',select('timing2',placementChoices,placeMode))}
 ${field('对手信息',select('openHands',[[0,'隐藏对方手牌和盖卡'],[1,'练习透视 · 双方明牌']],+deckPeek))}
 <p class="note">点牌选动作。点额外牌堆选择「特殊召唤」，点墓地选择「发动效果」。点候选或亮起的场上卡，再确认。多选时点已选卡可取消。右键或 Esc 收起菜单或清空这次勾选，不会放弃连锁。战斗时可直接把怪兽拖向目标。</p>
 <small>左下角可切换连锁确认。抗坑模式的对手交坑不受影响。当前选择仍需完成。当前种子 ${rec.setup.seed}</small></div>`,btn('close','取消')+btn('applyTime','应用','','primary'))
}
function startGesture(ev){
 if(route!=='play'||dlg.open||tray||ev.button!==0||!ev.isPrimary)return
 const held=ev.target.closest('.myHand .handcard.usable')
 if(held&&idleRequest()){
  const [p,l,i]=held.dataset.v.split(':').map(Number)
  attackGesture={id:ev.pointerId,el:held,p,l,i,hand:true,startX:ev.clientX,startY:ev.clientY,active:false}
  held.setPointerCapture?.(ev.pointerId)
  return
 }
 const el=ev.target.closest('.dc.canAttack')
 if(!el||msg()?.type!==T.SELECT_BATTLECMD)return
 const [p,l,i]=el.dataset.v.split(':').map(Number)
 const hit=linked(p,l,i).find(a=>choices[a.index]?.r.action===1&&choices[a.index].r.type===R.SELECT_BATTLECMD)
 if(!hit)return
 const a=msg().attacks[choices[hit.index].r.index]
 const rect=el.getBoundingClientRect()
 attackGesture={id:ev.pointerId,el,p,startX:ev.clientX,startY:ev.clientY,x:rect.left+rect.width/2,y:rect.top+rect.height/2,hit,direct:a.can_direct,active:false}
 el.setPointerCapture?.(ev.pointerId)
}
let attackGesture=null,blockedTap=null
function insideBoard(x,y){
 const b=document.querySelector('.table')?.getBoundingClientRect()
 return b&&x>b.left&&x<b.right&&y>=b.top&&y<b.bottom? (y-b.top)/b.height:null
}
function handDrag(g,e){
 if(!g.ghost){
  g.ghost=document.createElement('div')
  g.ghost.className='floatCard';g.ghost.setAttribute('aria-hidden','true')
  g.ghost.append(g.el.querySelector('.physical').cloneNode(true))
  g.ghost.style.width=Math.min(g.el.offsetWidth,118)+'px'
  app.append(g.ghost);g.el.classList.add('dragSource')
 }
 g.ghost.style.left=e.clientX+'px';g.ghost.style.top=e.clientY+'px'
 const y=insideBoard(e.clientX,e.clientY)
 g.accepted=y!=null&&y<.78&&y>.06&&g.startY-e.clientY>18
 g.ghost.classList.toggle('canDrop',g.accepted)
}
function moveGesture(e){
 const g=attackGesture
 if(!g||e.pointerId!==g.id||!g.el.isConnected)return
 if(!g.active&&Math.hypot(g.startX-e.clientX,g.startY-e.clientY)<10)return
 e.preventDefault();g.active=true;closeCardMenu()
 if(g.hand)return handDrag(g,e)
 const s=$('attackLine'),ln=s.querySelector('line')
 s.removeAttribute('hidden')
 for(const [key,val] of Object.entries({x1:g.x,y1:g.y,x2:e.clientX,y2:e.clientY}))ln.setAttribute(key,val)
 document.querySelector('.aimingAt')?.classList.remove('aimingAt')
 const dest=document.elementFromPoint(e.clientX,e.clientY)?.closest('.dc.zc')
 if(dest?.dataset.v.startsWith((1-g.p)+':4:'))dest.classList.add('aimingAt')
}
function finishGesture(e,cancel=false){
 const g=attackGesture
 if(!g||e.pointerId!==g.id)return
 attackGesture=null
 $('attackLine')?.setAttribute('hidden','')
 document.querySelector('.aimingAt')?.classList.remove('aimingAt')
 if(!g.active)return
 blockedTap={until:performance.now()+380,x:e.clientX,y:e.clientY}
 if(g.hand){
  g.el.classList.remove('dragSource');g.ghost?.remove()
  if(!cancel&&g.el.isConnected&&g.accepted)openZone(g.p,g.l,g.i)
  return
 }
 if(cancel||!g.el.isConnected)return
 const atPoint=document.elementFromPoint(e.clientX,e.clientY)
 const dest=atPoint?.closest('.dc.zc')?.dataset.v
 const opposing=dest?.startsWith((1-g.p)+':4:')
 const y=insideBoard(e.clientX,e.clientY)
 const direct=!opposing&&g.direct&&y!=null&&y<.45
 if(!opposing&&!direct)return
 run('act',String(g.hit.index))
 const m=msg()
 if(opposing&&attackTarget&&m?.type===T.SELECT_CARD&&m.max===1){
  const match=byLocation.get(dest)?.find(x=>x.op==='act')
  if(match)run('act',String(match.index))
 }
}
document.addEventListener('pointerdown',e=>{
 if(route==='play'&&!e.target.closest('#cardMenu,.dc,.phaseOrb,.tableSkill,.pile'))closeCardMenu()
 if(!tray&&e.target.closest('.duel [data-inspect]'))updateInspection(Number(e.target.closest('[data-inspect]').dataset.inspect))
 startGesture(e)
})
document.addEventListener('pointermove',moveGesture,{passive:false})
document.addEventListener('pointerup',e=>guarded(()=>finishGesture(e)))
document.addEventListener('pointercancel',e=>finishGesture(e,true))
document.addEventListener('click',e=>{
 const tap=blockedTap;blockedTap=null
 if(tap&&performance.now()<tap.until&&e.detail>0&&Math.hypot(tap.x-e.clientX,tap.y-e.clientY)<8){e.preventDefault();e.stopImmediatePropagation()}
},true)
window.addEventListener('blur',()=>{if(attackGesture)finishGesture({pointerId:attackGesture.id},true)})
document.addEventListener('pointerover',e=>{
 if(e.pointerType==='touch'||attackGesture?.active||route!=='play'||tray)return
 const target=e.target.closest('.duel [data-inspect]')
 if(target&&!target.contains(e.relatedTarget)&&(!document.querySelector('.windowReq')||target.closest('.windowReq')))updateInspection(Number(target.dataset.inspect))
})
document.addEventListener('contextmenu',e=>{if(route==='play'&&game&&!dlg.open){e.preventDefault();guarded(menuOrBack)}})
window.addEventListener('resize',()=>{if(route==='play')closeCardMenu()})
document.addEventListener('keydown',e=>{
 if(route==='play'&&game&&!dlg.open&&e.key==='Escape'){e.preventDefault();guarded(menuOrBack)}
})


function saveRec(){
 popup('保存练习路线',field('名称',input('recTitle',rec.title+' · '+at+'步'))+'<p class="muted mt">保存起手到当前选择的路线，可以从头播放或从这里继续。</p>',btn('close','取消')+btn('record','保存','','primary'))
}
function capture(title){
 return {id:newId(),title:String(title||'练习').slice(0,64),time:Date.now(),setup:clone(rec.setup),begin:clone(rec.begin||[]),steps:clone(rec.steps.slice(0,at))}
}
function cleanSession(s){
 const a=s.setup
 if(!a||![0,1].includes(a.me)||!Array.isArray(s.steps)||s.steps.length>1500||!Array.isArray(s.begin))throw Error('练习记录格式不支持')
 const ds=[0,1].map(p=>cleanDeck({main:a.main[p],ex:a.ex[p],skill:a.skills[p],custom:a.custom[p],name:a.names[p]}))
 for(let p of [0,1])if(ds[p].main.length>30||ds[p].main.length<20||ds[p].ex.length>9)throw Error('记录中的主卡或额外张数有误')
 const setup={lp:ds.map(x=>x.skill==='lp'?5000:4000),seed:int(a.seed,4294967295,1),skills:ds.map(x=>x.skill),main:ds.map(x=>x.main),ex:ds.map(x=>x.ex),names:ds.map(x=>x.name),custom:ds.map(x=>x.custom),me:a.me,mode:modes.some(([m])=>m===a.mode)?a.mode:'solo',wall:int(a.wall,999999999),fast:!!a.fast,placement:placementChoices.some(([m])=>m===a.placement)?a.placement:a.fast?'yes':'no',skip:!!a.skip,timing:chainModes.some(([v])=>v===a.timing)?a.timing:a.skip?'skip':'all',strictField:!!a.strictField,pin:[0,1].map(p=>Array.isArray(a.pin?.[p])?a.pin[p].slice(0,5).map(Number):[])}
 const cleanList=list=>{
 if(!Array.isArray(list)||list.length>125)throw Error('步骤内容不完整')
 return list.map(x=>{if(!Number.isInteger(x.type)||x.type<0||x.type>20||serialize(x).length>3000)throw Error('不支持的决策');return x})
 }
 return {title:String(s.title||'练习').slice(0,64),time:int(s.time,9000000000000),setup,id:newId(),begin:cleanList(s.begin),steps:s.steps.map(z=>({list:cleanList(z.list),label:String(z.label).slice(0,180)}))}
}
function historyPage(){
 app.innerHTML=`<div class="bar"><div><div class="kicker">Replays</div><h1>练习记录</h1></div><div class="actions">${btn('io','导入 / 备份')}</div></div>
 ${sessions.length?'':empty('尚无保存的路线。练习场中点击「保存」，就能在这里回放。')}
 ${sessions.map(s=>`<div class="panel spread"><div><b>${esc(s.title)}</b><p class="muted">${esc(new Date(s.time).toLocaleString())}　·　${s.steps.length} 步　·　${s.setup.me?'后攻':'先攻'}</p></div><div class="actions">${btn('watch','从头回放',s.id,'active')+btn('resume','从终点继续',s.id)+btn('exportRec','导出',s.id)+btn('eraseRec','删除',s.id,'ghost danger')}</div></div>`).join('')}`
}
function go(page){
 close();route=page;document.body.classList.remove('playing');nav()
 if(page==='edit')editor()
 if(page==='skills')skillPage()
 if(page==='play')homePlay()
 if(page==='history')historyPage()
 window.scrollTo(0,0)
}
function guarded(fn){
 try{fn()}catch(e){console.error(e);toast('操作未完成 · '+e.message,true)}
}
function run(op,v){
 const id=Number(v),d=current(),s=sessions.find(a=>a.id===v)
 switch(op){
 case 'go':return go(v)
 case 'close':return close()
 case 'help':return help()
 case 'tab':tab=v;show=60;return editor()
 case 'more':show+=60;return results(true)
 case 'inspect':preview=id;refreshPane();if(innerWidth<1050)popup(name(id),detail(id,true));else document.querySelector('.right').scrollTop=0;return
 case 'plus':case 'minus':return editCard(id,op==='plus'?1:-1)
 case 'fav':favs=favs.includes(id)?favs.filter(x=>x!==id):favs.concat(id);persist();if(route==='edit'){refreshPane();results(true)}if(dlg.open){let b=$('modal').querySelector('[data-op="fav"]');if(b)b.textContent=favs.includes(id)?'★':'☆'}return
 case 'new':return popup('新建卡组',field('名称',input('newName','新卡组 '+(decks.length+1))),btn('create','建立空白卡组','','primary'))
 case 'create':return newDeck(deck($('newName').value.trim().slice(0,48)||'新卡组'))
 case 'folderDeck':return nativeList()
 case 'folderLoad':return nativeOpen(desktop.decks[id])
 case 'odds':return oddsOpen(true)
 case 'resetOdds':case 'selectOdds':case 'markOdds':case 'clearOdds':case 'flipOdds':return changeOdds(op,id)
 case 'oddsPractice':return oddsPractice(id)
 case 'decks':return manage()
 case 'template':return newDeck(v==='blue'?sample():v==='classic'?classic():dm())
 case 'rename':d.name=$('rename').value.trim().slice(0,48)||d.name;return chooseDeck(d)
 case 'tileMode':singleCards=!singleCards;refreshPane();return
 case 'sort':frame.sort(d,id);persist();if(dlg.open)close();refreshPane();return toast('已按 YGOPro 规则排序')
 case 'copy':return newDeck({...clone(d),name:d.name+' 副本',id:newId()})
 case 'switch':return chooseDeck(decks.find(a=>a.id===v))
 case 'delete':return popup('删除当前卡组？',esc(d.name)+' · 不影响已保存的练习。',btn('close','取消')+btn('deleteYes','确认删除','','danger'))
 case 'deleteYes':if(decks.length>1){decks=decks.filter(a=>a.id!==d.id);chooseDeck(decks[0])}return
 case 'io':return io()
 case 'file':$('file').value='';$('file').click();return
 case 'ydk':case 'json':return downloadDeck(op==='ydk')
 case 'backup':return saveFile('DLPRO-备份.json',serialize({format:'DLPRO/1',decks,sessions,favs}))
 case 'readPaste':return readImport($('paste').value)
 case 'custom':return customPopup()
 case 'filterSkill':skillFilter=v;return skillPage()
 case 'editPart':syncCustom();if(id===1&&!draft.second)draft.second=cleanCustom(defCustom());editingPart=id;editingStep=0;return customPopup(false)
 case 'removePart':syncCustom();delete draft.second;editingPart=0;editingStep=0;return customPopup(false)
 case 'editStep':syncCustom();editingStep=id;return customPopup(false)
 case 'removeStep':syncCustom();editPart().after.splice(editingStep-1,1);editingStep=0;return customPopup(false)
 case 'addAction':syncCustom();if(editPart().after.length<2)editPart().after.push({action:'draw',id:21082832,amount:1});editingStep=editPart().after.length;return customPopup(false)
 case 'chooseID':$('ci').value=v;return customStatus()
 case 'saveCustom':{let c=readCustom();if(customIssue(c))return toast(customIssue(c),true);skillFilter='all';d.skill='custom';d.custom=c;persist();close();return skillPage()}
 case 'equip':d.skill=v;persist();skillPage();return toast('已为 '+d.name+' 装备 '+skillName(d))
 case 'config':return configDialog()
 case 'pick':case 'unpick':{let [p,x]=v.split(':').map(Number);if(op==='pick')picks[p].push(x);else picks[p].splice(x,1);return renderPicks()}
 case 'resetPick':picks[id]=[];return renderPicks()
 case 'start':case 'quick':return start(op==='quick')

 case 'undo':return rewind(at-1)
 case 'redo':return nextStep()

 case 'restart':return rewind(0)
 case 'jump':close();return rewind(id)
 case 'redeal':return reDeal()
 case 'refDetail':return C[id]?popup(name(id),detail(id),btn('close','返回')):undefined
 case 'chooseOne':return markSingle(id)
 case 'choosePos':if(msg()?.type===T.SELECT_POSITION&&choices[id]?.r.position){picking=picking===id?null:id;afterPick()}return
 case 'confirmOne':if(isDraftValid(tray,picking)||msg()?.type===T.SELECT_POSITION&&choices[picking]?.r.position)return run('act',String(picking));return
 case 'slidePick':{const el=document.querySelector('.pickTray .optionRow');if(el)el.scrollBy({left:id*el.clientWidth*.75,behavior:'smooth'});return}
 case 'pileAction':return actionPile(v)
 case 'dismissPile':return closePileAction()
 case 'listPile':return listPile(v)
 case 'recordWindow':return recordWindow()
 case 'foldDecision':rememberRow();folded=!folded;return play()
 case 'skillsHere':return tray?run('skillInfo',v):skillActions(id)
 case 'phaseMenu':if(!tray)return phaseMenu();return
 case 'cancelMenu':return closeCardMenu()
 case 'zoneDetails':return cardSheet(...v.split(':').map(Number))
 case 'act':{const a=choices[id];if(a&&!a.off){close();return perform(a.r,concealedChoice(a.source)?'选中对方盖卡':a.label)}return}
 case 'place':{const m=msg();if(m.count===1)return perform({type:R[kindOf(m)],places:[places(m)[id]]},placeName(places(m)[id]));return run('multi',v)}
 case 'multi':return chooseMulti(id)
 case 'announce':return perform({type:R.ANNOUNCE_CARD,card:id},'宣言 '+name(id))
 case 'counters':{let m=msg(),counters=m.cards.map((a,i)=>int($('counter'+i).value,a.count));if(counters.reduce((a,n)=>a+n,0)!==m.count)return toast('总数不正确',true);return perform({type:R.SELECT_COUNTER,counters},'分配指示物')}

 case 'pile':return openPile(v)
 case 'zoneCard':return openZone(...v.split(':').map(Number))
 case 'cardMove':{if(tray||!idleRequest())return;const [action,ix]=v.split(':');close();if(action==='act'||action==='multi')return run(action,ix);return}
 case 'skillInfo':{closeCardMenu();const k=sk(id),c=rec.setup.custom[id];return popup(k==='custom'?c.name:skills[k][0],'<p>'+esc(k==='custom'?customDesc(c):skills[k][1])+'</p>'+effectLabels(k,c).map((n,i)=>kv(esc(n),'已用 '+(game.ui.used[skillId+10*id+i]||0)+' 次')).join(''))}
 case 'timing':return timingPopup()
 case 'cycleTiming':{
  const i=chainModes.findIndex(([mode])=>mode===timing)
  timing=chainModes[(i+1)%chainModes.length][0]
  rec.setup.timing=timing;rec.setup.skip=timing==='skip'
  closeCardMenu();play();return toast('连锁确认　'+chainModes[(i+1)%chainModes.length][1])
 }
 case 'applyTime':timing=$('timing1').value;placeMode=$('timing2').value;autoPlace=placeMode!=='no';deckPeek=!!+$('openHands').value;rec.setup.fast=autoPlace;rec.setup.placement=placeMode;rec.setup.timing=timing;rec.setup.skip=timing==='skip';close();return play()
 case 'saveRec':return saveRec()
 case 'record':sessions.unshift(capture($('recTitle').value));persist();close();if(saved)toast('已写入练习记录');return
 case 'downloadRec':case 'exportRec':{let obj=op==='exportRec'?s:capture(rec.title);return saveFile(obj.title+'-路线.json',serialize({format:'DLPRO/1',sessions:[obj]}))}
 case 'watch':case 'resume':return launch(s,op==='resume'?s.steps.length:0)
 case 'eraseRec':return popup('删除这条记录？',esc(s.title),btn('close','取消')+btn('eraseYes','删除',v,'danger'))
 case 'eraseYes':sessions=sessions.filter(a=>a.id!==v);persist();close();historyPage();return
 }
}
document.addEventListener('click',e=>{let b=e.target.closest('button[data-op]');if(b&&!b.disabled)guarded(()=>run(b.dataset.op,b.dataset.v))})
document.addEventListener('keydown',e=>{if(dlg.open||e.target.matches('input,select,textarea'))return
 if(route==='play'&&game&&(e.ctrlKey||e.metaKey)&&['z','y'].includes(e.key.toLowerCase())){e.preventDefault();guarded(()=>run(e.key.toLowerCase()==='y'||e.shiftKey?'redo':'undo'))}
})
document.addEventListener('input',e=>{let a=e.target
 if(a.id==='search'){q=a.value;show=60;results()}
 if(['ci','cm','cl','cr','ct'].includes(a.id))customStatus()
 if(a.id==='announce'){let t=simple(a.value);$('announceList').innerHTML=catalog.filter(x=>x.search.includes(t)).slice(0,25).map(x=>btn('announce',esc(x.name),x.id)).join('')}
})
document.addEventListener('change',e=>guarded(()=>{
 let {id,value:v}=e.target
 if(id==='scope'){scope=v;persist();refreshPane();results()}
 if(id==='attr'||id==='kind'){if(id==='attr')attr=+v;else kind=v;show=60;results()}
 if(id==='deckPick')chooseDeck(decks.find(x=>x.id===v))
 if(id==='mode')setMode()
 if(id==='trap')trapOverview()
 if(id==='opp'){picks[1]=[];renderPicks()}
 if(id==='first')renderPicks()
 if(id==='ca'||id==='cc')renderCustom(id)
 if(id==='file'){const f=e.target.files[0];if(f&&f.size<=15000000)f.text().then(t=>readImport(t,f.name));else if(f)toast('文件太大',true)}
}))
document.addEventListener('contextmenu',e=>{
 if(route!=='edit'||dlg.open)return
 const target=e.target.closest('[data-entry],[data-card]')
 if(target){
  e.preventDefault()
  guarded(()=>editCard(+(target.dataset.entry||target.dataset.card),target.dataset.entry?1:-1))
 }
})
document.addEventListener('dragstart',e=>{
 const el=e.target.closest('[data-entry],[data-card]')
 if(!el||route!=='edit'||dlg.open)return
 const data=el.dataset
 dragging={id:+(data.card||data.entry),ix:+data.ix,part:data.part||'catalog'}
 e.dataTransfer.setData('text/plain',String(dragging.id))
 e.dataTransfer.effectAllowed=dragging.part==='catalog'?'copy':'move'
})
document.addEventListener('dragend',()=>{dragging=null;document.querySelectorAll('.dropHere').forEach(n=>n.classList.remove('dropHere'))})
document.addEventListener('dragover',e=>{
 if(route!=='edit'||dlg.open)return
 if(!dragging&&!e.dataTransfer.types.includes('Files'))return
 e.preventDefault()
 let target=e.target.closest('[data-card]')
 const old=document.querySelector('.dropHere');if(old&&old!==target)old.classList.remove('dropHere')
 if(target&&dragging)target.classList.add('dropHere')
})
document.addEventListener('drop',e=>{
 if(route!=='edit'||dlg.open)return
 e.preventDefault()
 const file=e.dataTransfer.files?.[0]
 if(file){
   if(file.size>15000000||!/\.(ydk|txt|json)$/i.test(file.name))return toast('组卡页支持 YDK、TXT、JSON。图包请从卡图设置导入。',true)
   return file.text().then(t=>readImport(t,file.name))
 }
 if(!dragging)return
 const {id,part,ix}=dragging
 dragging=null
 guarded(()=>{
   let node=e.target.closest('[data-card]'),d=current()
   if(part==='catalog'&&e.target.closest('#deckpane'))return editCard(id,1)
   if(part!=='catalog'&&e.target.closest('.left'))return editCard(id,-1)
   if(node&&node.dataset.part===part){
     const i=+node.dataset.ix
     if(singleCards)frame.move(d,id,ix,i)
     else{
       const ordered=uniq(d[part]),to=ordered.indexOf(d[part][i]),from=ordered.indexOf(id)
       ordered.splice(from,1);ordered.splice(to,0,id);d[part]=ordered.flatMap(x=>rep(x,qty(d[part],x)))
     }
     persist();refreshPane()
   }
 })
})

async function boot(){
 const encoded=$('pack').textContent.trim()
 const bytes=Uint8Array.from(atob(encoded),x=>x.charCodeAt(0))
 const data=JSON.parse(strFromU8(gunzipSync(bytes)))
 C=data.c;S=data.s;license=data.license;wasmLicense=data.wasmLicense
 const orderIds=uniq([...sample().main,...sample().ex,...staples,...dm().main,...dm().ex])
 const orderMap=new Map(orderIds.map((x,i)=>[x,i]))
 catalog=Object.values(C).filter(c=>c.cid&&c.ok&&!c.hide)
 for(let c of catalog)c.search=simple([c.name,c.en,c.cn,String(c.id).padStart(8,'0'),c.cid>0?c.cid:'',c.id===12381100?'白爹 魔导师':c.id===55410871?'极龙 混沌极龙 MAX':c.id===80326401?'祈祷 祈愿':c.id===89631139?'白龙 白嫁':c.id===42097666?'青眼link1':c.id===97268402?'效遮':c.id===27204311?'陨石':''].join(' / '))
 catalog.sort((a,b)=>(orderMap.get(a.id)??999)-(orderMap.get(b.id)??999)||b.cid-a.cid)
 $('load').textContent='载入 '+fmt(catalog.length)+' 张卡片规则…'
 const wasm=Uint8Array.from(atob($('gframe').textContent.trim()),x=>x.charCodeAt(0))
 ;[core,frame]=await Promise.all([init(),loadGFrame(C,wasm),initPictures(C,{popup,btn,select,field,tag,esc,toast,close,preview:()=>preview})])
 try{
  const st=JSON.parse(localStorage.getItem(KEY)||'{}')
  if(st.decks?.length){decks=st.decks;active=st.active;sessions=st.sessions||[];scope=st.scope||'test';favs=st.favs||[]}
 }catch{saved=false}
 if(!decks.length){decks=[sample(),classic(),dm()];active=decks[0].id;persist()}
 go('edit')
 if(desktop?.open)nativeOpen(desktop.open)
}
boot().catch(e=>{console.error(e);app.innerHTML=empty('无法加载引擎。请用新版 Edge / Chrome 打开。<br>'+esc(e.message))})


