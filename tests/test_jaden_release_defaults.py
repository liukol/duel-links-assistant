import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orb_duel as ui


FLAGS=('JADEN_FUSION_GOAL_LIVE','JADEN_FUSION_ROUTES','JADEN_FUSION_SECONDARY')


class ReleaseDefaults(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ)
        self.env.start()
        self.addCleanup(self.env.stop)
        for key in FLAGS:os.environ.pop(key,None)

    def navigate(self,frame):
        s=ui.OrbSession(None,{'deck':{'manual_profile':None}},SimpleNamespace(stop_requested=False),0)
        with patch.object(ui,'navigation',return_value=('match',(.5,.8))), patch.object(ui,'daily',return_value={'remaining':1}):
            self.assertEqual(s.navigate(frame,object()),((.5,.8),'十代 · 开始匹配'))
        return s.turns

    def test_default_off_in_offline_evaluator_default_on_in_production(self):
        self.assertFalse(ui.Jaden(None).goal_live)
        j=self.navigate(Image.new('RGB',(1626,971)))
        self.assertTrue(j.goal_live)
        self.assertIsNotNone(j.routes.secondary)
        self.assertFalse(j.routes.approved)

    def test_explicit_opt_out_preserved_after_deck_observation(self):
        frame=Image.new('RGB',(1626,971))
        with patch.dict(os.environ,{FLAGS[2]:'0'}):
            j=self.navigate(frame)
            self.assertIsNotNone(j.routes)
            self.assertIsNone(j.routes.secondary)
        for flag in FLAGS[:2]:
            with patch.dict(os.environ,{flag:'0'}):
                self.assertIsNone(self.navigate(frame).routes)

    @unittest.skipUnless(os.environ.get('JADEN_LIVE5_ARCHIVE'),'optional game lobby archive')
    def test_production_entry_matches_real_approved_deck_before_enabling_route(self):
        with Image.open(Path(os.environ['JADEN_LIVE5_ARCHIVE'])/'01-001.png') as capture:
            j=self.navigate(capture.convert('RGB'))
        self.assertTrue(j.routes.approved)
        self.assertIsNotNone(j.routes.secondary)
