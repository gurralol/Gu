# SPDX-License-Identifier: GPL-2.0-or-later
"""Run documented search probes against real local pack metadata. Reads no user settings or history."""
import json
from pathlib import Path
import sys
import tempfile

from launch_report import pack, sources
from material_catalog import Catalog

# Deliberately include alternate wording and likely missing content, without guessing artist preferences.
PROBES = {
    'Smart': ['weathered steel', 'rusty steel', 'worn leather', 'chipped enamel', 'dried mud'],
    'Brush': ['watercolor', 'ink', 'skin', 'freckles', 'freckle'],
    'Generator': ['slope', 'edge', 'wear', 'streak', 'moss'],
    'Mask': ['edge wear', 'convex wear', 'upward dust'],
    'Pattern': ['plaid', 'tartan'],
    '': ['dust', 'rain', 'runoff', 'anodized aluminium'],
}


def audit(root):
    with tempfile.TemporaryDirectory() as work:
        index = Catalog(work)
        digests = {}
        for name, folder in sources(root):
            index.add(folder, pack.validate_pack(folder))
            digests[name] = pack.file_digest(folder / 'pack.json')
        records = []
        for facet, words in PROBES.items():
            for query in words:
                matches = index.search('Local', query, {'Type': facet} if facet else {})
                assert all(not facet or entry.item['kind'].title() == facet for entry in matches)
                records.append(dict(query=query, kind=facet or 'Any', count=len(matches),
                                    top=[entry.item['title'] for entry in matches[:5]]))
    return dict(packs=digests, items=len(index.entries), probes=records)


if __name__ == '__main__':
    root = Path(sys.argv[1]).resolve()
    result = audit(root)
    (root / 'SearchReviewPrefix.json').write_text(json.dumps(result, indent=2))
    empty = [p for p in result['probes'] if not p['count']]
    print(result['items'], "items,", len(result['probes']), "scripted searches,", len(empty), "empty")
