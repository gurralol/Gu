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
