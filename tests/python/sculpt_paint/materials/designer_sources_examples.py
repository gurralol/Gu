# SPDX-License-Identifier: GPL-2.0-or-later
"""Build, override, save and reopen the reference graphs. Optional -- output_dir 2048."""
import json
from pathlib import Path
import resource
import sys
import tempfile
from time import perf_counter

import bpy
import numpy as np
from bl_operators import material_designer as md, material_examples

sys.path.insert(0, str(Path(__file__).parent))
from designer_sources_benchmark import thumbnail


CHANNELS = dict(color=4, height=1, roughness=1, metallic=1, normal=3, ao=1)


def render(tree, size):
    stats = {}
    start = perf_counter()
    result = md.evaluate(tree, size, size, stats=stats)
    elapsed = perf_counter()-start
    assert set(result) == set(CHANNELS)
    assert max(stats.values()) == 1 and len(stats) >= 8
    for channel, field in result.items():
        assert field.shape == (size, size, CHANNELS[channel]) and np.isfinite(field).all(), channel
        assert field.min() >= -1.e-6 and field.max() <= 1.+1.e-6, (channel, field.min(), field.max())
        if channel != 'metallic':
            assert np.ptp(field) > .005, channel
    np.testing.assert_allclose(np.linalg.norm(2*result['normal']-1, axis=2), 1., atol=1e-5)
    return result, elapsed


def run(output, full_size):
    results = {}
    saved = {}
    for family in ('bricks', 'fabric', 'scales'):
        make = getattr(material_examples, family)
        tree = make()
        assert md.validate(tree) and not md.required_maps(tree)
        assert tree.nodes.active.channel == "color"
        another = make()
        assert [p.uid for p in md.parameters(tree)] == [p.uid for p in md.parameters(another)]
        bpy.data.node_groups.remove(another)
        fields, preview = render(tree, 256)
        saved[tree.name] = fields
        controls = md.parameters(tree)
        override = controls[0]
        changed = md.evaluate(tree, 256, 256, overrides={override.uid: override.minimum})
        assert np.mean(np.abs(changed['height']-fields['height'])) > .005
        assert not np.array_equal(changed['normal'], fields['normal'])
        assert not np.array_equal(changed['roughness'], fields['roughness'])
        restored = md.evaluate(tree, 256, 256)
        for key in fields:
            np.testing.assert_array_equal(restored[key], fields[key])
        reference, elapsed = render(tree, full_size)
        if output:
            rgb = reference['color'][..., :3]
            normal = 2*reference['normal']-1
            lit = np.maximum(0., normal@np.array([-.56, .48, .67], np.float32))[..., None]
            thumbnail(rgb*(.38+.96*lit)*reference['ao'], output / (family + ".png"))
        del reference
        results[tree.name] = dict(nodes=len(tree.nodes), channels=list(fields), controls=[p.name for p in controls],
                                  preview_s=preview, export_size=full_size, export_s=elapsed,
                                  peak_process_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        print("PASS", tree.name, results[tree.name], flush=True)
    with tempfile.TemporaryDirectory() as temp:
        path = str((output or Path(temp)) / "Designer Examples.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        for name, old in saved.items():
            current = md.evaluate(bpy.data.node_groups[name], 256, 256)
            for channel, field in old.items():
                np.testing.assert_array_equal(current[channel], field)
    if output:
        (output / "graphs.json").write_text(json.dumps(results, indent=2), encoding='utf-8')
    print("PASS all reference graphs after reopening")


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    run(Path(args[0]) if args else None, int(args[1]) if len(args) > 1 else 512)
