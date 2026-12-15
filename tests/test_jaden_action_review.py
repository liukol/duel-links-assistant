import unittest

from jaden_action_review import Route, Tier, faster_finish, grade, include_replay, rank


class ActionReviewTests(unittest.TestCase):
    def test_shorter_verified_lethal_outscores_overkill_but_not_unknown_branch(self):
        played=Route('fuse then two attacks',True,5,damage_low=5000,damage_high=5000)
        faster=Route('two attacks',True,2,damage_low=4100,damage_high=4100)
        imagined=Route('face-down was harmless',None,1,damage_high=7200)
        hidden=Route('set counted as free',True,1,damage_low=7200,damage_high=7200,reads_hidden_as_empty=True)
        self.assertIs(faster_finish(played,(imagined,hidden,faster),4000),faster)
        self.assertIsNone(grade(hidden,4000))
        self.assertEqual(rank((played,imagined,faster),4000),(faster,played,imagined))

    def test_known_survival_outscores_speculative_lethal(self):
        book=Route('book stops lethal',True,1,stops_known_lethal=True)
        push=Route('hoping for no response',True,3,damage_low=2000,damage_high=4200)
        loses=Route('take known lethal',True,1,loses_to_known_threat=True)
        self.assertEqual(grade(push,4000)[0],Tier.POSSIBLE_LETHAL)
        self.assertEqual(rank((loses,push,book),4000),(book,push,loses))

    def test_no_lethal_claim_from_unknown_lp_or_over_later_turns(self):
        hit=Route('next turn damage',True,3,now=False,damage_low=6000,damage_high=6200)
        magma=Route('break Black Blade; set still blocks',True,3,damage_low=1600,damage_high=2000,
                    removes_relevant_threat=1)
        self.assertEqual(grade(hit,4000)[0],Tier.PRESSURE)
        self.assertEqual(grade(magma,4000)[0],Tier.REMOVE_THREAT)
        self.assertEqual(grade(magma,None)[0],Tier.REMOVE_THREAT)

    def test_exclude_nonplayed_out_outcomes(self):
        for reason in ('opponent_conceded','opponent_timeout','disconnect','own_timeout'):
            self.assertIsNone(include_replay('win',reason))
        self.assertEqual(include_replay('win','lp_zero'),'win')
        self.assertEqual(include_replay('win','lp_zero',True),'assisted-win')
        self.assertEqual(include_replay('loss','lp_zero'),'loss')
