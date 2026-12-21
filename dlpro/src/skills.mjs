import {levelParts,additionalSkills,trackLP,predraw,drawSkills} from './skill-additions.mjs'
export const skills={
blue:['青眼 · 混沌极龙','测试技能，按用户修正版。每项每场一次。① 展示青眼怪兽或记载白龙的魔法，回手中一张到牌组。盖白龙，本回合可翻开。检索最多两张记述白龙的卡或极龙，再获得混沌形态。② 对方有怪兽时，从牌组盖最多两张相关魔陷并允许当回合使用，可变更对方一只怪兽表示。',['① 白龙调度','② 盖卡与转守']],
master:['青眼之主','主卡需至少15张青眼白龙或记述它的卡。① 展示青眼怪兽，检索白龙或相关卡，卡组外究极龙和混沌战士送墓。② 我方有青眼怪兽或仅对方有怪兽时，盖一张记述白龙的魔陷并允许本回合发动。各一次。',['① 检索与堆墓','② 调度魔陷']],
tie:['羁绊的力量','每回合一次。自己表侧怪兽本回合加攻，数值为自己场上怪兽数 × 100。',['全场加攻']],
beat:['强攻压制','每场一次。己方表侧5星以上怪兽本回合加攻，数值为己方表侧5星以上怪兽数 × 300。',['高星加攻']],
swap:['袖口藏卡','每场一次。累计减少至少1000 LP 后，手牌回牌组一张再抽一张。',['换一张']],
lp:['生命值增加 α','开局多1000 LP。本技能被动生效。',[]],
custom:['自定义技能','设置条件、次数和动作，构建自己的测试技能。数值和卡号由本地模板生成，不执行外部脚本。',['自定义动作']],
...additionalSkills,
none:['无技能','不发动任何技能。',[]]}
const head=`local s,id=GetID()
local used=0
local last=-1
local function levelHand(c) return c:IsMonster() and c:HasLevel() end
local function levelField(c) return c:IsFaceup() and c:HasLevel() end
local function blue(c) return c:IsMonster() and c:IsSetCard(SET_BLUE_EYES) end
local function white(c) return c:IsCode(89631139) end
local function related(c) return white(c) or c:ListsCode(89631139) end
local function fetch(c) return c:IsCode(55410871) or c:ListsCode(89631139) end
local function reveal(c) return blue(c) or (c:IsSpell() and c:ListsCode(89631139)) end
local function st(c) return c:IsSpellTrap() and (c:ListsCode(89631139) or c:ListsArchetype(SET_BLUE_EYES)) and not c:IsType(TYPE_FIELD) end
local function oldst(c) return c:IsSpellTrap() and c:ListsCode(89631139) and not c:IsType(TYPE_FIELD) end
local function movable(c) return not c:IsType(TYPE_LINK) and not c:IsHasEffect(EFFECT_CANNOT_CHANGE_POSITION) end
local function big(c) return c:IsFaceup() and c:IsLevelAbove(5) end
local function exists(tp,f,loc) return Duel.IsExistingMatchingCard(f,tp,loc,0,1,nil) end
local function pick(tp,f,loc,mi,ma,h)
 Duel.Hint(HINT_SELECTMSG,tp,h)
 return Duel.SelectMatchingCard(tp,f,tp,loc,0,mi,ma,nil)
end
local function show(tp,f)
 local g=pick(tp,f,LOCATION_HAND,1,1,701)
 Duel.ConfirmCards(1-tp,g)
 Duel.ShuffleHand(tp)
end
local function back(tp)
 local g=pick(tp,aux.TRUE,LOCATION_HAND,1,1,702)
 Duel.SendtoDeck(g,tp,SEQ_DECKSHUFFLE,REASON_RULE)
end
local function gain(tp,g)
 if not g then return end
 Duel.SendtoHand(g,tp,REASON_RULE)
 Duel.ConfirmCards(1-tp,g)
end
local function place(tp,c,e)
 if not c then return end
 Duel.SSet(tp,c)
 local et=Effect.CreateEffect(e:GetHandler())
 et:SetType(EFFECT_TYPE_SINGLE)
 et:SetProperty(EFFECT_FLAG_CANNOT_DISABLE)
 et:SetCode(c:IsTrap() and EFFECT_TRAP_ACT_IN_SET_TURN or EFFECT_QP_ACT_IN_SET_TURN)
 et:SetReset(RESETS_STANDARD_PHASE_END)
 c:RegisterEffect(et)
end
local function buff(tp,f,val,e)
 local g=Duel.GetMatchingGroup(f,tp,LOCATION_MZONE,0,nil)
 for c in g:Iter() do
 local b=Effect.CreateEffect(e:GetHandler())
 b:SetType(EFFECT_TYPE_SINGLE)
 b:SetCode(EFFECT_UPDATE_ATTACK)
 b:SetValue(val)
 b:SetReset(RESETS_STANDARD_PHASE_END)
 c:RegisterEffect(b)
 end
end
function s.initial_effect(c)
 aux.AddSkillProcedure(c,1,false,s.con,s.op)
end
`
const parts={...levelParts,
blue:[['exists(tp,reveal,LOCATION_HAND) and (exists(tp,white,LOCATION_DECK) or exists(tp,white,LOCATION_HAND)) and Duel.GetLocationCount(tp,LOCATION_MZONE)>0',`
 show(tp,reveal)
 local can=exists(tp,white,LOCATION_DECK)
 local r=pick(tp,can and aux.TRUE or white,LOCATION_HAND,1,1,702)
 Duel.SendtoDeck(r,tp,SEQ_DECKSHUFFLE,REASON_RULE)
 local c=Duel.GetFirstMatchingCard(white,tp,LOCATION_DECK,0,nil)
 if c then Duel.MoveToField(c,tp,tp,LOCATION_MZONE,POS_FACEDOWN_DEFENSE,true) end
 local g=pick(tp,fetch,LOCATION_DECK,0,2,703)
 if #g>0 then gain(tp,g) end
 gain(tp,Duel.CreateToken(tp,21082832))
 Duel.ShuffleDeck(tp)`],
['Duel.GetFieldGroupCount(tp,0,LOCATION_MZONE)>0 and ((exists(tp,st,LOCATION_DECK) and Duel.GetLocationCount(tp,LOCATION_SZONE)>0) or Duel.IsExistingMatchingCard(movable,tp,0,LOCATION_MZONE,1,nil))',`
 local n=math.min(2,Duel.GetLocationCount(tp,LOCATION_SZONE))
 if n>0 and exists(tp,st,LOCATION_DECK) then
 local g=pick(tp,st,LOCATION_DECK,0,n,704)
 for c in g:Iter() do place(tp,c,e) end
 Duel.ShuffleDeck(tp)
 end
 if Duel.IsExistingMatchingCard(movable,tp,0,LOCATION_MZONE,1,nil) then
 Duel.Hint(HINT_SELECTMSG,tp,705)
 local g=Duel.SelectMatchingCard(tp,movable,tp,0,LOCATION_MZONE,0,1,nil)
 if #g>0 then Duel.ChangePosition(g,POS_FACEUP_DEFENSE,POS_FACEUP_DEFENSE,POS_FACEUP_ATTACK,POS_FACEUP_ATTACK) end
 end`]],
master:[['exists(tp,blue,LOCATION_HAND) and exists(tp,related,LOCATION_DECK)',`
 show(tp,blue)
 gain(tp,pick(tp,related,LOCATION_DECK,1,1,703))
 Duel.SendtoGrave(Duel.CreateToken(tp,23995346),REASON_RULE)
 Duel.SendtoGrave(Duel.CreateToken(tp,5405694),REASON_RULE)
 Duel.ShuffleDeck(tp)`],['(Duel.IsExistingMatchingCard(function(c) return c:IsFaceup() and blue(c) end,tp,LOCATION_MZONE,0,1,nil) or (Duel.GetFieldGroupCount(tp,LOCATION_MZONE,0)==0 and Duel.GetFieldGroupCount(tp,0,LOCATION_MZONE)>0)) and exists(tp,oldst,LOCATION_DECK) and Duel.GetLocationCount(tp,LOCATION_SZONE)>0',`place(tp,pick(tp,oldst,LOCATION_DECK,1,1,704):GetFirst(),e)
 Duel.ShuffleDeck(tp)`]],
tie:[['exists(tp,Card.IsFaceup,LOCATION_MZONE)','buff(tp,Card.IsFaceup,100*Duel.GetFieldGroupCount(tp,LOCATION_MZONE,0),e)']],
beat:[['exists(tp,big,LOCATION_MZONE)','buff(tp,big,300*Duel.GetMatchingGroupCount(big,tp,LOCATION_MZONE,0,nil),e)']],
swap:[['Duel.GetFieldGroupCount(tp,LOCATION_HAND,0)>0','back(tp) Duel.Draw(tp,1,REASON_RULE)']]}
export const int=(v,max=99999,min=0)=>Math.max(min,Math.min(max,Math.floor(Number(v)||0)))
function singleAction(c,C){
 const id=int(c.id,999999999),amt=int(c.amount,4000,1),f='function(c) return c:IsCode('+id+') end'
 let ok=['true','Duel.GetFieldGroupCount(tp,0,LOCATION_MZONE)>0','Duel.GetFieldGroupCount(tp,LOCATION_MZONE,0)==0','Duel.GetLP(tp)<='+int(c.lp,16000),'Duel.GetTurnCount()>='+int(c.round,99)][int(c.condition,4)]
 let a={returnHand:['Duel.GetFieldGroupCount(tp,LOCATION_HAND,0)>0','back(tp) Duel.ShuffleDeck(tp)'],
 discard:['Duel.GetFieldGroupCount(tp,LOCATION_HAND,0)>0','Duel.SendtoGrave(pick(tp,aux.TRUE,LOCATION_HAND,1,1,708),REASON_RULE)'],
 toGrave:['exists(tp,'+f+',LOCATION_DECK)','Duel.SendtoGrave(pick(tp,'+f+',LOCATION_DECK,1,1,709),REASON_RULE) Duel.ShuffleDeck(tp)'],
 setDeck:['Duel.GetLocationCount(tp,LOCATION_SZONE)>0 and exists(tp,'+f+',LOCATION_DECK)','place(tp,pick(tp,'+f+',LOCATION_DECK,1,1,704):GetFirst(),e) Duel.ShuffleDeck(tp)'],
 activateField:['true','Duel.MoveToField(Duel.CreateToken(tp,'+id+'),tp,tp,LOCATION_FZONE,POS_FACEUP,true)'],
 extra:['true','Duel.SendtoDeck(Duel.CreateToken(tp,'+id+'),tp,SEQ_DECKBOTTOM,REASON_RULE)'],
 draw:['Duel.GetFieldGroupCount(tp,LOCATION_DECK,0)>='+Math.min(amt,3),'Duel.Draw(tp,'+Math.min(amt,3)+',REASON_RULE)'],atk:['exists(tp,Card.IsFaceup,LOCATION_MZONE)','buff(tp,Card.IsFaceup,'+amt+',e)'],life:['true','Duel.SetLP(tp,Duel.GetLP(tp)+'+amt+')'],swap:['Duel.GetFieldGroupCount(tp,LOCATION_HAND,0)>0','back(tp) Duel.Draw(tp,1,REASON_RULE)'],find:['exists(tp,'+f+',LOCATION_DECK)','gain(tp,pick(tp,'+f+',LOCATION_DECK,1,1,703)) Duel.ShuffleDeck(tp)'],give:['true','gain(tp,Duel.CreateToken(tp,'+id+'))'],mill:['true','Duel.SendtoGrave(Duel.CreateToken(tp,'+id+'),REASON_RULE)'],put:['Duel.GetLocationCount(tp,LOCATION_MZONE)>0','Duel.MoveToField(Duel.CreateToken(tp,'+id+'),tp,tp,LOCATION_MZONE,POS_FACEUP_ATTACK,true)'],set:['Duel.GetLocationCount(tp,LOCATION_SZONE)>0','place(tp,Duel.CreateToken(tp,'+id+'),e)']}[c.action]
 if(!Array.isArray(a))return []
 if(['give','find','mill','put','set','toGrave','setDeck','activateField','extra'].includes(c.action)&&!C[id]?.ok)return []
 return [['('+ok+') and ('+a[0]+')',a[1]]]
}
function makeCustom(cfg,C){
 let out=[]
 for(let part of [cfg,cfg.second].filter(Boolean)){
   const record=singleAction(part,C)[0]
   if(!record)continue
   let [condition,operation]=record
   for(let step of (part.after||[]).slice(0,2)){
     const follow=singleAction({...step,condition:0},C)[0]
     if(follow)operation+='\n if '+follow[0]+' then '+follow[1]+' end'
   }
   out.push([condition,operation])
 }
 return out
}
export function makeScript(setup,C,start){
 let files={}
 for(let p of [0,1]){
 let sk=setup.skills[p],cfg=setup.custom?.[p]||{}
 if(Object.hasOwn(drawSkills,sk)){files['c'+(start+p*10)+'.lua']=predraw(sk).replace('local tp=c:GetOwner()','local tp='+p);continue}
 let arr=sk==='custom'?makeCustom(cfg,C):parts[sk]||[]
 for(let i=0;i<arr.length;i++){
 let [cond,op]=arr[i],max=sk==='tie'?999:sk==='custom'?int((i?cfg.second:cfg).times,99,1):1
 if(sk==='swap')cond+=' and lost>=1000'
 if(sk==='blue'&&i===1&&setup.strictField)cond=cond.replaceAll('tp,st,','tp,strictst,'),op=op.replaceAll('tp,st,','tp,strictst,')
 files['c'+(start+p*10+i)+'.lua']=(sk==='swap'?head.replace('local used=0',trackLP.replace('local tp=c:GetOwner()','local tp='+p)+'\nlocal used=0').replace(' aux.AddSkillProcedure',' watchLP(c)\n aux.AddSkillProcedure'):head)+`
local function strictst(c) return c:IsSpellTrap() and c:ListsArchetype(SET_BLUE_EYES) and not c:IsType(TYPE_FIELD) end
function s.con(e,tp)
 return aux.CanActivateSkill(tp) and last~=Duel.GetTurnCount() and used<${max} and (${cond})
end
function s.op(e,tp)
 used=used+1
 last=Duel.GetTurnCount()
 Duel.Hint(HINT_SKILL_FLIP,tp,id)
 ${op}
end`
 }
 }
 return files
}
