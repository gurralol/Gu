# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate the chronological review log against current ledger rows."""

NEXT = {
    'proposed': {'sourced', 'rejected'},
    'sourced': {'authored', 'rejected'},
    'authored': {'validated', 'needs_revision', 'rejected'},
    'validated': {'reviewed', 'needs_revision', 'rejected'},
    'reviewed': {'released', 'needs_revision', 'rejected'},
    'released': {'retired', 'needs_revision'},
    'needs_revision': {'sourced', 'rejected'},
    'rejected': set(),
    'retired': set(),
}


def validate_history(assets, events):
    states = {uid: ('proposed', 1) for uid in assets}
    for event in events:
        uid, status = event['id'], event['status']
        if uid not in states:
            raise ValueError(f"{uid}: unknown asset")
        old, revision = states[uid]
        if status not in NEXT[old]:
            raise ValueError(f"{uid}: invalid transition {old} to {status}")
        if old == 'needs_revision' and status == 'sourced':
            revision += 1
        if int(event['revision']) != revision:
            raise ValueError(f"{uid}: expected revision {revision}")
        if not event['reason'].strip() or not event['by'].strip():
            raise ValueError(f"{uid}: record a reason and responsible person")
        if status in ('validated', 'reviewed', 'released') and not event['evidence'].strip():
            raise ValueError(f"{uid}: missing test, visual review or release evidence")
        states[uid] = (status, revision)
    for uid, row in assets.items():
        if (row['status'], int(row['revision'])) != states[uid]:
            raise ValueError(f"{uid}: ledger does not match review history")
