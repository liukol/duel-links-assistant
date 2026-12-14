import unittest
from orb_duel import verified_large_wall
from jaden_extra import ExtraBoard, order_extra

class LargeWallTests(unittest.TestCase):
    def test_unique_5400_wall_distinct_from_smaller_enemy(self):
        self.assertEqual(verified_large_wall([(5400,'x'),(1900,'y')],[(2500,'our')]),(5400,'x'))

    def test_two_indistinguishable_or_outclassed_walls_are_not_assumed(self):
        self.assertIsNone(verified_large_wall([(5400,'x'),(5400,'y')],[(2500,'our')]))
        self.assertIsNone(verified_large_wall([(5400,'x'),(4200,'y')],[(2500,'our')]))
        self.assertIsNone(verified_large_wall([(5400,'x')],[(5500,'our')]))

    def test_wall_contact_can_prefer_earth_and_never_poly(self):
        b=ExtraBoard(turn=6,enemies=(5400,1900),allies=(2500,))
        self.assertEqual(order_extra('instant',b,prefer_earth=True)[0],'earth')
        self.assertNotIn('earth',order_extra('poly',b,prefer_earth=True))
