# Advanced brush import

**Decision.** Prioritize an importable grayscale tip with an explicit settings
summary. Defer ABR decoding until format coverage, rights and a reference set
have been established. Adobe's [Painter compatibility table](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/painting/presets/photoshop-brush-presets/photoshop-brush-parameters-compatibility)
illustrates how preset controls can vary across engines.

**Prototype boundary.** Test an image plus a versioned settings file for tip
orientation, spacing, size, scatter seed, pressure response, alpha and flow.
Preview a short stroke before creation. Mark unsupported dual tips, wet mixing,
bristles and tool-specific dynamics explicitly. Leave existing brushes and
keymaps intact. Textured native strokes need raster checkpoints for history.

**Dependencies and distribution.** Reuse the image loader and local Brush data.
Assess an authorized reader independently for each additional file version.
Review its source, license, dependencies and allocation bounds. A user's ability
to use a personal preset does not establish permission to ship its tip. Keep
original synthetic marks in tests and include proof of rights before adding
any pack.

**Evidence needed.** Compare asymmetric tips at 0°, 90° and 180°, seeded
scatter, very short lines, 2D and projected seams, erase, undo and a packed
file reopened without the source. Test truncated files, excessive dimensions
and cancellation. Verify pressure and tilt on physical hardware before making
a fidelity claim.
