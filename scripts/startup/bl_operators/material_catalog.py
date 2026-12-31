# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint catalog metadata. Browser state is independent of the current blend file."""
from dataclasses import dataclass
import json
from pathlib import Path
import tempfile
from zlib import crc32


VIEWS = ('All', 'Installed', 'Local', 'Favorites', 'Recent', 'Updates')
FILTERS = ('Type', 'Family', 'Style', 'Mapping', 'Resolution', 'Source', 'License', 'Availability')


@dataclass(frozen=True)
class Entry:
    root: Path
    pack: str
    item: dict
    installed: bool
    status: str
    size: int
    facets: tuple
    text: str

    @property
    def key(self):
        # Both the asset and its namespace survive a title change or pack upgrade.
        return self.pack + ':' + self.item['id']

    @property
    def token(self):
        return str(self.root) + '/' + self.item['id']

    @classmethod
    def create(cls, root, pack, item, installed, status):
        size = max((max(image['size']) for image in item['images']), default=0)
        source = item['source']
        facets = (item['kind'].title(), item['catalog'].split('/')[-1], item['style'], item['mapping'],
                  f"{size} px" if size else "No fixed resolution", source['origin'].replace('_', ' ').title(),
                  source['license'] or "Unspecified", status)
        text = ' '.join((item['title'], item['id'], item['catalog'], *item['tags'], *item['synonyms'],
                         *facets)).casefold()
        total = item['bytes'] + sum(item['preview'].get(view, {}).get('bytes', 0)
                                    for view in ('detail', 'example'))
        try:
            total += (Path(root) / item['path']).with_name('manifest.json').stat().st_size
        except OSError:
            pass
        return cls(Path(root), pack, item, installed, status, total, facets, text)


class Catalog:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.file = self.directory / 'choices.json'
        self.message = ""
        self.entries = {}
        self.favorites = set()
        self.recent = []
        self.rebuild()
        if self.file.is_file():
            try:
                data = json.loads(self.file.read_text(encoding='utf-8'))
                for values in (data['favorites'], data['recent']):
                    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                        raise ValueError("Invalid browser preferences")
                self.favorites = set(data['favorites'])
                self.recent = data['recent'][:64]
            except (OSError, ValueError, TypeError, KeyError) as error:
                self.message = str(error)

    def save(self):
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            data = dict(favorites=sorted(self.favorites), recent=self.recent)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.directory, delete=False) as file:
                json.dump(data, file)
            Path(file.name).replace(self.file)
        except OSError:
            self.message = "Choices kept for this session. Check the user configuration folder"

    def toggle(self, key):
        self.favorites.symmetric_difference_update((key,))
        self.save()

    def used(self, key):
        self.recent = [key] + [uid for uid in self.recent if uid != key][:63]
        self.save()

    def add(self, root, report, *, status='Available'):
        root = Path(root)
        installed = root.parent.name == '.material-pack-' + report['id']
        rows = [Entry.create(root, report['id'], item, installed, status) for item in report['items']]
        self.entries = {key: entry for key, entry in self.entries.items() if entry.root != root}
        self.entries.update((row.token, row) for row in rows)
        self.rebuild()

    def rebuild(self):
        self.versions = {}
        facets = [set() for _ in FILTERS]
        for entry in self.entries.values():
            if entry.installed:
                self.versions[entry.key] = max(entry.item['version'], self.versions.get(entry.key, 0))
            for options, value in zip(facets, entry.facets):
                options.add(value)
        # Keep enum strings alive while Blender uses them. Numeric identities survive resorting.
        self.options = {}
        for label, options in zip(FILTERS, facets):
            menu = [('ANY', 'All', '', 0)]
            menu.extend(('=' + value, value, '', 1+(crc32(value.encode()) & 0x3fffffff))
                        for value in sorted(options, key=str.casefold))
            self.options[label] = menu
        self.ordered = sorted(self.entries.values(), key=lambda e: (e.item['title'].casefold(), e.key))

    def search(self, view='All', query='', filters=None):
        words = query.casefold().split()
        active = [(i, (filters or {}).get(label)) for i, label in enumerate(FILTERS)
                  if (filters or {}).get(label)]
        recent = {key: i for i, key in enumerate(self.recent)}
        result = []
        for entry in self.ordered:
            if view == 'Installed' and not entry.installed or view == 'Local' and entry.installed:
                continue
            if view == 'Favorites' and entry.key not in self.favorites:
                continue
            if view == 'Recent' and entry.key not in recent:
                continue
            if view == 'Updates':
                installed = self.versions.get(entry.key)
                if installed is None or entry.item['version'] <= installed:
                    continue
            if any(value != entry.facets[i] for i, value in active):
                continue
            if all(word in entry.text for word in words):
                result.append(entry)
        if view == 'Recent':
            result.sort(key=lambda e: recent[e.key])
        return result
