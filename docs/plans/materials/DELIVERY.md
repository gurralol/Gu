# Texture sets and delivery

In Material Paint, **Texture Sets** appears below the material slots when the
mesh uses more than one distinct material. After starting an editable layer,
**Output → Texture Sets** also opens the controls for a single material.

Choose the active material by name. The checkbox controls batch membership. Use the padlock to keep a projected stroke off an entire material. The layer padlock still applies after unlocking a set. Choose a resolution per empty material before **Set Up Checked Sets**. Projection uses each material's active layer. Each active set has its own output map overrides for Preview Export and delivery. A regular rectangular override is scaled to each tile, and a tiled override needs all the UDIMs in the set. Use Non-Color for data.

**Output → Output Template** stores the map list on this material. For a new stack, **Output → Apply Preset → Separate PBR** sets up the first five maps. If a custom list already exists, enable the maps you need in Output Template. Use + to add a map. Double-click its name to edit. Checked maps are delivered. Pick a source for each RGBA component, including a constant, and use the double arrow to invert it. For user channels enter the identifier such as `user_wear`. **Copy Output Settings** in Texture Sets transfers a separate template to the checked sets on the same object. It keeps their resolutions and overrides.

The filename accepts `{object}`, `{set}`, `{map}` and `{udim}`. Keep `{udim}` when painting several tiles. Extensions follow the selected codec. Each set has one normal convention and an edge padding in output pixels. Padding extends RGB into unpainted neighbors and leaves alpha untouched. Paint coverage and material opacity are separate. The default color output multiplies them for transparency.

Choose linear data for scalar and packed outputs. sRGB applies the Rec. 709 transfer curve to RGB, leaving alpha linear. Premultiplied mode multiplies RGB before encoding. PNG8, PNG16 and uncompressed RGBA TGA clamp to the unit interval. The operator reports clipped files. Use linear 32-bit EXR for HDR emission and signed displacement. A biased height route represents relief −1 through +1 as 0 through 1.

**Export Paint Maps** retains the original quick export. Its Preview Export is a channel proof. A custom file's routes, inversion and packing are applied when exporting textures.

## Target setups

Use **Apply Preset** to replace the output list and normal format. File naming and padding are kept. All presets remain editable. Import BaseColor as sRGB with straight alpha. Import other maps as linear data. Unless marked −Y, interpret normals as tangent-space +Y. These are texture layouts tested by decoding the files in Gu. External engine import and scene configuration need separate verification.

| Preset | Target configuration |
| --- | --- |
| Separate PBR | Principled BSDF. Connect BaseColor RGB and alpha, Roughness and Metallic. Feed Normal through a tangent Normal Map node. Keep Occlusion separate. All PNG16. |
| [glTF · ORM](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#materials) | Bind the same PNG8 image as occlusion (R) and metallic-roughness (G roughness, B metal). Set factors to one. Bind the base color and normal textures. Choose BLEND for transparent color. |
| [Unreal · ORM](https://dev.epicgames.com/documentation/en-us/unreal-engine/using-texture-masks-in-unreal-engine) | Configure a material with a Masks sampler and sRGB disabled for ORM. Route RGB to AO, Roughness and Metallic. Use Normal with −Y and no green-channel flip. Use BaseColor alpha for opacity when needed. PNG8. |
| [Unity · Metallic / Smoothness](https://docs.unity3d.com/2022.3/Documentation/Manual/StandardShaderMaterialParameterMetallic.html) | Standard shader. Use BaseColor as albedo, Normal as Normal Map and Occlusion G. MetallicSmoothness stores metal in red, zeros in green and blue, and 1 − roughness in alpha. Choose metallic alpha as smoothness source with multiplier one. PNG8. |
| Unlit | BaseColor PNG8 to Emission color at strength one. Use the alpha to mix with transparency. |
| Displacement | Linear EXR. Feed the signed red component to Displacement height, set midlevel to zero and choose the scale in scene units. |

## Choose a source

- **Paint Only** gives the authored channels over a transparent background. An unpainted region has zero coverage.
- **Material Channels** evaluates the managed stack over original Principled values. It accepts constants and RGB or Value nodes feeding the base channels. Alpha and emission come from the Principled shader when no authored equivalents replace them. Use the Coverage route separately for the raw painted area. Custom shader links feeding these channels are reported by name.
- **Bake Shader** renders RGB from a connected surface using Cycles CPU on the original mesh in an isolated scene. Choose **Combined** for neutral white lighting or **Emission** to capture an unlit custom network. Apply **Unlit** to export sRGB, or set a linear EXR manually for HDR. Alpha represents the baked UV footprint. The isolated bake includes faces assigned to this set, excluding object modifiers, other scene geometry, scene lights and overrides. Prefer Material Channels for independent data maps.

## Preflight and delivery

Choose **Export Textures** from the Output panel. Pick a parent directory and scope. Active Set always exports the current material. Object and Selection respect the checkboxes in Texture Sets. Every checked material uses its own template. The list previews each final filename, its resolution and the estimated total uncompressed image data. Compression and metadata change the size on disk. Include both set and UDIM tokens when names collide.

Version zero chooses the first free `Textures-vNNN` directory. Enter a positive version for a specific directory. Fix reported issues such as missing overrides, stale bakes and duplicate names before proceeding. The export validates again, writes to a private staging directory, reads back every file, compares pixels, then renames the entire directory. Each delivery includes `manifest.json` with SHA-256 digests, map names, encoding, normal convention and clipping warnings. Esc cancels between files. Existing deliveries remain intact.

## Portable project

In Output Template choose **Portable Project**. Save or pack unsaved textures before collection. The audit checks external dependencies. Pack or localize linked data and movies first. Gu supplies its own Essentials brushes. A new `MaterialProject` folder contains `Project.blend`, relative image paths under `Textures` and `dependencies.json`. Packed paint remains inside the blend. The source project stays open. Move the entire folder together.

For a missing source in a collected project choose **Relink by Hash** and select a local search directory. The operation matches the original image name and link against the saved manifest, then checks content including every recorded UDIM. Existing files, changed links and edited images are skipped. Keep tile numbers in the filenames. Save the project after relinking.
