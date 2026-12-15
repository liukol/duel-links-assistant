"""Guard the only optional Book on a verified own attack."""
import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from PIL import Image
import duel_assist as a
import orb_duel as o

class OwnAttackChainTests(TestCase):
    def sample(self, name):
        path=os.environ.get('JADEN_BOOK_CHAIN_ARCHIVE')
        if not path:self.skipTest('local archived duel')
        with Image.open(Path(path)/name) as f:return f.convert('RGB')

    def state(self):
        b=o.Jaden(None,production_routes=True)
        b.turn=b.observed_turn=3
        b.state='scan'
        b.pending_attacker=(713,607)
        b.attacked.add(b.pending_attacker)
        return b

    def reply(self,b,f):
        r=a.OCRReader()
        r.begin_frame()
        return b.modal(f,r)

    def test_two_real_own_attack_prompts_decline(self):
        for name in ('wait-1.png','last.png'):
            with self.subTest(name=name):
                self.assertEqual(self.reply(self.state(),self.sample(name)),(o.px(515,927),'不追加连锁'))

    def test_no_action_without_bound_attack_or_on_conflicting_choice(self):
        f=self.sample('wait-1.png')
        for mod in ({'state':'phase'}, {'turn':2}, {'pending_attacker':None}, {'chain_choice':('book','月之书')}):
            with self.subTest(mod=mod):
                b=self.state()
                for k,v in mod.items():setattr(b,k,v)
                self.assertIsNone(self.reply(b,f))

    def test_no_action_with_active_button_wrong_owner_or_extra_candidate(self):
        f=self.sample('wait-1.png')
        for fn,value in (('_picker_ready',True), ('card_side','enemy'),
                         ('card_matches',[('book',o.px(546,639)),('trap',o.px(653,639))])):
            with self.subTest(fn=fn),patch.object(o,fn,return_value=value):
                self.assertIsNone(self.reply(self.state(),f))
