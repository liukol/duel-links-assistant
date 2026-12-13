import tempfile
import unittest
from unittest.mock import Mock, patch
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image
import numpy as np

import orb_duel as orb
import task_queue as queue
from duel_assist import load_config
from earnings import Earnings, dashboard, experience


class SettlementTests(unittest.TestCase):
    def test_one_read_per_result(self):
        m=Earnings()
        m.result('event','你赢了')
        for _ in range(2):
            m.record('xp',experience('16925（＋500）'))
            m.record('score',4400)
            m.gift('宝石×20')
        m.result('red','你输了',[3,6])
        m.result('event','保存重放')
        data=m.report(1800,dict(characters=0))
        top,rows,notes=dashboard(data)
        self.assertEqual(rows[0],('EVENT',2,'1 / 0','100%','500 *',4400,'—'))
        self.assertEqual(rows[1][-1],'9')
        self.assertEqual(top[-1][1],'20')
        self.assertEqual(Earnings(dict(earnings=data,total_duels=3)).rows,m.rows)

    def test_legacy_session(self):
        m=Earnings(dict(total_duels=5))
        self.assertEqual(m.rows['other']['count'],5)

    def test_footer(self):
        for n in [0,9,30]:
            self.assertEqual(orb.parse_remaining(f'今日还可获得最多 {n} 个敬意宝珠'),n)
        self.assertEqual(orb.parse_remaining('今日已获得敬意宝珠已达上限'),0)
        for msg in ['敬意宝珠兑换','今日剩余31敬意宝珠','今天还可获得-1个敬意宝珠',
                    '每日最多30个敬意宝珠','今日还可获得2个敬意宝珠今日还可获得0个敬意宝珠']:
            self.assertIsNone(orb.parse_remaining(msg))

    def test_schedule(self):
        t=datetime(2026,12,12,5,tzinfo=timezone.utc).timestamp()
        self.assertNotEqual(orb.day_key(t-1),orb.day_key(t))
        with tempfile.TemporaryDirectory() as root:
            orb.save_daily(root,0)
            with patch.object(orb,'day_key',return_value='later'):
                self.assertEqual(orb.daily(root),{})
            self.assertRaises(ValueError,orb.save_daily,root,False)

    def test_double_read_and_conflict(self):
        with tempfile.TemporaryDirectory() as root:
            r=Mock(stop_requested=False,metrics=Earnings())
            r.metrics.result('orb','你赢了')
            r.metrics.read_rewards=Mock()
            s=orb.OrbSession(root,{},r,0)
            s.stage='reward'
            orb.save_daily(root,3)
            with patch.object(orb,'read_remaining',side_effect=[0,None,1,0,0,1,1]),patch.object(orb,'line',return_value='下一步'):
                for i in range(4):
                    self.assertIsNone(s.settle(None,None))
                    self.assertEqual(orb.daily(root)['remaining'],3)
                self.assertTrue(s.settle(None,None))
                self.assertTrue(s.end_after)
                self.assertEqual(r.metrics.rows['orb']['orbs'],3)
                self.assertIsNone(s.settle(None,None))
                self.assertRaises(RuntimeError,s.settle,None,None)

    def test_quota_skips_match(self):
        with tempfile.TemporaryDirectory() as root,patch.object(orb,'navigation',return_value=('match',(.5,.8))):
            orb.save_daily(root,0)
            s=orb.OrbSession(root,{},Mock(stop_requested=False),0)
            self.assertEqual(s.navigate(None,None)[1],'回到主界面')

    def test_pvp_isolation(self):
        base=load_config(Path(queue.__file__).with_name('config.json'))
        plan=dict(loop=False,fast=True,pve_memory_win=True,animation_speed_enabled=True,
                  pve_score_10000=True,tasks=[dict(kind='orb',duel_limit=1)])
        r=queue.TaskRunner(base,plan,Mock(),Mock())
        self.assertEqual(plan['tasks'][0]['duel_limit'],0)
        for cfg in (r.base,queue.task_config(base,plan['tasks'][0])):
            for key in ['pve_memory_win','pve_score_10000','animation_speed_enabled']:
                self.assertFalse(cfg[key])
            self.assertFalse(cfg['custom_assessment']['enabled'])

    def test_day_rollover(self):
        base=load_config(Path(queue.__file__).with_name('config.json'))
        with tempfile.TemporaryDirectory() as root,patch.object(queue,'ROOT',Path(root)):
            r=queue.TaskRunner(base,dict(loop=True,fast=True,tasks=[dict(kind='orb')]),Mock(),Mock())
            clock=['today']
            orb.save_daily(root,0)
            def tick(_):
                clock[0]='tomorrow'
            def run():
                r.controls.quit_requested=True
                return False
            with patch.object(orb,'day_key',side_effect=lambda:clock[0]),patch.object(queue.time,'sleep',tick),patch.object(orb.OrbSession,'run',side_effect=run) as start:
                orb.save_daily(root,0)
                r._run_tasks()
                start.assert_called_once()
                self.assertEqual(clock[0],'tomorrow')

    def test_jaden_hand_priority(self):
        j=orb.Jaden({})
        hand=[(name,(.5,.93)) for name in ('fusion','gardna','alias')]
        with patch.object(orb,'phase_visible',return_value=True),patch.object(orb,'card_matches',return_value=hand):
            self.assertIn('alias',j.step(None,None,'你行动',2)[1])
            with patch.object(orb,'line',return_value='召唤'):
                self.assertIn('通常召唤',j.step(None,None,'你行动',2)[1])
            self.assertIn('fusion',j.step(None,None,'你行动',2)[1])

    def test_attack_checks_power_and_button(self):
        j=orb.Jaden({})
        f=Image.new('RGB',(1626,971))
        def stats(frame,reader,enemy=False):
            return [(2000,(714,329))] if enemy else [(1900,(714,607)),(3200,(813,607))]
        with patch.object(orb,'field_stats',side_effect=stats),patch.object(orb,'phase_visible',return_value=True):
            self.assertIn('3200',j.step(f,None,'你战斗',2)[1])
            with patch.object(orb,'line',return_value='攻击') as label:
                self.assertEqual(j.step(f,None,'你战斗',2)[1],'发动攻击')
                label.assert_called_once_with(f,None,(778,736,845,769),.56)
            j.state='battle'
            self.assertEqual(j.step(f,None,'你战斗',2)[1],'打开阶段菜单')

    def test_wait_for_material_grid(self):
        j=orb.Jaden({})
        with patch.object(orb,'phase_visible',return_value=True),patch.object(orb,'blue_ratio',return_value=.9),patch.object(orb,'line',side_effect=['选择融合素材','','']),patch.object(orb,'card_matches') as cards:
            self.assertIsNone(j.modal(None,None))
            cards.assert_not_called()

    def test_glowing_atk_digits(self):
        with patch.object(orb,'line',side_effect=['','DEF3500','RTK3S00','ATKS','ATK3S00','RTK3500']):
            self.assertEqual(list(orb.field_stats(None,None)),[(3500,(912,508)),(3500,(813,607)),(3500,(912,607))])

    def test_budget_for_interruption(self):
        self.assertFalse(orb.enough_damage([3200],800,0,True))
        self.assertTrue(orb.enough_damage([1900,3200],800,0,True))
        self.assertTrue(orb.enough_damage([3200,1900],500,1,False))
        self.assertFalse(orb.enough_damage([3200,1900],500,1,True))
        self.assertFalse(orb.enough_damage([3200],None,0,False))
        self.assertFalse(orb.enough_damage([3200,600],800,1,False))

    def test_skip_fusion_only_after_first_turn(self):
        f=Image.new('RGB',(1626,971))
        with patch.object(orb,'can_finish',return_value=True),patch.object(orb,'phase_visible',return_value=True),patch.object(orb,'card_matches',return_value=[('fusion',(.45,.9))]):
            j=orb.Jaden({})
            self.assertIn('fusion',j.step(f,None,'你行动',1)[1])
            self.assertEqual(j.step(f,None,'你行动',3)[1],'打开阶段菜单')
            self.assertFalse(j.tried)

    def test_match_only_legal_weaker_target(self):
        f=Image.new('RGB',(1626,971))
        tile=Image.fromarray(np.random.default_rng(17).integers(0,256,(34,34,3),dtype=np.uint8))
        f.paste(tile,(796,356))
        with patch.object(orb,'field_stats',return_value=[(900,(813,329))]):
            self.assertIsNone(orb.target_slot(f,None,1900))
            f.paste(tile.resize((36,36),Image.Resampling.BILINEAR),(635,621))
            self.assertEqual(orb.target_slot(f,None,1900),orb.px(652,639))
            self.assertIsNone(orb.target_slot(f,None,900))

    def test_two_line_chain_prompt(self):
        f=Image.new('RGB',(1626,971),'blue')
        for msg,expected in [('对手宣告了战斗。','选择死灵守卫者'),('你宣告了战斗。','不追加连锁'),('对手成功地通常召唤','不追加连锁')]:
            with patch.object(orb,'line',side_effect=['对果吗?','发动效果',msg]),patch.object(orb,'phase_visible',return_value=True),patch.object(orb,'blue_ratio',side_effect=[.9,.1,.9] if msg.startswith('对手宣告') else [.9,.9]),patch.object(orb,'card_matches',return_value=[('gardna',(.33,.66))]):
                self.assertEqual(orb.Jaden({}).modal(f,None)[1],expected)

    def test_support_priority(self):
        with patch.object(orb,'board_load',return_value=(1,True)),patch.object(orb,'field_stats',side_effect=[[(3500,(813,329))],[(1900,(813,607))]]):
            self.assertIsNone(orb.support_choice(None,None,{'book','cyclone'},1))
            self.assertEqual(orb.support_choice(None,None,{'book','cyclone'},2),'cyclone')
            self.assertEqual(orb.support_choice(None,None,{'book'},2),'book')

    def test_enemy_slot_needs_two_borders(self):
        f=Image.new('RGB',(1626,971))
        for x in (545-37,545+37):
            f.paste((10,45,156),(x,604,x+2,671))
        f.paste((137,20,20),(615,604,617,671))
        self.assertEqual(orb.legal_enemy_slots(f),[])
        f.paste((137,20,20),(689,604,691,671))
        self.assertEqual(orb.legal_enemy_slots(f),[(652,639)])

    def test_discard_preserves_fusion(self):
        j=orb.Jaden({})
        j.effect='trap'
        j.discard=True
        cards=[('fusion',(.33,.66)),('gardna',(.40,.66))]
        with patch.object(orb,'phase_visible',return_value=True),patch.object(orb,'blue_ratio',side_effect=[.9,.1]),patch.object(orb,'line',side_effect=['1张卡','确认','从你的手卡弃掉']),patch.object(orb,'card_matches',return_value=cards),patch.object(orb,'card_side',return_value='own'):
            self.assertEqual(j.modal(None,None)[0],(.40,.66))

    def test_replay_confirm_or_decline(self):
        j=orb.Jaden({})
        j.attack_power=1900
        for power,expected in [(1200,'倒回继续攻击'),(2300,'倒回取消攻击')]:
            with patch.object(orb,'phase_visible',return_value=False),patch.object(orb,'blue_ratio',return_value=.9),patch.object(orb,'line',side_effect=['确认','发生倒回。要继续攻击吗?']),patch.object(orb,'field_stats',return_value=[(power,(714,329))]):
                self.assertEqual(j.modal(None,None)[1],expected)

    def test_selected_trap_survives_zoom(self):
        j=orb.Jaden({})
        j.chain_choice=('trap','雷破')
        with patch.object(orb,'phase_visible',return_value=True),patch.object(orb,'blue_ratio',return_value=.9),patch.object(orb,'line',side_effect=['对手即将结束其回合','发动效果','雷破']):
            self.assertEqual(j.modal(None,None)[1],'发动雷破')
            self.assertTrue(j.discard)
            self.assertIsNone(j.chain_choice)

    def test_position_change_label(self):
        j=orb.Jaden({})
        j.begin(4)
        j.state='position'
        with patch.object(orb,'line',side_effect=['攻击状态','改为']):
            self.assertEqual(j.step(None,None,'你行动',4)[1],'转为攻击表示')

    def test_inverted_enemy_art_in_fifth_slot(self):
        f=Image.new('RGB',(1626,971))
        tile=Image.fromarray(np.random.default_rng(9).integers(0,256,(28,34,3),dtype=np.uint8))
        f.paste(tile,(796,373))
        f.paste(tile.transpose(Image.Transpose.ROTATE_180).resize((37,31),Image.Resampling.BILINEAR),(955,620))
        with patch.object(orb,'field_stats',return_value=[(1400,(813,329))]):
            self.assertEqual(orb.target_slot(f,None,3500),orb.px(973,639))

    def test_draw_waits_for_arrow_after_dialogue(self):
        j=orb.Jaden({})
        f=Image.new('RGB',(1626,971))
        def draw():return j.step(f,None,'你抽卡步骤',3)
        with patch.object(orb,'line',return_value='') as read,patch.object(orb,'large_card',return_value=False) as large,patch.object(orb,'turn_dialogue',return_value=False) as talk:
            self.assertIsNone(draw())
            talk.return_value=True
            self.assertEqual(draw()[1],'跳过回合对白')
            self.assertIsNone(draw())
            talk.return_value=False
            read.return_value='抽卡'
            self.assertEqual(draw()[1],'抽牌')
            large.return_value=True
            self.assertEqual(draw()[1],'跳过抽卡展示')
            self.assertIsNone(draw())
            with patch.object(orb,'phase_visible',return_value=True):
                self.assertIsNone(j.step(f,None,'你抽卡步骤',5))

    def test_dialogue_only_once_per_animation(self):
        j=orb.Jaden({})
        f=Image.new('RGB',(1626,971))
        with patch.object(orb,'turn_dialogue',return_value=True):
            self.assertEqual(j.step(f,None,'你行动步骤',3)[1],'跳过决斗对白')
            self.assertIsNone(j.step(f,None,'你行动步骤',3))
        with patch.object(orb,'large_card',return_value=True):
            self.assertEqual(j.step(f,None,'你行动步骤',3)[1],'跳过卡片展示')
            self.assertIsNone(j.step(f,None,'你行动步骤',3))

    def test_visible_attackers(self):
        j=orb.Jaden({})
        f=Image.new('RGB',(1626,971))
        def ocr(frame,reader,rect,*args):
            return {(666,496):'ATK3200',(765,595):'RTK1900'}.get(rect[:2],'')
        with patch.object(orb,'line',side_effect=ocr),patch.object(orb,'phase_visible',return_value=True):
            self.assertIn('3200',j.step(f,None,'你战斗步骤',2)[1])
            j.state='battle'
            self.assertIn('1900',j.step(f,None,'你战斗步骤',2)[1])

    def test_optional_prompt_wins_over_summon_text(self):
        j=orb.Jaden({})
        f=Image.new('RGB',(1626,971),'blue')
        with patch.object(orb,'line',side_effect=lambda f,r,rect,*a:{(482,538):'对手成功地反转召唤了一个怪兽',(745,882):'发动效果'}.get(rect[:2],'')):
            self.assertEqual(j.modal(f,None)[1],'不追加连锁')

    def test_event_badge_only_on_rail(self):
        from game_vision import PortraitFinder
        f=Image.new('RGB',(1626,971))
        finder=Mock()
        finder.find.return_value=[]
        reader=Mock()
        reader.boxes.return_value=[(np.full((4,2),[98,466]),'EVENT',.98),
                                   (np.full((4,2),[4,400]),'EVENT',.95),
                                   (np.full((4,2),[98,45]),'EVENT',.98)]
        result=PortraitFinder.home_targets(finder,f,{},reader)
        self.assertEqual([t.name for t in result],['event'])
        self.assertAlmostEqual(result[0].position[1],.655,places=2)
