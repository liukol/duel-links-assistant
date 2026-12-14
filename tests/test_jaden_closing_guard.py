import unittest
from unittest.mock import patch
from PIL import Image
import orb_duel as orb

class OpponentClosingGuardTests(unittest.TestCase):
    def response(self,title,extra='',turn=2):
        j=orb.Jaden({}); j.begin(1); j.observed_turn=turn; j.set_turn={'cyclone':1}
        frame=Image.new('RGB',(1626,971))
        strings={(482,538,881,570):title,(745,882,883,927):'发动效果',
                 (483,531,690,553):extra}
        with patch.multiple(orb,phase_visible=lambda f:True,
                            blue_ratio=lambda f,box:1.0,
                            line=lambda f,r,b,*a:strings.get(b,''),
                            card_matches=lambda f,h=False:[('cyclone',orb.px(545,639))],
                            card_side=lambda *a:'own',
                            enemy_backrow_visible=lambda f:True):
            return j.modal(frame,object())

    def test_overlapped_end_read_cannot_launch_unverified_target_flow(self):
        self.assertEqual(self.response('对动回合。','对手即将结束其回合。')[1],'不追加连锁')
        self.assertEqual(self.response('对手即将结束其回合。')[1],'不追加连锁')

    def test_preserve_ordinary_end_and_other_boundaries(self):
        self.assertEqual(self.response('对手结束回合。')[1],'选择旋风')
        for text in ('你结束回合。','对手结束战斗阶段。'):
            self.assertEqual(self.response(text)[1],'不追加连锁')
        self.assertEqual(self.response('对手结束回合。',turn=1)[1],'不追加连锁')
