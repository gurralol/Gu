# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run in a window with --factory-startup --python-exit-code 1 --python bl_references_gpu.py."""

from pathlib import Path
from tempfile import TemporaryDirectory

import bpy


def sample(region):
    bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=2)
    with TemporaryDirectory() as directory:
        path = str(Path(directory) / "board.png")
        bpy.ops.screen.screenshot(filepath=path)
        shot = bpy.data.images.load(path)
        try:
            x = region.x + region.width // 2
            y = region.y + region.height // 2
            start = (y * shot.size[0] + x - 160) * 4
            return [tuple(round(c * 255) for c in shot.pixels[i:i+3])
                    for i in range(start, start + 9 * 160, 160)]
        finally:
            bpy.data.images.remove(shot)


def check():
    area = max(bpy.context.screen.areas, key=lambda a: a.width * a.height)
    area.type = 'REFERENCES'
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    source = bpy.data.images.new("Patches", 360, 80, alpha=True, float_buffer=True)
    colors = [(v, v, v, 1) for v in (0, 0.18, 0.5, 1)]
    colors += [(1, 0, 0, 1), (0, 1, 0, 1), (0, 0, 1, 1), (2, 0, 0, 1), (0, 0, 0, 0)]
    source.pixels[:] = [c for rgba in colors for c in rgba * 40] * 80
    source.update()
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.references.add(session_uid=source.session_uid, link=True)
        item = space.board.images[0]
        item.position = (0, 0)
        item.size = (360, 80)
        item.selected = False
        pixels = sample(region)
        print("PIXELS", pixels, flush=True)
        assert pixels[0] == (0, 0, 0) and pixels[3] == (255, 255, 255)
        assert pixels[1:3] == [(118, 118, 118), (188, 188, 188)]
        assert pixels[4:8] == [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 0, 0)]
        board = space.board.adjustments
        board.grayscale = True
        gray = sample(region)
        assert gray[:4] == pixels[:4] and gray[8] == pixels[8], gray
        for rgb, expected in zip(gray[4:8], (127, 220, 76, 174)):
            assert max(rgb) == min(rgb) and abs(rgb[0] - expected) <= 1, gray
        board.grayscale = False
        item.adjustments.grayscale = True
        assert sample(region) == gray
        space.show_original = True
        assert sample(region) == pixels
        space.show_original = False
        item.adjustments.enabled = False
        assert sample(region) == pixels
        for name, value, index, expected in (
                ("exposure", -1, 3, 188), ("brightness", 0.25, 0, 64),
                ("contrast", -1, 0, 128), ("gamma", 2, 1, 173)):
            setattr(board, name, value)
            result = sample(region)
            assert abs(result[index][0] - expected) <= 1, (name, result)
            setattr(board, name, board.bl_rna.properties[name].default)
        board.saturation = 0
        assert sample(region) == gray
        board.saturation = 1
        board.hue = 120
        shifted = sample(region)
        assert shifted[4][1] > 253 and shifted[4][0] <= 1, shifted
        board.grayscale = True
        assert len(set(sample(region)[4])) == 1
        board.grayscale = False
        assert sample(region) == shifted
        board.hue = 0
        board.black_point = 0.5
        board.white_point = 0.7
        result = sample(region)
        assert result[1] == (0, 0, 0) and result[2] == (255, 255, 255), result
        board.white_point = 0.1
        assert board.white_point > board.black_point
        board.white_point = 1
        board.black_point = 0
        board.midtones = 2
        assert abs(sample(region)[1][0] - 173) <= 1
        board.midtones = 1
        board.mode = 'POSTERIZE'
        board.grayscale = True
        result = sample(region)
        bands = sorted({c[0] for c in result[:8]})
        assert len(bands) == 5 and all(abs(v - i * 255 / 4) <= 1 for i, v in enumerate(bands)), result
        board.mode = 'THRESHOLD'
        assert sample(region)[:4] == [(0, 0, 0)] * 2 + [(255, 255, 255)] * 2
        board.threshold = 0
        assert sample(region)[0] == (255, 255, 255)
        board.mode = 'OFF'
        board.grayscale = False
        board.invert = True
        assert sample(region)[4] == (0, 255, 255)
        board.invert = False
        board.flip = True
        assert sample(region) == pixels[::-1]
        item.adjustments.enabled = True
        item.adjustments.grayscale = False
        item.adjustments.flip = True
        assert sample(region) == pixels
        item.rotation = 3.14159265
        assert sample(region) == pixels[::-1]
        item.rotation = 0
        item.adjustments.flip = board.flip = False
        board.blur = 48
        blurred = sample(region)
        assert 0 < blurred[4][1] < 255, blurred
        assert blurred[8][0] > blurred[8][1], blurred
        board.blur = 0
        assert sample(region) == pixels
        board.shadows = 0.6
        lifted = sample(region)
        assert lifted[1][0] > pixels[1][0] and lifted[3] == pixels[3], lifted
        board.shadows = 0
        board.highlights = -1
        compressed = sample(region)
        assert compressed[1] == pixels[1] and compressed[3][0] < 255, compressed
        board.highlights = 0
        board.temperature = 0.5
        r, g, b = sample(region)[2]
        assert r > g > b
        board.temperature = 0
        def bins():
            _ = space.histogram
            bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=2)
            return list(space.histogram_bins)

        distribution = bins()
        assert distribution[0] and distribution[255], [(i, v) for i, v in enumerate(distribution) if v]
        board.brightness = -1
        assert bins()[0] == 1
        space.edit_selection = True
        assert sum(bins()) == 0
        item.selected = True
        assert bins()[255] > 0
        item.selected = False
        space.edit_selection = False
        board.brightness = 0
        with bpy.context.temp_override(area=area, region=region):
            bpy.ops.references.curves()
        assert sample(region) == pixels
        board.curves.curves[0].points[1].location = (1, 0.5)
        board.curves.update()
        assert abs(sample(region)[4][0] - 128) <= 1
        with bpy.context.temp_override(area=area, region=region):
            bpy.ops.references.curves(clear=True)
        assert sample(region) == pixels
        board.false_color = True
        diagnostic = sample(region)
        assert diagnostic[0][2] > diagnostic[0][0] and diagnostic[3][0] > diagnostic[3][2]
        assert diagnostic[8] == pixels[8]
        board.grayscale = True
        assert sample(region) == gray
        board.grayscale = False
        assert sample(region) == diagnostic
        board.false_color = False
        item.adjustments.false_color = True
        assert sample(region) == diagnostic
        item.adjustments.false_color = False
        assert sample(region) == pixels
        # Sample just below and above every false-color boundary.
        palette = [(48, 41, 148), (18, 140, 219), (38, 191, 140),
                   (240, 222, 71), (255, 133, 33), (232, 38, 51)]
        board.false_color = True
        for offset in (-0.01, 0.01):
            values = [((i / 6 + offset + 0.055) / 1.055) ** 2.4 for i in range(1, 6)]
            ramp = [(v, v, v, 1) for v in values] + [(0, 0, 0, 1)] * 4
            source.pixels[:] = [c for rgba in ramp for c in rgba * 40] * 80
            source.update()
            result = sample(region)
            expected = palette[:5] if offset < 0 else palette[1:]
            for rgb, target in zip(result, expected):
                assert all(abs(a - b) <= 1 for a, b in zip(rgb, target)), (offset, result)
    print("PASS", flush=True)
    bpy.context.preferences.view.use_save_prompt = False
    bpy.app.timers.register(lambda: (bpy.ops.wm.quit_blender(), None)[1])


check()
