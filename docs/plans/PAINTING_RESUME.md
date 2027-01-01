# Native painting resume plan

Native painting is the local Gu beta default for new single-tile projects.
Legacy project migration is out of scope. No production promotion. Follow
[NATIVE_LAYER_BACKENDS_PLAN.md](NATIVE_LAYER_BACKENDS_PLAN.md) for acceptance
criteria and commit rules. Work one session at a time and stop at its checkpoint.
Use disposable projects and isolated profiles. Leave the artist's open session alone.

## Day 1 — Custom recipes

1. Review the uncommitted 18.2z reader move, including the new untracked
   scripts/startup/bl_operators/material_legacy_import.py and the compatibility
   entry point in tools/painting. The detached Smart Material and Mask tests and
   frozen corpus passed before pausing. Verify a clean build includes the module,
   rerun affected imports and commit the step with its test note.
2. Insert a custom folder or mask into a native stack as one undoable edit.
   Remap identities, anchors, independent images and mesh inputs. Check failed
   insertion leaves the original material, selection and image counts unchanged.
3. Exercise two instances, local overrides, update, replace, reset and disconnect.
   Save and reopen without the library. Check frozen strokes and hidden masks.

## Day 2 — Painting and controls

4. Exercise new-project setup through the workspace and texture sets. Check
   active canvas changes, masks and undo. Add native multi-tile setup before
   retiring the explicitly labeled legacy UDIM option.
5. Finish 17.3aw and 18.2aa. Verify procedural and sculpt-driven inputs across
   deformation, map changes, regeneration, preview, export and rendering.
6. Finish 18.3p. Audit remaining UI, shortcuts and scripting entry points.
   Verify shader-free operation and replace production tests tied to layer nodes
   with pixel and editability assertions.

## Day 3 — Recovery and performance

7. Complete the software recovery matrix in 19.1t. Repeat the broad suite on
   the final build. The last 158/158 run preceded later shelf and import work.
   Check cold reopen, backup, autosave, failed writes and offline assets.
8. Repeat 19.2i and ordinary paint controls. See materials/NATIVE_BASELINE.md
   for the six synthetic benchmarks. Report callback rates separately from
   physical presentation. Run long tests only in an agreed idle window.

## Release decision

9. Leave 17.6e and physical timing open until appropriate equipment is available.
   Do not reset the GPU driving the desktop. Record simulated recovery separately.
10. Only after acceptance, complete 19.4 and rerun with legacy production
    evaluation disabled. Document backup and native recovery procedures. No automatic
    promotion or push. Start Part II sculpt hardening only after the painting gate.
