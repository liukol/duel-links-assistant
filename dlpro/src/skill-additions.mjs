// Local presets. Values are engine constants, never arbitrary Lua entered by users.
export const fieldSkills={peak:50913601,power:59197169,sea:22702055,jurassic:10080320}
export const drawSkills={
 destiny:['命运抽卡',2000,'任选一张','aux.TRUE'],
 drawLight:['抽卡预感 · 光',1500,'光属性怪兽','c:IsMonster() and c:IsAttribute(ATTRIBUTE_LIGHT)'],
 drawDark:['抽卡预感 · 暗',1500,'暗属性怪兽','c:IsMonster() and c:IsAttribute(ATTRIBUTE_DARK)'],
 drawEarth:['抽卡预感 · 地',1500,'地属性怪兽','c:IsMonster() and c:IsAttribute(ATTRIBUTE_EARTH)'],
 drawWater:['抽卡预感 · 水',1500,'水属性怪兽','c:IsMonster() and c:IsAttribute(ATTRIBUTE_WATER)'],
 drawFire:['抽卡预感 · 炎',1500,'炎属性怪兽','c:IsMonster() and c:IsAttribute(ATTRIBUTE_FIRE)'],
 drawWind:['抽卡预感 · 风',1500,'风属性怪兽','c:IsMonster() and c:IsAttribute(ATTRIBUTE_WIND)'],
 drawLow:['抽卡预感 · 低星',1500,'4星以下的怪兽','c:IsMonster() and c:IsLevelBelow(4)'],
 drawHigh:['抽卡预感 · 高星',1000,'5星以上的怪兽','c:IsMonster() and c:IsLevelAbove(5)'],
 drawST:['抽卡预感 · 魔陷',1000,'魔法或陷阱','c:IsSpellTrap()']
}
const fieldNames={peak:['山顶的风景','山'],power:['暗之力','暗'],sea:['海的传说','海'],jurassic:['恐龙王国','侏罗纪世界']}
const levelConfigs={levelUp:['等级上升','上升展示怪兽的等级','tc:GetLevel()+lv'],levelDown:['等级下降','下降展示怪兽的等级，最低变成1','math.max(1,tc:GetLevel()-lv)'],levelCopy:['等级复制','变成展示怪兽的等级','lv']}
export const additionalSkills={}
export const levelParts={}
for(const [key,[name,text,lua]] of Object.entries(levelConfigs)){
 additionalSkills[key]=[name,'每场一次，己方 LP 不高于 3000 时，展示手牌的1只怪兽，选择己方场上1只有等级的表侧怪兽。到回合结束，其等级'+text+'。',[name]]
 levelParts[key]=[['exists(tp,levelHand,LOCATION_HAND) and exists(tp,levelField,LOCATION_MZONE) and Duel.GetLP(tp)<=3000',`
  local g=pick(tp,levelHand,LOCATION_HAND,1,1,701)
  Duel.ConfirmCards(1-tp,g)
  local lv=g:GetFirst():GetLevel()
  Duel.ShuffleHand(tp)
  local tc=pick(tp,levelField,LOCATION_MZONE,1,1,706):GetFirst()
  if not tc then return end
  local change=Effect.CreateEffect(e:GetHandler())
  change:SetType(EFFECT_TYPE_SINGLE)
  change:SetCode(EFFECT_CHANGE_LEVEL)
  change:SetValue(${lua})
  change:SetReset(RESETS_STANDARD_PHASE_END)
  tc:RegisterEffect(change)
 `]]
}
for(const [key,[name,value,what]] of Object.entries(drawSkills)){
 additionalSkills[key]=[name,(key==='destiny'?'每场一次。':'')+'累计减少 '+value+' LP 后，可在自己的通常抽牌之前发动。'+(key==='destiny'?'从牌组选择本次抽到的一张卡。':'本次通常抽牌的其中一张将是牌组里随机的'+what+'。')+(key==='drawST'?'起始主卡需要至少3种不同名的魔法或陷阱。':''),[name]]
}
for(const [key,[name,field]] of Object.entries(fieldNames)){
 additionalSkills[key]=[name,'开局时从卡组外将场地魔法「'+field+'」表侧放到己方场地区，正常适用效果。',[]]
}
export const trackLP=`
local lost=0
local remembered=nil
local function watchLP(c)
 local tp=c:GetOwner()
 remembered=Duel.GetLP(tp)
 local w=Effect.CreateEffect(c)
 w:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS)
 w:SetCode(EVENT_ADJUST)
 w:SetOperation(function()
  local now=Duel.GetLP(tp)
  if now<remembered then lost=lost+(remembered-now) end
  remembered=now
 end)
 Duel.RegisterEffect(w,tp)
end
`
export function predraw(k){
 const [,delta,,filter]=drawSkills[k],manual=k==='destiny'
 return `local s,id=GetID()
local once=false
${trackLP}
local function eligible(c) return ${manual?'true':filter} end
function s.initial_effect(c)
 watchLP(c)
 aux.AddPreDrawSkillProcedure(c,1,false,s.con,s.op)
end
function s.con(e,tp)
 return not once and Duel.IsTurnPlayer(tp) and Duel.GetCurrentChain()==0 and Duel.GetDrawCount(tp)>0
 and lost>=${delta} and Duel.IsExistingMatchingCard(eligible,tp,LOCATION_DECK,0,1,nil)
end
function s.op(e,tp)
 if not Duel.SelectYesNo(tp,aux.Stringid(id,0)) then return end
 local g=Duel.GetMatchingGroup(eligible,tp,LOCATION_DECK,0,nil)
 if #g==0 then return end
 local pick
 ${manual?'Duel.Hint(HINT_SELECTMSG,tp,707) pick=g:Select(tp,1,1,nil):GetFirst()':'pick=g:RandomSelect(tp,1):GetFirst()'}
 if not pick then return end
 Duel.Hint(HINT_SKILL_FLIP,tp,id)
 lost=0
 once=${manual?'true':'false'}
 Duel.ShuffleDeck(tp)
 Duel.MoveSequence(pick,SEQ_DECKTOP)
 Duel.DisableShuffleCheck()
end`
}

