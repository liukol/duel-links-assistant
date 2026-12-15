"""Local, same-frame evidence for two otherwise ambiguous battle decisions."""
import re

import numpy as np

from duel_layout_evidence import opaque_picker_rails, wrapped_picker_rails


def _enlarged(frame, reader, rect, minimum):
    from PIL import Image
    from orb_duel import line

    panel=frame.crop(rect)
    area=(0,0,panel.width*2,panel.height*2)
    return line(panel.resize(area[2:],Image.Resampling.LANCZOS),reader,area,minimum)


def _isolated_zero_atk(frame,reader,lane):
    """Recover a separated HUD 'ATK 0', not an absent/OF/DEF/last digit."""
    x,y=lane
    pixels=np.asarray(frame.crop((x-11,y-9,x+49,y+9)),dtype=np.int16)
    red,green,blue=pixels.transpose(2,0,1)
    pale=pixels.min(2)>193
    lowered=(red>155)&(red-green>62)&(red-blue>45)
    # Parse only one HUD ink colour. The following DEF row and the
    # underlying mat can have bright pixels of the other colour.
    for ink in (pale,lowered):
        suffix=ink[:,45:]  # right-aligned digit around x+40
        rows,cols=np.where(suffix)
        if not len(rows):continue
        top,bottom=rows.min(),rows.max()+1
        glyph=suffix[top:bottom,cols.min():cols.max()+1]
        h,w=glyph.shape
        # A single final zero is not enough if ATK could be 600/3000/etc.
        if not (11<=h<=15 and 10<=w<=13) or ink[top:bottom,:45].sum()>3:continue
        if (min(glyph[:2,2:-2].mean(),glyph[-2:,2:-2].mean(),
                glyph[3:-3,:2].mean(),glyph[3:-3,-2:].mean())>=.64
                and glyph[3:-3,4:-4].mean()<=.12):break
    else:return False
    return (_enlarged(frame,reader,(x-45,y-9,x-11,y+12),.90)=='ATK'
            and _enlarged(frame,reader,(x+30,y-10,x+49,y+9),.85)=='0')


def zero_atk_target(bot,frame,reader,legal):
    """Only the current attack against a uniquely mapped legal 0 ATK card."""
    from orb_duel import (_attacking_sword, _picker_heading, _picker_ready,
                          _picker_slot, field_stats, line, target_slot)

    if (frame is None or reader is None or frame.size!=(1626,971)
            or not bot.turn or bot.observed_turn!=bot.turn
            or bot.state not in ('attack_target','battle') or not bot.pending_attacker
            or bot.pending_attacker not in bot.attacked or bot.attack_power<=0
            or bot.planned_defender is not None or bot.planned_defense or bot.bounce
            or bot.panel_pick or bot.waiting or bot.effect or bot.chain_choice or bot.discard
            or not legal or not opaque_picker_rails(frame) or _picker_ready(frame) is not False
            or _picker_heading(frame,reader)!=('attack','选择怪兽为攻击对象。')
            or line(frame,reader,(745,882,883,927),.90)!='确认'
            or line(frame,reader,(921,101,1067,127),.90)!='你战斗步骤'
            or line(frame,reader,(973,61,1050,103),.90)!=f'回合{bot.turn}'):return None
    x,y=bot.pending_attacker
    if (not _attacking_sword(frame,x,y)
            or line(frame,reader,(x-48,y-12,x+48,y+12),.90)!=f'ATK{bot.attack_power}'):return None
    parsed={lane for _,lane in field_stats(frame,reader,True)}
    zeros=[(x,y) for x,y in ((714,329),(813,329),(912,329),(714,425),(912,425))
           if (x,y) not in parsed and _isolated_zero_atk(frame,reader,(x,y))]
    if len(zeros)!=1:return None
    lane=zeros[0]
    pos=target_slot(frame,reader,bot.attack_power,preferred=lane,strict=True,
                    seen_attackers=((0,lane),))
    return pos if pos and _picker_slot(pos) in legal else None


