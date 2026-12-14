"""Reproducible battle-only comparison. No window capture, input, or network."""
from argparse import ArgumentParser
from collections import Counter
from random import Random
from unittest.mock import patch

import orb_duel as orb


def battle(allies, enemies, use_new, life=None):
    ours=list(enumerate(allies))
    theirs=list(enumerate(enemies))
    damage=removed=0
    while ours:
        if use_new:
            _,move=orb.attack_plan([(p,i) for i,p in ours],[(p,j) for j,p in theirs],None if life is None else life-damage)
            if not move:break
            (_,i),j=move
        elif theirs:
            j,defense=min(theirs,key=lambda x:x[1])
            possible=[(p,i) for i,p in ours if p>defense]
            if not possible:break
            _,i=min(possible)
        else:
            i,_=max(ours,key=lambda x:x[1])
            j=None
        power=dict(ours)[i]
        ours=[unit for unit in ours if unit[0]!=i]
        if j is None:
            damage+=power
        else:
            damage+=power-dict(theirs)[j]
            theirs=[unit for unit in theirs if unit[0]!=j]
            removed+=1
        if life is not None and damage>=life:break
    return removed,damage


def run(seed=613, cases=4000):
    rng=Random(seed)
    counts=Counter()
    groups=[('Kaiba: large monsters',(1500,2500,3000,3100,4500)),
            ('Yugi: front and potential back row',(1600,2000,2500,2600,2800)),
            ('Zane: varied fusion ATK',(1600,2100,2800,4000)),
            ('other visible attackers',(900,1600,1800,2400,2500,3000,3300))]
    with (patch.object(orb,'opponent_lp') as lp,
          patch.object(orb,'board_load') as load,
          patch.object(orb,'field_stats') as stats,
          patch.object(orb,'line',return_value='')):
        for n in range(cases):
            group, pool=groups[n%len(groups)]
            allies=rng.choices((600,900,1900,2500,2700,3000,3200,3500),k=rng.randint(1,3))
            enemies=rng.choices(pool,k=rng.randint(0,3))
            life=rng.choice((100,300,500,900,1200,1600,2400,3200,4000))
            backrow=rng.random()<(.6 if group.startswith('Yugi') else .25)
            lp.return_value=life
            load.return_value=(len(enemies),backrow)
            stats.side_effect=lambda frame,reader,enemy=False: (
                [(p,(714+99*i,329)) for i,p in enumerate(enemies)] if enemy else
                [(p,(714+99*i,607)) for i,p in enumerate(allies)])
            for label,new,predict in (
                    ('old',False,len(enemies)+int(backrow)<3 and
                     orb.enough_damage(allies,life,len(enemies),backrow)),
                    ('new',True,orb.can_finish(object(),None))):
                removed,damage=battle(allies,enemies,new,life)
                counts[label,'cleared']+=removed
                counts[label,'battle_lethal']+=damage>=life
                counts[label,'false_skip']+=predict and damage<life
                counts[label,'clean_true_skip']+=predict and damage>=life and not backrow
                counts[label,'risky_skip_with_backrow']+=predict and backrow
    return counts


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,default=613)
    parser.add_argument('--cases',type=int,default=4000)
    args=parser.parse_args()
    result=run(args.seed,args.cases)
    print(f'{args.cases} synthetic boards | seed {args.seed} | not a PvP win-rate estimate')
    for key in ('cleared','battle_lethal','false_skip','clean_true_skip','risky_skip_with_backrow'):
        print(f'{key:25} old {result["old",key]:5} -> new {result["new",key]:5}')
