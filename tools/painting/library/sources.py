# SPDX-License-Identifier: GPL-2.0-or-later
"""Track provenance independently of artistic review and fail closed for pack assembly."""
from datetime import date

RIGHTS = ('local_use', 'modification', 'redistribution', 'previews')
ORIGINS = {'original', 'existing', 'third_party', 'community'}


def register(rows):
    records = {}
    for row in rows:
        key = row['id']
        if not key.strip() or key in records or '|' in key:
            raise ValueError(f"Invalid or duplicate source ID {key!r}")
        if row['origin'] not in ORIGINS or not row['location'].strip():
            raise ValueError(f"{key}: record a source origin and location")
        if row['acquired']:
            date.fromisoformat(row['acquired'])
        for right in RIGHTS:
            if row[right] not in {'allowed', 'denied', 'pending'}:
                raise ValueError(f"{key}: invalid permission for {right}")
        records[key] = row
    return records


def release_blockers(asset, records):
    """Report every unverified input used by the editable library and its previews."""
    if asset['status'] not in {'reviewed', 'released'}:
        yield 'awaiting review'
    if asset['blocker'].strip():
        yield asset['blocker']
    for key in asset['source'].split('|'):
        if key not in records:
            yield f"unknown source {key}" if key else 'no source'
            continue
        row = records[key]
        for field in ('author', 'acquired', 'license', 'credit', 'evidence'):
            if not row[field].strip():
                yield f"{key}: missing {field}"
        for right in RIGHTS:
            if row[right] != 'allowed':
                yield f"{key}: {right} {row[right]}"


def approved_assets(assets, records):
    return {uid: row for uid, row in assets.items() if not any(release_blockers(row, records))}