def _linked_log_lane(frame,log_box,lanes,art_box,*,enemy=False):
    """Require a single field counterpart to the art in this attack row."""
    import cv2

    log=np.asarray(frame.crop(log_box))
    a,b,c,d=art_box
    scores=[]
    for x,y in lanes:
        tile=np.asarray(frame.crop((x+a,y+b,x+c,y+d)))
        if enemy:tile=tile[::-1,::-1]
        score=max(float(cv2.matchTemplate(log,cv2.resize(tile,(w,round(w*(d-b)/(c-a)))),
                                          cv2.TM_CCOEFF_NORMED).max())
                  for w in (23,25,27,29,31,33)) if tile.std()>22 else 0
        scores.append((score,(x,y)))
    scores.sort(reverse=True)
    score,lane=scores[0]
    return lane if score>.79 and score-scores[1][0]>.14 else None


def _our_lp(frame,reader):
    from PIL import Image
    from orb_duel import line

    panel=frame.crop((987,723,1152,842))
    with_label=panel.rotate(-16,expand=True,resample=Image.Resampling.BICUBIC)
    digits=panel.rotate(-14,expand=True,resample=Image.Resampling.BICUBIC)
    token=line(with_label,reader,(27,53,175,100),.92)
    if not re.fullmatch(r'LP:[1-9][0-9]{0,4}',token):return None
    value=token[3:]
    return int(value) if line(digits,reader,(55,54,178,98),.97)==value else None


def lethal_book_attacker(frame,reader,turn):
    """A sub-threshold attack is urgent only if its actual target loses our LP."""
    from orb_duel import _attacking_sword, _picker_ready, line

    if (not turn or frame is None or reader is None or frame.size!=(1626,971)
            or not wrapped_picker_rails(frame) or _picker_ready(frame) is not False
            or line(frame,reader,(973,61,1050,103),.90)!=f'回合{turn}'
            or line(frame,reader,(921,101,1067,127),.90)!='对手战斗步骤'
            or line(frame,reader,(483,531,690,553),.90)!='对手宣告了战斗。'
            or line(frame,reader,(482,554,881,582),.90)!='要发动卡的效果吗?'
            or line(frame,reader,(1189,817,1218,834),.90)!='对手'
            or line(frame,reader,(1471,816,1493,832),.90)!='你'
            or line(frame,reader,(1250,866,1304,892),.90)!='攻击'):return None
    life=_our_lp(frame,reader)
    if life is None:return None
    enemies=((714,329),(813,329),(912,329),(714,425),(912,425))
    allies=tuple((x,y) for y in (508,607) for x in (714,813,912))
    attacker=_linked_log_lane(frame,(1178,827,1229,879),enemies,(-21,40,11,67),enemy=True)
    # This sword has to be physically attached to the same card. A scrolled
    # prior combat row can contain both portraits but is not this attack.
    if not attacker or not _attacking_sword(frame,attacker[0],attacker[1]+173):return None
    x,y=attacker
    p=line(frame,reader,(x-48,y-12,x+48,y+12),.90)
    if (not re.fullmatch(r'ATK[1-9][0-9]{0,4}',p) or int(p[3:])<life
            or not re.fullmatch(r'[0-9]{1,5}',line(frame,reader,(x-46,y+8,x+44,y+29),.90))):
        return None  # numeric DEF also excludes a visible Link rating
    victim=_linked_log_lane(frame,(1458,829,1509,879),allies,(-15,-62,16,-33))
    if not victim:return None
    x,y=victim
    shown=line(frame,reader,(x-48,y-12,x+48,y+12),.90)
    if re.fullmatch(r'ATK[0-9]{1,5}',shown):
        power=int(shown[3:])
    elif _isolated_zero_atk(frame,reader,victim):
        power=0
    else:
        return None  # attack position itself is not confirmed
    return attacker if int(p[3:])-power>=life else None
