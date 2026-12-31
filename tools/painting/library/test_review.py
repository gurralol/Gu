# SPDX-License-Identifier: GPL-2.0-or-later
import unittest

from review import validate_history


def event(status, revision=1):
    return dict(id='steel', status=status, revision=revision, by='Reviewer',
                reason='Material review', evidence='review/render.png')


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.approved = [event(s) for s in ('sourced', 'authored', 'validated', 'reviewed')]

    def check(self, events):
        last = events[-1]
        validate_history({'steel': last}, events)

    def test_release_and_retirement(self):
        self.check(self.approved + [event('released'), event('retired')])
        self.check([event('rejected')])

    def test_revisions(self):
        changes = self.approved + [event('needs_revision')]
        self.check(changes + [event('sourced', 2), event('authored', 2)])
        with self.assertRaises(ValueError):
            self.check(changes + [event('sourced')])

    def test_invalid_transitions(self):
        for history in ([event('reviewed')], [event('rejected'), event('sourced')],
                        self.approved + [event('retired')]):
            with self.assertRaises(ValueError):
                self.check(history)

    def test_evidence_and_history_required(self):
        for field in ('reason', 'by', 'evidence'):
            with self.assertRaises(ValueError):
                self.check(self.approved[:-1] + [dict(event('reviewed'), **{field: ' '})])
        with self.assertRaises(ValueError):
            validate_history({'steel': event('reviewed')}, [])
