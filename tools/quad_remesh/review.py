# SPDX-License-Identifier: GPL-2.0-or-later
"""Make a blind comparison sheet. Use system Python (Pillow) and the bundled Blender.

Pass --named before the destination to label the columns after scoring.
Only the front projection is shown. Turn the mesh in Blender to check the
interior and back.
"""
from pathlib import Path
import sys


def export():
    from measure import read, subdivide
    import pickle
    output, *files = sys.argv[sys.argv.index("--") + 1:]
    with open(output, "wb") as stream:
        for path in files:
            v, f = read(Path(path))
            pickle.dump((v, f, *subdivide(v, f)), stream)


def draw(p, vertices, faces, center, scale, wire):
    from PIL import ImageDraw
    from math import sqrt
    d = ImageDraw.Draw(p)
    coords = [(p.width/2+(x-center[0])*scale, p.height/2-(z-center[1])*scale)
              for x, y, z in vertices]
    for face in sorted(faces, key=lambda f: -sum(vertices[i][1] for i in f)):
        a, b, c, e = (vertices[i] for i in face)
        ux, uy, uz = (x-y for x, y in zip(c, a))
        vx, vy, vz = (x-y for x, y in zip(e, b))
        x, y, z = uy*vz-uz*vy, uz*vx-ux*vz, ux*vy-uy*vx
        if y >= 0:
            continue
        light = (-.43*x-.73*y+.53*z)/sqrt(x*x+y*y+z*z)
        t = 88+int(145*max(0., light))
        d.polygon([coords[i] for i in face], fill=(t-12, t, t+10),
                  outline=(25, 38, 51) if wire else None, width=2)


def main():
    import os
    import pickle
    from PIL import Image, ImageDraw, ImageFont
    import random
    import subprocess
    import tempfile
    named = sys.argv[1] == "--named"
    dest, *files = sys.argv[2 if named else 1:]
    if not named:
        random.Random(17).shuffle(files)
    blender = os.getenv('BLENDER', str(Path.home()/'Projects/build_blendphys/bin/blender'))
    image = Image.new("RGB", (660*len(files), 1350), "#17222c")
    font = ImageFont.truetype("DejaVuSans.ttf", 28)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp)/"surfaces")
        subprocess.run([blender, "-b", "--factory-startup", "--threads", "2", "--python-exit-code",
                        "1", "-P", __file__, "--", path, *files], check=True)
        with open(path, "rb") as stream:
            for i, file in enumerate(files):
                v, f, sv, sf = pickle.load(stream)
                name = Path(file).stem.split("-")[0]
                center, scale = {"portrait": ((.23, .16), 585), "holdout": ((0, .1), 384),
                                 "sleeve": ((0, 1), 239), "hair": ((0, 1), 253)}[name]
                label = chr(65+i)
                if named:
                    folder = Path(file).parent.name
                    label = {"baseline": "QuadriFlow", "installed": "Quad Copy",
                             "instant": "Instant Meshes", "extended": "Extended",
                             "quadwild": "QuadWild", "openclare": "openclare"}.get(folder, folder)
                ImageDraw.Draw(image).text((i*660+25, 14), f"{label}     {len(f):,} quads",
                                           fill="#f3f5f7", font=font)
                for j, (points, faces) in enumerate(((v, f), (sv, sf))):
                    patch = Image.new("RGB", (640, 630), "#2c3945")
                    draw(patch, points, faces, center, scale, j == 0)
                    image.paste(patch, (i*660+10, 64+j*642))
    image.resize((image.width//2, image.height//2), Image.Resampling.LANCZOS).save(dest)
    if not named:
        Path(dest+".key").write_text("\n".join(files)+"\n")


if __name__ == "__main__":
    if "bpy" in sys.modules:
        sys.path.insert(0, str(Path(__file__).parent))
        export()
    else:
        main()
