"""The real Kaito lethal declaration, plus synthetic confirmation negatives."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import jaden_battle_evidence as battle
import orb_duel as ui


def session():
    game=ui.OrbSession(None,{'deck':{'manual_profile':None}},
                       SimpleNamespace(stop_requested=False,on_task=lambda *_:None),0)
    game.stage='match'
    game.turns=ui.Jaden(None,production_routes=True)
    return game


@unittest.skipUnless(os.environ.get('JADEN_KAITO_LETHAL_ARCHIVE'),'saved Kaito T4 declaration')
class KaitoLethalArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from duel_assist import OCRReader
        cls.root=Path(os.environ['JADEN_KAITO_LETHAL_ARCHIVE'])
        cls.reader=OCRReader()

    def frame(self,n):
        self.reader.begin_frame()
        with Image.open(self.root/f'{n:03}.png') as source:return source.convert('RGB')

    def test_live_entry_picks_the_previously_set_book_for_exact_lethal(self):
        game=session()
        bot=game.turns
        self.assertTrue(bot.observe_deck(self.frame(1)))
        bot.begin(1)
        for n in range(2,19):
            move=game.step(self.frame(n),self.reader)
            if n==16:self.assertEqual(move[1],'盖放 · book')
        self.assertEqual(bot.set_turn.get('book'),1)
        bot.begin(3)
        self.assertEqual(game.step(self.frame(47),self.reader)[1],'不追加连锁')
        self.assertEqual(game.step(self.frame(48),self.reader)[1],'选择月之书')
        self.assertEqual((bot.chain_target,bot.chain_context),((813,329),'lethal_attack'))
        self.assertEqual(bot.panel_pick[:6],('chain',4,(545,639),'own','field','book'))
        self.assertIsNone(game.step(self.frame(48),self.reader))

    def test_missing_victim_sword_life_or_legal_book_never_adds_response(self):
        for box in ((1458,829,1509,879),(771,405,799,431),(947,499,962,518),(987,723,1152,842)):
            with self.subTest(box=box):
                f=self.frame(48)
                f.paste('black',box)
                self.assertIsNone(battle.lethal_book_attacker(f,self.reader,4))
        with patch.object(battle,'_our_lp',return_value=2001):
            self.assertIsNone(battle.lethal_book_attacker(self.frame(48),self.reader,4))
        for played in (0,4):
            game=session()
            bot=game.turns
            bot.begin(3)
            bot.set_turn['book']=played
            self.assertEqual(game.step(self.frame(48),self.reader)[1],'不追加连锁')
            self.assertIsNone(bot.chain_target)


class LethalBookGuard(unittest.TestCase):
    """No Kaito aftermath exists because the old build declined. Build just its target UI."""
    def setUp(self):
        self.j=session().turns
        self.j.begin(3)
        self.j.observed_turn=4
        self.j.effect='book'
        self.j.disruption_context='lethal_attack'
        self.j.chain_target=(813,329)
        self.words={(973,61,1050,103):'回合4',(921,101,1067,127):'对手战斗步骤',
                    (482,538,881,570):'选择怪兽变为里侧守备表示。',
                    (482,538,757,570):'选择怪兽变为里侧守备表示。',(745,882,883,927):'确认'}
        self.f=Image.new('RGB',(1626,971),(30,39,54))
        self.f.paste((5,142,230),(500,538,1140,539))
        self.f.paste((6,106,186),(500,540,1140,566))
        self.f.paste((16,100,175),(500,566,1140,571))
        self.f.paste((62,62,62),(681,876,944,926))
        self.mark(self.f,545,(192,1,0))
        self.mark(self.f,652,(192,1,0))
        self.enterContext(patch.object(ui,'phase_visible',return_value=True))
        self.enterContext(patch.object(ui,'line',side_effect=lambda f,r,b,*a:self.words.get(b,'')))

    @staticmethod
    def mark(frame,x,color):
        for edge in (x-37,x+37):
            frame.paste(color,(edge-2,610,edge+3,668))

    def test_only_bound_attacker_and_unique_confirmation(self):
        one=self.f.copy()
        self.mark(one,545,'black')
        with patch.object(ui,'target_slot',return_value=None) as match:
            # Even the sole remaining red card is not automatically this attacker.
            self.assertIsNone(self.j.modal(one,object()))
            self.assertEqual(match.call_args.kwargs['preferred'],(813,329))
            self.assertTrue(match.call_args.kwargs['strict'])
        ready=one.copy()
        ready.paste((5,120,198),(681,876,944,926))
        self.mark(ready,652,(203,65,0))
        self.assertIsNone(self.j.modal(ready,object()))
        with patch.object(ui,'target_slot',return_value=ui.px(652,639)):
            self.assertEqual(self.j.modal(self.f,object()),(ui.px(652,639),'干扰对手怪兽'))
            self.assertIsNone(self.j.modal(self.f,object()))
            double=ready.copy()
            self.mark(double,545,(203,65,0))
            self.assertIsNone(self.j.modal(double,object()))
            self.assertEqual(self.j.modal(ready,object()),(ui.px(811,901),'确认干扰目标'))
        self.assertIsNone(self.j.effect)
        self.assertIsNone(self.j.chain_target)
        self.assertIsNone(self.j.modal(ready,object()))

    def test_discards_lethal_binding_when_turn_advances(self):
        self.j.observed_turn=5
        self.words[973,61,1050,103]='回合5'
        self.words[921,101,1067,127]='你行动步骤'
        # Modal runs before begin() in OrbSession. An old attack cannot
        # swallow every prompt in a newly verified own turn.
        self.j.modal(self.f,object())
        self.assertIsNone(self.j.effect)
        self.assertIsNone(self.j.chain_target)
