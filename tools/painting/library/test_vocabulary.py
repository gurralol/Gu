# SPDX-License-Identifier: GPL-2.0-or-later
import unittest

from vocabulary import matches, tags_for


class VocabularyTest(unittest.TestCase):
    def test_family_and_type(self):
        tags = tags_for('smart', 'Weathered Painted Steel')
        self.assertTrue({'smart', 'material', 'metal', 'steel'} <= tags)
        self.assertTrue(matches('smart', 'Weathered Painted Steel', 'MetAL Weath smar'))
        self.assertFalse(matches('smart', 'Weathered Painted Steel', 'metal cloth'))
        self.assertFalse(matches('base', 'Copper Pipe', 'steel'))
        self.assertFalse(matches('base', 'Pineapple', 'wood'))

    def test_aliases(self):
        self.assertTrue(matches('base', 'Cotton Canvas', 'cloth'))
        self.assertTrue(matches('base', 'Cloth', 'fabric'))
        self.assertTrue(matches('base', 'Fabric', 'cloth'))
        self.assertTrue(matches('base', 'Aluminium', 'aluminum metal'))
        self.assertTrue(matches('base', 'Aluminum', 'aluminium'))
        self.assertTrue(matches('smart', 'Battle-Worn Fantasy Armor', 'armour battle worn'))
        self.assertTrue(matches('environment', 'Sunlit Art Studio', 'hdri studio'))

    def test_unicode(self):
        self.assertTrue(matches('base', 'Papier-Mâché', 'MACHE_pap'))
        self.assertTrue(matches('base', 'Cafe', 'Cafe\u0301'))
        self.assertTrue(matches('stamp', "Crow's Feet", 'crow’s'))
        self.assertTrue(matches('brush', 'Straße', 'STRASSE'))
        self.assertTrue(matches('pattern', '青い海', '海'))
        self.assertFalse(matches('pattern', '青い海', '花'))

    def test_empty_search(self):
        self.assertTrue(matches('filter', 'Levels', '   '))


if __name__ == '__main__':
    unittest.main()
