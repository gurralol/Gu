# SPDX-License-Identifier: GPL-2.0-or-later
"""Compose editable graph studies. Every branch consists of ordinary Designer nodes."""
import numpy as np
from bl_operators import material_designer as md, material_examples, material_publish_graph as graphs


def rgb(code):
    values = np.array(tuple(bytes.fromhex(code)), np.float32)/255
    return tuple(np.where(values <= .04045, values/12.92, ((values+.055)/1.055)**2.4))


class Studio(material_examples._Surface):
    def height(self, spec, branch):
        """One of two relief branches. The second may also warp the primary grid."""
        kind, *data = spec.split()
        kind = kind.upper()
        inv = kind.startswith('!')
        kind = kind.lstrip('!')
        name, y = (("Detail", -440) if branch else ("Structure", 175))
        if kind == 'SEAMS':
            uv = self.node('MESH_MAP', "UV coverage", -1, y, Role='COVERAGE')
            distance = self.node('DISTANCE', "Island boundary", 0, y, Mask=(uv, 'Value'), Units='METERS')
            magnitude = self.node('MATH', "Both sides", 1, y, A=(distance, 'Distance'), Operation='ABS')
            taper = self.node('REMAP', "Seam width", 2, y, Value=(magnitude, 'Value'),
                              FromMax=float(data[0]), ToMin=1., ToMax=0.)
            self.control(taper, 'FromMax', "Seam Width", .001, .1, "Stitching", "Falloff in meters")
            value = taper, 'Value'
        elif kind.startswith('@'):
            role, _, channel = kind[1:].partition('.')
            node = self.node('MESH_MAP', role.title(), 0, y, Role=role)
            if channel:
                value = self.node('SPLIT', "Direction", 1, y, Color=(node, 'Color')), channel
            else:
                value = node, 'Value'
        elif kind == 'SOURCE':
            value = self.node('SPLIT', "Paint levels", 1, y, Color=self.source), data[0].upper()
            if len(data) == 2:
                edge = self.node('EDGE_DETECT', "Edge response", 2, y, Value=value, Strength=float(data[1]))
                self.control(edge, 'Strength', "Edge Gain", .1, 64., "Edges", "Sensitivity to small changes")
                value = edge, 'Mask'
        elif kind in {'NOISE', 'FRACTAL', 'CLOUDS', 'GRUNGE', 'CELLS', 'EDGE', 'ISLAND', 'GRAIN'}:
            key = {'EDGE': 'CELLS', 'ISLAND': 'CELLS', 'GRAIN': 'DIRECTIONAL'}.get(kind, kind)
            args = {}
            n = int(data[0])
            if kind == 'GRAIN':
                args.update(Stretch=int(data[1]), Direction=data[2].upper() if len(data) > 2 else 'HORIZONTAL')
            elif len(data) > 1:
                arg = dict(CELLS='Jitter', FRACTAL='Persistence', CLOUDS='Distortion', GRUNGE='Contrast')[key]
                args[arg] = float(data[1])
            node = self.node(key, name, 0, y, Scale=n, Seed=23 if branch else 7, **args)
            self.control(node, 'Scale', name+' Frequency', max(1, n//3), min(256, n*3), name,
                         "Number of periods along one tile edge")
            if kind == 'ISLAND':
                value = self.node('ISLAND_RANDOM', "Cell variation", 1, y, ID=(node, 'ID'), Seed=31), 'Value'
            else:
                value = node, 'Edge' if kind == 'EDGE' else 'Height'
        else:
            c, r = map(int, data[:2])
            width, stagger, bend, twist = [*map(float, data[2:6]), 0., 0., 0.][:4]
            direction = data[6].upper() if len(data) >= 7 else 'HORIZONTAL'
            warp = 0.
            if len(data) == 8:
                noise = self.node('NOISE', name+" Warp", -2, y, Scale=max(2, min(c, r)//2), Seed=35)
                wave = self.node('REMAP', name+" Distortion", -1, y, Value=(noise, 'Height'),
                                 ToMin=0., ToMax=float(data[7]))
                self.control(wave, 'ToMax', name+" Distortion", 0., 4., name, "Warp the grid in repeat units")
                warp = wave, 'Value'
            node = self.node('MOTIF', name, 0, y, Profile=kind, Columns=c, Rows=r, Width=width,
                             Stagger=stagger, Bend=bend, Twist=twist, Direction=direction, Warp=warp)
            for key, count in (('Columns', c), ('Rows', r)):
                self.control(node, key, name+' '+key, max(1, count//2), min(256, count*3), name,
                             "Repeats across the surface")
            self.control(node, 'Width', name+' Width', .01, .25, name, "Stroke or bevel width in repeat units")
            value = node, 'Height'
        if inv:
            value = self.node('REMAP', "Invert "+name, 2, y, Value=value, ToMin=1., ToMax=0.), 'Value'
        return value

    def relief(self, first, second, composition):
        a, b = self.height(first, False), self.height(second, True)
        mode, weight, gamma, *levels = composition.split()
        blend = self.node('MASK_COMBINE', "Layer details", 3, 25, A=a, B=b, Mode=mode.upper(), Opacity=float(weight))
        self.control(blend, 'Opacity', "Detail Strength", 0., 1., "Finish", "Mix the secondary texture")
        lo, hi = map(float, levels) if levels else (0., 1.)
        contour = self.node('LEVELS', "Profile", 4, 25, Value=(blend, 'Mask'), InBlack=lo, InWhite=hi,
                            Gamma=float(gamma))
        self.control(contour, 'Gamma', "Profile", .18, 4., "Finish", "Adjust dark to light balance")
        return contour, 'Value'

    def ramp(self, value, colors):
        a, b, c = [(*rgb(code), 1.) for code in colors.split()]
        ramp = self.node('GRADIENT_MAP', "Pigment", 6, 95, Value=value, Low=a, Mid=b, High=c)
        self.control(ramp, 'Midpoint', "Midpoint", .1, .9, "Pigment", "Position of the center swatch")
        return ramp

    def finish_filter(self, value, grade, operation=None):
        ev, contrast, saturation, hue, opacity = map(float, grade.split())
        surface = self.source
        if operation:
            op, radius, *modifiers = operation.split()
            kwargs = {}
            if modifiers:
                kwargs['Strength' if op == 'sharpen' else 'Angle'] = float(modifiers[0])
            blur = self.node(op.upper()+'_COLOR', op.replace('_', ' ').title(), 3, 620, Color=surface,
                             Radius=int(radius), **kwargs)
            self.control(blur, 'Radius', "Radius", 0, 12, "Filter", "Pixel radius of the sampled neighborhood")
            surface = blur, 'Color'
        adjusted = self.node('COLOR_ADJUST', "Grade", 4, 450, Color=surface, Exposure=ev, Contrast=contrast,
                             Saturation=saturation, Hue=hue, Clamp=True)
        self.control(adjusted, 'Exposure', "Exposure", -2., 2., "Grade", "Shift the filtered image in stops")
        mask = self.node('MATH', "Effect mask", 5, -50, A=value, B=self.alpha, Operation='MULTIPLY')
        blend = self.node('BLEND', "Intensity", 6, 310, A=self.source, B=(adjusted, 'Color'),
                          Mask=(mask, 'Value'), Opacity=opacity)
        self.control(blend, 'Opacity', "Intensity", 0., 1., "Filter", "Zero preserves the incoming paint")
        split = self.node('SPLIT', "Keep source alpha", 7, 300, Color=(blend, 'Color'))
        output = self.node('COMBINE', "Filtered color", 8, 300, R=(split, 'R'), G=(split, 'G'),
                           B=(split, 'B'), A=self.alpha)
        md.output(self.tree, output, 'Color', 'color', x=9*258, y=300)


def make(row, recipe):
    first, second, composition, *extra = recipe
    kind = row['kind']
    studio = Studio(row['brief'], .2)
    tree = studio.tree
    if kind == 'filter':
        studio.source = studio.node('SOURCE', 'Paint below', 0, 620), 'Color'
        studio.alpha = studio.node('SPLIT', 'Coverage', 1, 620, Color=studio.source), 'A'
    value = studio.relief(first, second, composition)
    if kind in {'generator', 'mask', 'grunge'}:
        node = studio.node('SCAN', "Contrast", 5, 120, Value=value, Position=.5, Width=1.)
        studio.control(node, 'Position', "Threshold", .05, .95, "Coverage", "Cutoff for mask selection")
        studio.control(node, 'Width', "Softness", .01, 1., "Coverage", "Feather around the threshold")
        studio.control(node, 'Invert', "Invert", 0., 1., "Coverage", "Swap selected and protected pixels")
        md.output(tree, node, 'Value', 'mask', x=1650, y=120)
    elif kind == 'filter':
        studio.finish_filter(value, *extra)
    else:
        color = studio.ramp(value, extra[0])
        if kind == 'pattern':
            md.output(tree, color, 'Color', 'color', x=1920, y=105)
            md.output(tree, *value, 'height', x=1920, y=-180)
        else:
            size, depth, rough, peak, metal = map(float, extra[1].split())
            tree.size = size
            studio.finish(color, value, depth, (rough, peak), metallic=metal)
    md.validate(tree)
    return tree


def probe(tree, kind):
    result = {}
    trial = graphs.evaluate(tree, 127)
    key = 'mask' if 'mask' in trial else 'height' if 'height' in trial else 'color'
    signal = trial[key][..., 0]
    assert np.isfinite(signal).all() and np.ptp(signal) > .005, (tree.name, signal.min(), signal.max())
    np.testing.assert_array_equal(signal, graphs.evaluate(tree, 127)[key][..., 0])
    result['range'] = [float(signal.min()), float(signal.max())]
    roles = md.required_maps(tree)
    if roles:
        try:
            md.evaluate(tree, 64, 64)
        except ValueError as ex:
            assert any(r in str(ex) for r in roles)
        else:
            raise AssertionError("Undeclared geometry fallback")
    if kind == 'filter':
        _, source = graphs.fixture(127, ())
        source[:, :12] = 0.
        uid = next(p.uid for p in md.parameters(tree) if p.name == 'Intensity')
        off = md.evaluate(tree, 127, 127, source=source, overrides={uid: 0.})['color']
        np.testing.assert_allclose(off, source, atol=1e-6)
        on = md.evaluate(tree, 127, 127, source=source)['color']
        np.testing.assert_array_equal(on[..., 3], source[..., 3])
        result['effect'] = float(abs(on-source).max())
        assert result['effect'] > .001
    if kind in ('mask', 'generator'):
        uid = next(p.uid for p in md.parameters(tree) if p.name == 'Invert')
        negative = graphs.evaluate(tree, 127, overrides={uid: 1.})['mask']
        np.testing.assert_allclose(negative + trial['mask'], 1., atol=1e-6)
    return result
