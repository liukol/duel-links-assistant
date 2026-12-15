"""Controller replays. Mock contracts and composites are NOT complete live duels."""
from dataclasses import dataclass, replace
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from PIL import Image
import orb_duel as ui
import jaden_secondary_goal as goal
import jaden_secondary_routes as control
from jaden_fusion_goals import Board, Fighter, Foe
from jaden_secondary_fusion_scores import RECIPES


ON = dict(JADEN_FUSION_GOAL_LIVE='1', JADEN_FUSION_ROUTES='1', JADEN_FUSION_SECONDARY='1')


def scene(own=0, enemy=0, turn=4, source='instant', **changes):
    board = Board(4000, (), (), (source, 'neos'), other_cards=own + enemy,
                  special_allowed=True, free_zone=True)
    return goal.Scene(turn, source, replace(board, **changes), own, enemy)


class Strategy(unittest.TestCase):
    def test_contact_reprices_both_braves_before_vetoing_a_magma_finish(self):
        # Counterfactual: Contact must return Neos from the GY. Even using
        # Gardna (no second loss), two 3100s only deal 3400 over the 2800.
        before = scene(life=3500, allies=(Fighter('brave', 3200),),
                       enemies=(Foe(2800, True),), hand=('instant',), hero_count=7,
                       grave=('neos', 'mole', 'scarab', 'hummingbird', 'panther',
                              'dolphin', 'moss', 'gardna'), clear_backrow=True)
        ordinary = ('brave', 'knight', 'earth')
        for grave in (before.board.grave, ()):  # the normal live scene has no GY inventory
            current = replace(before, board=replace(before.board, grave=grave))
            pick = goal.choose(current, ('magma',), ordinary)
            self.assertIsNotNone(pick)
            self.assertEqual((pick.target, pick.normal, pick.attack, pick.damage, pick.floor),
                             ('magma', 3400, 4200, 4300, 4300))
            self.assertEqual(pick.preferred, (('neos', 'grave'), ('scarab', 'grave'),
                                              ('mole', 'grave')))
            self.assertEqual(current.board.allies, (Fighter('brave', 3200),))
        # A real hand copy can pay alongside Gardna at no ATK loss. If
        # even the charged estimate finishes, keep the cheaper line too.
        for changes in (dict(hand=('instant', 'neos')), dict(life=3400)):
            current = replace(before, board=replace(before.board, **changes))
            self.assertIsNone(goal.choose(current, ('magma',), ordinary))

    def test_unseen_contact_material_never_promotes_a_weaker_or_blocked_line(self):
        # The hand reader can miss Neos. A larger raw number alone cannot
        # displace the original line if a known guard stops the finish.
        before = scene(own=2, life=3500, allies=(Fighter('brave', 3200),),
                       enemies=(Foe(2800, True),), hand=('instant',), hero_count=7)
        self.assertEqual(goal.choose(before, ('flare',), ()).damage, 3500)
        self.assertIsNone(goal.choose(before, ('flare',), ('brave',)))
        guarded = scene(life=3200, allies=before.board.allies, hand=('instant',),
                        hero_count=7, known_guard_count=1)
        pick = goal.choose(guarded, ('magma',), ())
        self.assertEqual((pick.damage, pick.floor, pick.guard_risk), (6700, 2900, True))
        self.assertIsNone(goal.choose(guarded, ('magma',), ('brave',)))

    def test_real_mirror_shape_with_one_known_interruption(self):
        before = scene(allies=(Fighter('brave', 3300), Fighter('alias', 1900)),
                       enemies=(Foe(3300, False), Foe(1900, True), Foe(1900, True), Foe(3300, False)),
                       hand=('instant', 'mole', 'instant'), hero_count=8, known_guard_count=1)
        pick = goal.choose(before, tuple(RECIPES), ('brave', 'knight'))
        self.assertEqual((pick.target, pick.attack, pick.damage, pick.floor), ('magma', 5800, 5100, 1200))
        self.assertEqual(pick.preferred[-1], ('mole', 'hand'))
        self.assertTrue(pick.guard_risk)
        self.assertEqual(before.board.grave, ())  # never backfill history

    def test_scaling_uses_settled_cards_and_not_the_contact_spell(self):
        self.assertEqual(goal.choose(scene(1, 1), ['flare'], ()).attack, 3300)
        self.assertEqual(goal.choose(scene(1, 0), ['flare'], ()).attack, 2900)
        self.assertEqual(goal.choose(scene(1, 0, allies=(Fighter('mole', 900),)),
                                     ['magma'], ()).attack, 3800)
        # A 2,500 Glow does not bypass a monster by destroying an unverified spell.
        wall = scene(0, 1, enemies=(Foe(3100, True),))
        self.assertIsNone(goal.choose(wall, ['storm', 'chaos', 'glow', 'flare'], ()))
        self.assertEqual(goal.choose(scene(0, 2, enemies=wall.board.enemies),
                                     ['storm', 'glow', 'chaos', 'flare'], ()).target, 'flare')

    def test_ordinary_wins_and_illegal_or_unknown_routes(self):
        self.assertIsNone(goal.choose(scene(life=2500, hero_count=3), RECIPES, ('brave',)))
        self.assertIsNone(goal.choose(scene(life=1900, allies=(Fighter('alias', 1900),)), RECIPES, ()))
        for invalid in (scene(source='poly'), scene(special_allowed=False), scene(life=None),
                        scene(free_zone=False), scene(hand=()), scene(enemies=(Foe(None),)),
                        scene(turn=1), scene(other_cards=4)):
            self.assertIsNone(goal.choose(invalid, RECIPES, ()))
        self.assertIsNone(goal.choose(scene(source='fusion'), ['magma', 'storm', 'chaos'], ()))
        self.assertEqual(goal.choose(scene(source='fusion'), ['flare'], ()).target, 'flare')

    def test_explicit_opt_in_only(self):
        for key in ON:
            with patch.dict(os.environ, {**ON, key: '0'}):
                routes = ui.Jaden(None).routes
                self.assertFalse(routes and routes.secondary)


