"""Local, same-frame evidence for two otherwise ambiguous battle decisions."""
import numpy as np

from duel_layout_evidence import opaque_picker_rails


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
