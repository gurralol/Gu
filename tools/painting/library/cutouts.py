# SPDX-License-Identifier: GPL-2.0-or-later
"""Vector reliefs in hundredths of the canvas. Build under system Python with Cairo and Pillow."""
from importlib import import_module
from math import cos, sin, tau, pi, ceil
from pathlib import Path
import random
import sys
from launch_orders import PACKS, rows, batches


def orders():
    data = rows()
    for i, pack in enumerate(PACKS, 1):
        stamps, decals = ([r for r in data if r['pack'] == pack and r['kind'] == k] for k in ('stamp', 'decal'))
        # Include both types in the initial review, then keep the two lines separate.
        for j, items in enumerate([[*stamps[:4], *decals[:3]], *batches(stamps[4:]), *batches(decals[3:])], 1):
            assert 5 <= len(items) <= 10
            yield f'L7.{i}d{j:02}', items


def allocate(plan):
    data = plan.read_text()
    for n, pack in enumerate(PACKS, 1):
        first = next(x for x in data.splitlines() if f"**L7.{n} {pack.title()}" in x)
        items = [f"- [ ] **{k}** {pack.title()} · {b[0]['brief']} to {b[-1]['brief']} ({len(b)})."
                 for k, b in orders() if b[0]['pack'] == pack]
        if n == 1:
            items.insert(0, '- [ ] **L7.0d** Allocate and test the original vector stamp and cutout production line.')
        data = data.replace(first, '\n'.join(items+[first]))
    assert data.count('**L7.0d**') == 1
    plan.write_text(data)


def radial(n, radius, angle=0):
    for i in range(n):
        a = i*tau/n+angle
        yield radius*cos(a), radius*sin(a), a


class Pen:
    def __init__(self, pack, decal):
        import cairo
        self.sheet = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1024, 1024)
        self.ctx = c = cairo.Context(self.sheet)
        c.translate(512, 512)
        c.scale(9.4, 9.4)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        self.palette = {
            'industrial': ('192834', '536777', 'ebb54b', 'd44a30', 'f4eed7'),
            'nature': ('253438', '664736', '839547', 'df9b49', 'e7dcac'),
            'character': ('382636', '7b443a', '326476', 'be6144', 'f2bf88'),
            'stylized': ('302143', '6c385e', '159698', 'ea6942', 'ffcf65')
        }[pack] if decal else None
        self.rand = random.Random(23)

    def paint(self, t, w=0):
        import cairo
        c = self.ctx
        c.set_operator(cairo.OPERATOR_CLEAR if t == 0 else cairo.OPERATOR_OVER)
        if self.palette:
            rgb = bytes.fromhex(self.palette[max(0, min(4, round(t*5)-1))])
            c.set_source_rgb(*(v/255 for v in rgb))
        else:
            c.set_source_rgb(t, t, t)
        if w:
            c.set_line_width(w)
            c.stroke()
        else:
            c.fill()

    def path(self, t, *pts, w=0):
        c = self.ctx
        c.move_to(*pts[:2])
        for i in range(2, len(pts), 2):
            c.line_to(*pts[i:i+2])
        if not w:
            c.close_path()
        self.paint(t, w)

    def line(self, w, t, *pts):
        self.path(t, *pts, w=w)

    def box(self, width, height, t=1, x=0, y=0, w=0):
        self.ctx.rectangle(x-width/2, y-height/2, width, height)
        self.paint(t, w)

    def ellipse(self, rx, ry, t=1, x=0, y=0, angle=0, w=0):
        c = self.ctx
        c.save()
        c.translate(x, y)
        c.rotate(angle)
        c.scale(rx, ry)
        c.arc(0, 0, 1, 0, tau)
        c.restore()
        self.paint(t, w)

    def disc(self, r, t=1, x=0, y=0, w=0):
        self.ellipse(r, r, t, x, y, w=w)

    def arc(self, r, t, start, end, w=3, x=0, y=0):
        self.ctx.arc(x, y, r, start, end)
        self.paint(t, w)

    def star(self, n, outer, inner, t=1, x=0, y=0, angle=-pi/2):
        pts = []
        for i, (u, v, _) in enumerate(radial(n*2, 1, angle)):
            r = inner if i%2 else outer
            pts.extend((x+u*r, y+v*r))
        self.path(t, *pts)

    def rays(self, n, r, end, width, t=1, angle=0):
        for x, y, a in radial(n, 1, angle):
            self.line(width, t, r*x, r*y, end*x, end*y)

    def scatter(self, n, rx, ry, size, t=1, x=0, y=0, stretch=1):
        for _ in range(n):
            a = self.rand.uniform(0, tau)
            k = self.rand.random()**.5
            r = size*self.rand.uniform(.28, 1)
            self.ellipse(r, r*stretch, t*self.rand.uniform(.53, 1), x+rx*k*cos(a), y+ry*k*sin(a), a)

    def leaf(self, x, y, r, width, angle, t=1):
        c = self.ctx
        c.save()
        c.translate(x, y)
        c.rotate(angle)
        c.move_to(-r, 0)
        c.curve_to(-r*.3, -width, r*.4, -width, r, 0)
        c.curve_to(r*.55, width*.6, -r*.4, width*1.35, -r, 0)
        self.paint(t)
        self.line(max(.8, width*.085), .22, -r, 0, r*.68, 0)
        c.restore()

    def image(self):
        from PIL import Image, ImageFilter
        self.sheet.flush()
        out = Image.frombuffer("RGBA", (1024, 1024), self.sheet.get_data(), "raw", "BGRA", 0, 1)
        if self.palette is None:
            out = out.getchannel('R').filter(ImageFilter.GaussianBlur(2.4))
        return out


def draw(root, keys):
    from PIL import Image, ImageDraw
    folder = root/'Cutouts'
    folder.mkdir(exist_ok=True, parents=True)
    records = [(k, row, i) for k, batch in orders() if k in keys for i, row in enumerate(batch)]
    assert records
    page = Image.new("RGB", (880, 116*ceil(len(records)/8)), '#374048')
    labels = ImageDraw.Draw(page)
    for index, (k, row, i) in enumerate(records):
        pen = Pen(row['pack'], row['kind'] == 'decal')
        code = import_module("studies."+k.replace(".", "_"))
        code.render(pen, i)
        art = pen.image()
        edge = art.getchannel('A') if pen.palette else art
        x0, y0, x1, y1 = edge.getbbox()
        if min(x0, y0, 1024-x1, 1024-y1) < 3:
            print("BORDER", row["id"], (x0, y0, x1, y1))
        art.save(folder/(row['id']+".png"))
        x, y = index%8*110, index//8*116
        thumb = art.resize((99, 99), Image.Resampling.LANCZOS)
        page.paste(thumb, (x+5, y), thumb if pen.palette else None)
        labels.text((x+3, y+99), row['brief'][:19], fill='#ffffff')
    page.save(folder/(keys[0]+"-proof.png"))


if __name__ == '__main__':
    if sys.argv[1] == "allocate":
        allocate(Path("docs/plans/MATERIAL_LIBRARY_PLAN.md"))
    else:
        draw(Path(sys.argv[1]), sys.argv[2:])
