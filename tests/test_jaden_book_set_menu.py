"""An OCR comma on the far-right Set button is not permission to Activate."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui


class BookSetMenu(unittest.TestCase):
    def setUp(self):
        self.frame=Image.new('RGB',(1626,971))
        self.labels={(683,732,813,778):'发动效果',(759,730,870,780):'效果放',
                     (844,733,928,778):'放置,',(584,232,980,268):'月之书',
                     (973,61,1050,103):'回合4',(584,232,720,268):'月之书',
                     (25,550,152,588):'月之书',(831,730,917,778):'放置',
                     (844,735,908,768):'放置'}
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,b,c:self.labels.get(b,'')))

    def play(self,**changes):
        j=ui.Jaden({})
        j.begin(4)
        j.state='hand'
        j.target=('set','book')
        j.tried.add('book')
        j.hand_point=ui.px(815,905)
        j.action_time=ui.time.monotonic()
        for name,value in changes.items():setattr(j,name,value)
        action=j.step(self.frame,None,'你行动步骤',4)
        self.assertIsNone(j.effect)
        if not j.set_turn:self.assertEqual(action[1],'收起卡片')
        return action

    def test_requires_fresh_set_selection_and_both_exact_reads(self):
        self.assertEqual(self.play(),(ui.px(874,715),'盖放 · book'))
        for attr,value in [('hand_point',None),('tried',set()),('observed_turn',3),
                           ('action_time',ui.time.monotonic()-8),('waiting',True),
                           ('chain_choice',('book','月之书')),('pending_trap_hand_count',1)]:
            with self.subTest(attr=attr):
                self.assertEqual(self.play(**{attr:value})[1],'收起卡片')
        for rect,values in [((844,733,928,778),('不能放置','放置失败','')),
                            ((831,730,917,778),('发动效果','放置,','')),
                            ((844,735,908,768),('不能放置','')),
                            ((584,232,720,268),('日全食之书','')),
                            ((25,550,152,588),('雷破','')),
                            ((973,61,1050,103),('回合3',))]:
            for text in values:
                with self.subTest(rect=rect,text=text),patch.dict(self.labels,{rect:text}):
                    self.assertEqual(self.play()[1],'收起卡片')


@unittest.skipUnless(os.environ.get('JADEN_JOEY_BOOK_ARCHIVE'),'saved Joey Book of Moon')
class JoeyBookArchive(unittest.TestCase):
    def test_right_set_and_no_click_on_obscured_menu(self):
        from duel_assist import OCRReader
        reader=OCRReader()
        root=Path(os.environ['JADEN_JOEY_BOOK_ARCHIVE'])

        def read(stem):
            reader.begin_frame()
            with Image.open(root/(stem+'.png')) as src:return src.convert('RGB')

        for mask in (None,(25,550,152,588),(584,232,720,268),(831,730,928,778)):
            game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                              SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
            game.stage='match'
            j=game.turns=ui.Jaden(None,production_routes=True)
            self.assertTrue(j.observe_deck(read('001')))
            j.begin(4)
            j.fusion_type='brave'
            j.fusion_source='fusion'
            j.fusion_turn=4
            j.materials=['neos','gardna']
            j.tried.update(('poly','fusion'))
            j.position_checked=True
            point,label=game.step(read('085'),reader)
            self.assertEqual(label,'选择手牌 · book')
            self.assertEqual(j.target,('set','book'))
            menu=read('086')
            if mask:menu.paste('black',mask)
            else:self.assertEqual(ui.line(menu,reader,(844,733,928,778),.56),'放置,')
            action=game.step(menu,reader)
            self.assertIsNone(j.effect)
            if mask:
                self.assertEqual(action[1],'收起卡片')
                self.assertFalse(j.set_turn or j.pending_set_slot)
            else:
                self.assertEqual(action,(ui.px(874,715),'盖放 · book'))
                self.assertEqual(j.set_turn,{'book':4})
                self.assertEqual(j.pending_set_slot[:3],(4,'book',point))