@dataclass(frozen=True)
class Slot:
    key: str
    zone: str
    x: int = 545
    y: int = 638
    turn: int = 4
    proof: bytes = b'grid-A'


class Pages:
    prior = None
    selected = None
    slots = ()
    def capable(self, source, key):
        return source == 'instant' and key in RECIPES

    def options(self, frame, reader, source, target=None):
        return () if self.selected else self.slots

    def confirmed(self, frame, reader, source, target, slot):
        return self.selected == slot

    def previous(self, frame, reader):
        return self.prior

    def diagnose(self, *args):
        return 'wrong_highlight'


class Transaction(unittest.TestCase):
    def setUp(self):
        self.frame = Image.new('RGB', (1626, 971))
        self.reader = object()
        self.panel, self.cancel = True, False
        self.pages = Pages()
        self.clock = self.stub(control, 'monotonic', return_value=100.)
        self.same = self.stub(goal, 'same_enemy', return_value=True)
        self.stub(control.v, 'turn_ok', return_value=True)
        self.stub(ui, 'phase_visible', return_value=True)
        self.stub(ui, 'large_card', return_value=False)
        self.stub(ui, 'blue_ratio', side_effect=self.blue)
        self.stub(ui, '_fusion_prompt', side_effect=lambda *a, **k: self.panel)
        self.stub(ui, 'line', side_effect=lambda f, r, b, p: '取消'
                  if self.cancel and b == (482, 903, 542, 945) else '')

    def stub(self, module, key, **kwargs):
        stub = patch.object(module, key, **kwargs)
        self.addCleanup(stub.stop)
        return stub.start()

    def blue(self, frame, box):
        if box == (500, 540, 1140, 566):
            return .90 if self.panel else .0
        if box == (482, 903, 542, 945):
            return .80 if self.cancel else .0
        return .80 if self.pages.selected else .0

    def prepare(self, target='magma'):
        self.pages = Pages()
        self.pages.slots = (Slot(target, 'extra', 866, 757),)
        with patch.dict(os.environ, {**ON, 'JADEN_FUSION_SECONDARY': '0'}):
            j = self.bot = ui.Jaden(None)
        j.begin(4)
        j.contact = j.routes.approved = True
        j.fusion_source = 'instant'
        self.c = j.routes.secondary = control.Controller(self.pages)
        self.c.start = self.clock.return_value
        self.c.scene = scene()

    def offer(self, order=None, options=None):
        return self.bot.routes.extra_order(self.frame, self.reader, 4, 'instant',
                                           order or [], options or [])

    def start(self, target='magma'):
        self.prepare(target)
        self.bot.routes.activate(4, 'instant')
        self.assertEqual(self.offer(), [target])
        self.assertEqual(self.c.open(self.bot), (ui.px(866, 757), '选择融合怪兽 · ' + target))

    def modal(self):
        return self.bot.modal(self.frame, self.reader)

    def accept(self):
        self.pages.selected = self.c.pending.slot
        self.assertEqual(self.modal()[0], ui.px(811, 901))
        self.pages.prior = self.pages.selected.key
        self.pages.selected = None

    def test_magma_finish_outranks_visible_brave_only_on_verified_menu(self):
        self.prepare()
        self.c.scene = scene(life=3500, allies=(Fighter('brave', 3200),),
                             enemies=(Foe(2800, True),), hand=('instant',), hero_count=7)
        self.bot.routes.activate(4, 'instant')
        self.stub(ui, '_level_seven_slot', return_value=True)
        self.stub(ui, 'card_side', return_value='own')
        cards = [('brave', ui.px(652, 638))]
        self.same.return_value = False
        self.assertEqual(self.offer(['brave'], cards), ['brave'])
        self.assertFalse(self.c.busy)
        self.same.return_value = True
        self.assertEqual(self.offer(['brave'], cards), ['magma', 'brave'])
        self.assertEqual(self.c.open(self.bot), (ui.px(866, 757), '选择融合怪兽 · magma'))
        self.assertEqual(self.bot.materials, [])  # still await physical slot proof

    def test_all_five_complete_after_real_confirmation_contract(self):
        for target, recipe in RECIPES.items():
            with self.subTest(target=target):
                self.panel = True
                self.start(target)
                self.accept()
                for index, key in enumerate(recipe):
                    self.pages.slots = (Slot(key, 'grave'), Slot(key, 'hand', 652)) if key == 'neos' else (
                        Slot(key, 'field'), Slot(key, 'grave', 652))
                    pos, label = self.modal()
                    self.assertEqual(pos, ui.px(652, 638))
                    self.assertIn(key, label)
                    self.assertEqual(self.bot.materials, list(recipe[:index]))
                    self.pages.selected = self.pages.slots[0]  # correct name, wrong physical copy
                    self.assertIsNone(self.modal())
                    self.pages.selected = replace(self.c.pending.slot, proof=b'new-grid')
                    self.assertIsNone(self.modal())
                    self.accept()
                self.assertEqual(self.bot.materials, list(recipe))
                self.assertTrue(self.bot.waiting)
                self.assertIsNone(self.modal())  # still on material panel, no extra tap
                self.panel = False
                self.assertIs(self.c.tick(self.bot, self.frame, self.reader), False)
                self.assertFalse(self.bot.waiting or self.c.busy)

    def test_fail_closed_on_wrong_turn_chain_or_card(self):
        self.prepare()
        self.assertEqual(self.offer(), [])  # no activation
        self.bot.routes.activate(4, 'instant')
        self.same.return_value = False
        self.assertEqual(self.offer(), [])
        self.same.return_value = True
        for invalid in (Slot('magma', 'grave'), Slot('magma', 'extra', turn=5),
                        Slot('magma', 'extra', x=546), Slot('magma', 'extra', proof=b'')):
            self.pages.slots = (invalid,)
            self.assertEqual(self.offer(), [])
        self.start()
        self.pages.selected = self.c.pending.slot
        for name, value in (('observed_turn', 5), ('fusion_source', 'poly'), ('effect', 'trap'),
                            ('state', 'hand'), ('chain_choice', 'unknown'), ('waiting', False)):
            with patch.object(self.bot, name, value):
                self.assertIsNone(self.modal())
                self.assertIsNotNone(self.c.pending)
        self.accept()
        self.pages.prior = 'brave'
        self.pages.slots = (Slot('neos', 'grave'),)
        self.assertIsNone(self.modal())
        self.pages.prior = 'magma'
        self.pages.slots = (Slot('neos', 'deck'), Slot('moss', 'grave'), Slot('scarab', 'hand', turn=2))
        self.assertIsNone(self.modal())
        self.assertEqual(self.bot.materials, [])

    def test_retries_require_same_proof_and_are_bounded(self):
        self.start()
        self.clock.return_value = 101.5
        old = self.c.pending.slot
        self.pages.slots = (replace(old, x=545),)
        self.assertIsNone(self.modal())
        self.pages.slots = (old,)
        self.assertIn('重选', self.modal()[1])
        self.assertIsNone(self.modal())
        self.accept()
        self.pages.selected = old
        self.clock.return_value = 103.
        self.assertIn('确认同一', self.modal()[1])
        self.assertIsNone(self.modal())
        self.clock.return_value = 107.
        with self.assertRaisesRegex(RuntimeError, '请接手'):
            self.modal()

    def test_unrecognized_material_or_bad_prior_never_reenters_ordinary_picker(self):
        self.start()
        self.accept()
        self.pages.prior = 'knight'
        self.clock.return_value = 106.
        with self.assertRaisesRegex(RuntimeError, 'wrong_prior_card'):
            self.modal()
        self.cancel = True
        with self.assertRaisesRegex(RuntimeError, 'wrong_prior_card'):
            self.modal()  # once handed off, don't resume on a newer page

    def test_verified_cancel_latches_until_exit_and_does_not_recast(self):
        self.start()
        self.accept()
        self.pages.prior = 'knight'
        self.clock.return_value = 106.
        self.cancel = True
        self.assertEqual(self.modal()[0], ui.px(515, 927))
        self.assertIsNone(self.modal())
        self.assertIn('instant', self.bot.tried)
        self.panel = False
        self.assertIs(self.c.tick(self.bot, self.frame, self.reader), False)
        self.assertFalse(self.c.busy or self.bot.waiting)

    def test_conflicting_hand_or_chain_cannot_claim_the_opened_grid(self):
        self.prepare()
        self.bot.routes.activate(4, 'instant')
        self.assertTrue(self.c.can_open(self.bot))
        for name, value in (('fusion_source', 'poly'), ('effect', 'trap'), ('contact', False),
                            ('chain_choice', 'trap'), ('waiting', True), ('state', 'hand')):
            with patch.object(self.bot, name, value):
                self.assertFalse(self.c.can_open(self.bot))

    def test_armed_conflict_owns_panel_even_when_turn_and_header_disappear(self):
        self.prepare()
        self.bot.routes.activate(4, 'instant')
        self.bot.effect = 'trap'
        self.cancel = True  # never transfer control to generic confirm/cancel
        session = object.__new__(ui.OrbSession)
        session.stage, session.practice, session.turns = 'match', False, self.bot
        self.stub(ui, 'region', side_effect=AssertionError('unbound picker escaped'))
        self.assertIsNone(session.step(self.frame, self.reader))
        self.assertFalse(self.c.busy)
        self.assertEqual(self.c.grid_since, 100.)
        self.panel = False
        self.clock.return_value = 104.99
        self.assertIsNone(session.step(self.frame, self.reader))
        self.clock.return_value = 105.
        with self.assertRaisesRegex(RuntimeError, 'unbound_extra_grid'):
            session.step(self.frame, self.reader)
        self.panel, self.bot.effect = True, None
        with self.assertRaisesRegex(RuntimeError, '请接手'):
            session.step(self.frame, self.reader)
        self.assertIsNone(self.bot.fusion_type)
        self.assertEqual(self.bot.materials, [])

    def test_pregrid_animation_not_timed_and_verified_retry_can_bind(self):
        self.prepare()
        self.bot.routes.activate(4, 'instant')
        self.panel = False
        self.assertFalse(self.c.guard_grid(self.bot, self.frame, self.reader))
        self.assertIsNone(self.c.grid_since)
        self.clock.return_value = 108.
        self.panel = True
        with patch.object(self.bot, 'contact', False):
            self.assertTrue(self.c.guard_grid(self.bot, self.frame, self.reader))
        self.clock.return_value = 109.
        self.assertFalse(self.c.guard_grid(self.bot, self.frame, self.reader))
        self.assertEqual(self.offer(), ['magma'])
        self.assertIn('magma', self.c.open(self.bot)[1])
        self.assertFalse(self.c.armed)
        self.assertIsNone(self.c.grid_since)
        self.accept()

    def test_recorded_standard_fallback_disarms_pregrid_watch(self):
        self.prepare()
        self.bot.routes.activate(4, 'instant')
        self.assertFalse(self.c.guard_grid(self.bot, self.frame, self.reader))
        self.c.bound()
        self.bot.waiting = True
        self.clock.return_value = 110.
        self.assertFalse(self.c.guard_grid(self.bot, self.frame, self.reader))
        self.assertIsNone(self.c.grid_since)

    def test_last_resort_returns_to_preverified_normal_seven_only_before_commit(self):
        self.prepare()
        self.bot.routes.activate(4, 'instant')
        pos = ui.px(652, 638)
        cards = [('knight', pos)]
        self.stub(ui, '_level_seven_slot', return_value=True)
        self.stub(ui, 'card_side', return_value='own')
        self.stub(ui, 'card_matches', return_value=cards)
        self.assertEqual(self.offer(['knight'], cards)[0], 'magma')
        self.c.open(self.bot)
        self.clock.return_value = 106.
        self.assertEqual(self.modal(), (pos, '复核已开放额外 · knight'))
        self.assertEqual(self.bot.fusion_pick[2], 'knight')
        self.assertFalse(self.c.busy)


