# SPDX-License-Identifier: GPL-2.0-or-later
"""Search tags for working titles. No Blender runtime or catalog access required."""

import re
import unicodedata


TYPE_TERMS = {
    'base': 'material pbr',
    'procedural': 'material procedural',
    'smart': 'material smart',
    'mask': 'mask',
    'generator': 'generator',
    'brush': 'brush',
    'stamp': 'alpha stamp',
    'grunge': 'grunge texture',
    'decal': 'decal',
    'filter': 'filter effect',
    'pattern': 'pattern',
    'environment': 'environment hdri',
}

# Broader categories only. Searching for steel should not also return copper.
FAMILIES = {
    'metal': 'steel iron brass bronze copper zinc chrome aluminum nickel titanium metallic galvanized solder gold',
    'fabric': 'canvas cotton denim embroidery felt knit lace linen nylon satin seam silk thread twill velvet wool woven',
    'leather': 'calfskin hide rawhide suede',
    'wood': 'oak pine timber cedar birch bamboo driftwood plywood bark planks',
    'stone': 'basalt granite limestone marble pebble pebbles rock sandstone shale slate travertine',
    'ceramic': 'clay porcelain pottery terracotta',
    'masonry': 'brick concrete mortar grout',
    'plastic': 'abs acrylic polymer',
    'organic': 'skin pores veins scales fur hair horn leaves moss feathers',
    'weathering': 'rust dirt grime oxidation patina dust scratches stains wear corrosion',
}

ALIASES = (
    'cloth fabric textile',
    'aluminium aluminum',
    'galvanised galvanized',
    'colour color',
    'stylised stylized',
    'grey gray',
    'armour armor',
    'fibre fiber',
    'mould mold',
    'centre center',
    'hdr hdri',
)


def _expand_aliases(tags):
    for group in ALIASES:
        terms = group.split()
        if not tags.isdisjoint(terms):
            tags.update(terms)


def _words(text):
    folded = unicodedata.normalize('NFKD', text.casefold())
    plain = ''.join(c for c in folded if not unicodedata.combining(c) and c not in "'’")
    return set(re.findall(r'[^\W_]+', plain))


def tags_for(kind, title):
    """Return suggested lowercase tags. Preserve the actual title for display."""
    tags = _words(title) | {kind} | set(TYPE_TERMS[kind].split())
    _expand_aliases(tags)
    for family, members in FAMILIES.items():
        if not tags.isdisjoint(members.split()):
            tags.add(family)
    _expand_aliases(tags)
    return tags


def matches(kind, title, query):
    """Match every query fragment, in any order, across the title and tags."""
    tags = tags_for(kind, title)
    return all(any(term in tag for tag in tags) for term in _words(query))
