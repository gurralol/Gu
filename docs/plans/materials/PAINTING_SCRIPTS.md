# Painting from a script

The buttons for painting are normal Python operators, so they also work without a window.
This script bakes the mesh maps of every painted object, exports all textures and prints a
summary. It ends with exit code 1 when anything failed, and goes on with the other objects.

```python
import json
import sys

import bpy

folder = sys.argv[sys.argv.index("--") + 1]
errors, painted = {}, []

def run(name, operator, **settings):
    try:
        if 'FINISHED' not in operator(**settings):
            errors[name] = "Nothing was done. The reason is in the output above"
    except RuntimeError as error:
        errors[name] = str(error).removeprefix("Error: ").strip()

for obj in bpy.context.view_layer.objects:
    for index, slot in enumerate(obj.material_slots):
        if slot.material and slot.material.native_paint.version and slot.material not in painted:
            painted.append(slot.material)
            bpy.context.view_layer.objects.active = obj
            obj.active_material_index = index
            settings = slot.material.paint_export
            settings.scope, settings.preset = 'MATERIAL', 'GLTF'
            settings.directory, settings.replace = folder, True
            run(slot.material.name + " bake", bpy.ops.material.bake_maps)
            run(slot.material.name + " export", bpy.ops.material.paint_export)

print("RESULT", json.dumps({"materials": [m.name for m in painted], "errors": errors}))
sys.exit(bool(errors) or not painted)
```

Save it as `export.py` and run:

```sh
blender --background model.blend --python-exit-code 1 --python export.py -- /path/to/textures
```

Other useful operators. They act on the active object and its active material.

| Operator | What it does |
| --- | --- |
| `material.native_start(resolution=2048)` | Start painting on a material |
| `material.bake_maps()` | Bake the mesh maps chosen in `material.paint_bake` |
| `material.paint_export()` | Export with the settings in `material.paint_export`. Set `scope` to `'FILE'` for all materials |
| `script.execute_preset(filepath=..., menu_idname="MATERIAL_PT_paint_export_presets")` | Use saved export settings |
| `material.pack_add(directory=..., files=[{"name": "pack.zip"}])` | Add a material pack |
| `material.pack_check()` | Check the files of all packs |
| `material.library_use(key="pack/item")` | Use an item from the library |
| `material.library_save(title="Name")` | Save the selected layer or group to My Library |
| `material.library_share(filepath=...)` | Save My Library as one ZIP file |
| `material.paint_style(style='OIL')` | Add a painting style |

An operator that fails raises `RuntimeError` or returns `{'CANCELLED'}` after printing a warning.