@unittest.skipUnless(os.environ.get('JADEN_ROUTE_ARCHIVE') and
                     importlib.util.find_spec('jaden_secondary_picker'), 'optional picker + archive')
class Archive(unittest.TestCase):
    def test_real_precast_and_menu_choose_magma_but_reject_actual_brave(self):
        from duel_assist import OCRReader
        reader = OCRReader()
        def get(n):
            reader.begin_frame()
            with Image.open(Path(os.environ['JADEN_ROUTE_ARCHIVE']) / '165834-477e249'
                            / f'02-{n:03d}.png') as im:
                return im.convert('RGB')
        with patch.dict(os.environ, ON), patch.object(control, 'monotonic', return_value=100.):
            j = ui.Jaden(None)
            self.assertTrue(j.observe_deck(get(64)))
            j.begin(4)
            j.summoned = j.position_checked = True
            self.assertIn('instant', j.step(get(86), reader, '你行动步骤', 4)[1])
            self.assertEqual(j.step(get(87), reader, '你行动步骤', 4)[1], '发动奇迹接触')
            self.assertEqual(j.modal(get(88), reader), (ui.px(545, 638), '选择融合怪兽 · magma'))
            self.assertEqual(j.routes.secondary.intent.damage, 5100)
            self.assertTrue(j.routes.secondary.intent.guard_risk)
            self.assertIsNone(j.modal(get(89), reader))
            self.assertFalse(j.materials)
            self.assertIsNotNone(j.routes.secondary.pending)

    @unittest.skipUnless(os.environ.get('JADEN_PICKER_ARCHIVE') and
                         Path(r'C:\Windows\Fonts\msyhbd.ttc').exists(), 'local test composites')
    def test_five_composite_material_chains_with_real_ocr(self):
        # Turn-2 board, requested capability and detail headings are synthetic.
        # The grid, attributes, art, zone badges and OCR are the production path.
        import jaden_secondary_picker as picker
        try:
            from test_jaden_secondary_picker import normal, select, OCR
        except ModuleNotFoundError:
            from tests.test_jaden_secondary_picker import normal, select, OCR
        reader = OCR()
        for target, recipe in RECIPES.items():
            with self.subTest(target=target), patch.dict(os.environ, ON), \
                 patch.object(control, 'monotonic', return_value=100.), \
                 patch.object(goal, 'same_enemy', return_value=True), \
                 patch.object(picker, 'capable', side_effect=lambda s, k: k == target):
                j = ui.Jaden(None)
                j.begin(2)
                j.contact = j.routes.approved = True
                j.fusion_source = 'instant'
                c = j.routes.secondary
                c.scene = scene(turn=2)
                c.start = 100.
                j.routes.activate(2, 'instant')
                base = normal()
                self.assertEqual(j.routes.extra_order(base, reader, 2, 'instant', [], []), [target])
                slot = c.pending.slot
                self.assertEqual(c.open(j)[0], ui.px(slot.x, slot.y))
                detail = select(base, picker._GRID.index((slot.x, slot.y)), target)
                self.assertEqual(j.modal(detail, reader)[0], ui.px(811, 901))
                for i, key in enumerate(recipe):
                    f = normal('instant', target, recipe[i:], recipe[i-1] if i else target)
                    self.assertEqual(j.modal(f, reader)[0], ui.px(545, 638))
                    self.assertEqual(c.pending.slot.key, key)
                    self.assertEqual(j.modal(select(f, 0, key), reader)[0], ui.px(811, 901))
                    self.assertEqual(c.done, list(recipe[:i+1]))
                self.assertTrue(j.waiting)  # NO assumed summon receipt
