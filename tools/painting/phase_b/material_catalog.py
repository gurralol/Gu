# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint catalog metadata. Browser state is independent of the current blend file."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import tempfile
import unicodedata
from zlib import crc32


VIEWS = ('All', 'Installed', 'Local', 'Favorites', 'Recent', 'Updates')
FILTERS = ('Type', 'Family', 'Style', 'Mapping', 'Resolution', 'Source', 'License', 'Availability')

_WORDS = re.compile(r'[^\W_]+')


def _words(text):
    text = text.casefold().replace("'", "").replace("’", "")
    if not text.isascii():
        # Fold accents but retain non-Latin marks such as voiced Japanese syllables.
        text = unicodedata.normalize("NFD", text)
        text = unicodedata.normalize("NFC", ''.join(c for c in text if not '\u0300' <= c <= '\u036f'))
    return _WORDS.findall(text)


def search_text(kind, metadata):
    """Keep local synonyms separate from native tags and the original pack contents."""
    words = set(_words(metadata))
    if 'freckle' in words:
        words.add('freckles')
    if 'tartan' in words:
        words.add('plaid')
    if kind == 'mask' and {'convex', 'wear'} <= words:
        words.add('edge')
    return ' ' + ' '.join(sorted(words))


def query_terms(query):
    # Prefix a separator so dust matches dusty but cannot match industrial.
    # East Asian titles often have no spaces between words. Preserve partial search there.
    return [word if unicodedata.east_asian_width(word[0]) in {'W', 'F'} else ' ' + word
            for word in _words(query)]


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
        text = search_text(item['kind'], ' '.join((item['title'], item['id'], item['catalog'],
                                                  *item['tags'], *item['synonyms'], *facets)))
        total = item['bytes'] + sum(item['preview'].get(view, {}).get('bytes', 0)
                                    for view in ('detail', 'example'))
        try:
            total += (Path(root) / item['path']).with_name('manifest.json').stat().st_size
        except OSError:
            pass
        return cls(Path(root), pack, item, installed, status, total, facets, text)


class Search:
    """Cooperative search, with explicit cancellation so stale matches stay private."""

    def __init__(self, rows, view, query, filters, favorites, recent, versions):
        self.rows = rows
        self.view = view
        self.words = query_terms(query)
        self.active = [(i, filters[label]) for i, label in enumerate(FILTERS) if filters.get(label)]
        self.favorites = favorites
        self.recent = {key: i for i, key in enumerate(recent)}
        self.versions = versions
        self.offset = 0
        self.results = []
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        self.results.clear()

    def advance(self, limit=1024):
        if self.cancelled:
            return False
        end = min(len(self.rows), self.offset + limit)
        view = self.view
        for entry in self.rows[self.offset:end]:
            if (view == 'Installed' and not entry.installed) or (view == 'Local' and entry.installed):
                continue
            if view == 'Favorites' and entry.key not in self.favorites:
                continue
            if view == 'Recent' and entry.key not in self.recent:
                continue
            if view == 'Updates':
                installed = self.versions.get(entry.key)
                if installed is None or entry.item['version'] <= installed:
                    continue
            if self.active and any(value != entry.facets[i] for i, value in self.active):
                continue
            if not self.words or all(word in entry.text for word in self.words):
                self.results.append(entry)
        self.offset = end
        if end < len(self.rows):
            return True
        if view == 'Recent':
            self.results.sort(key=lambda e: self.recent[e.key])
        return False


class Catalog:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.file = self.directory / 'choices.json'
        self.message = ""
        self.generation = 0
        self.entries = {}
        self.remember = None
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
        self.generation += 1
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
        for _ in self.incremental(root, report, status=status):
            pass

    def incremental(self, root, report, *, status='Available', batch=256):
        """Reuse matching entries. Only publish the new set after completing the whole pack."""
        root = Path(root)
        installed = root.parent.name == '.material-pack-' + report['id']
        rows = {}
        unchanged = True
        for count, item in enumerate(report['items'], start=1):
            token = str(root) + '/' + item['id']
            old = self.entries.get(token)
            if old and old.pack == report['id'] and old.item == item and old.status == status:
                rows[token] = old
            else:
                rows[token] = Entry.create(root, report['id'], item, installed, status)
                unchanged = False
            if not count % batch:
                yield count
        if unchanged and len(rows) == sum(row.root == root for row in self.entries.values()):
            return
        self.entries = {key: entry for key, entry in self.entries.items() if entry.root != root}
        self.entries.update(rows)
        self.rebuild()
        if self.remember and status in {'Available', 'Disabled'}:
            self.remember(self, root, report)

    def rebuild(self):
        self.generation += 1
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

    def begin(self, view='All', query='', filters=None):
        return Search(self.ordered, view, query, filters or {}, self.favorites, self.recent, self.versions)

    def search(self, *args, **kwargs):
        job = self.begin(*args, **kwargs)
        while job.advance():
            pass
        return job.results
