# Local Material Designer exchange

**Publish Graph with Maps** writes to a new or empty local folder. Confirm the
graph name, dimensions and graph normal orientation. This setting describes the
normal values already in the graph. Use OpenGL for +Y or DirectX for −Y. If a
graph relies on mesh maps, select its painted mesh and bake those maps first.

- `Source/` is the editable library. Add it as a local library to open the
  graph. A mesh-dependent graph still expects input maps at its destination.
- `Frozen/` holds one 32-bit OpenEXR per connected output. Material bundles
  expand into individual channels. `images.json` records physical dimensions,
  seed, tiling, required maps, orientation, channel encoding, alpha and checksums.
- `exchange.json` identifies the graph and revision. A failed operation does
  not publish a partial set. Keep previous versions by using a fresh folder.

**Import Frozen Material** accepts either the exchange directory or the Frozen
subfolder. Choose the resulting material from Blender's material menu. Import
preserves the current assignment and packs the maps into the new material.
Color and emission are scene-linear. Data maps bypass color conversion. An
explicit opacity output takes precedence over straight base-color alpha. The
importer reverses DirectX green before tangent conversion. It uses signed height
for bump only when no normal is present. For ORM it connects green to roughness
and blue to metallic unless supplied separately. AO and other utility maps stay
available in the shader for the target renderer. No scene units or UVs change.

## Headless jobs

Load the blend containing the graphs and images. These Python operators use
explicit names and work without a screen, active object or material slot.

```python
import bpy
import json

ops = bpy.ops.material
ops.designer_validate(graph="Opal")
ops.designer_evaluate(graph="Opal", width=256, height=128)
ops.designer_bake(graph="Opal", width=1024, directory="/tmp/opal-maps")
ops.designer_publish(graph="Opal", directory="/tmp/opal-package",
                     options=json.dumps({"uid": "opal", "version": 2}))
ops.designer_batch_export(options=json.dumps([
    {"task": "bake", "graph": "Opal", "width": 512, "directory": "/tmp/small-opal"},
    {"task": "evaluate", "graph": "Wear", "maps": {"AO": "Helmet AO"}}
]), report_file="/tmp/new-results.json")
```

Validation compiles the graph and evaluates a small tile. Evaluation checks all
requested outputs and reports array shapes. To get the arrays themselves use
`bl_operators.material_designer.evaluate(tree, width, height, **options)` with
NumPy arrays for mesh maps and source. Bake writes frozen maps. Publish also
includes the editable library. Each operator returns FINISHED on success or
CANCELLED on failure. The batch runs independent jobs even after an error.
Existing published jobs remain available.

Each JSON job accepts `graph`, `task`, `width`, `height`, `outputs` (a list),
`maps` (role to image name), `source` (image name), `overrides` (control ID to
value), `size` in meters, `seed`, `wrap` and `budget` in bytes. Use `directory`
and `normal` for bake or publish. Publish also accepts `uid`, `kind`,
`version` and `presets`. Height defaults to width. Task defaults to bake.
For a single operator pass additional settings through its JSON `options` argument.

Save the list of jobs as JSON, then run from the checkout with a new report path.

```sh
blender -b --factory-startup --disable-autoexec --offline-mode scene.blend \
  --python-exit-code 1 -P tools/painting/designer_batch.py -- jobs.json report.json
```

Use the exit code to detect an incomplete batch. The CLI raises on failure and
requires `--python-exit-code 1` to propagate it to the shell. Read the report
file or the line prefixed `MATERIAL_DESIGNER_REPORT=` on standard output.
Each job has `ok`, `errors` and `outputs`. Errors are keyed by output or by
`*` for request-wide failures. A failed evaluation retries output branches
individually for diagnostics without writing partial images.
