# Native painting — finish the artist workflow first

**Next session starts at A1.** The current local Gu beta defaults to native
single-tile setup. This plan sets the order for the remaining work in
[Part I](NATIVE_LAYER_BACKENDS_PLAN.md). Use its numbered steps, tests and commit
rules. Split large steps before coding. Record what works in the installed local
build, what still blocks painting and the next step after each session.

The first delivery is a complete interface for new artwork. The second replaces
every remaining old painting workflow. Polish and extended testing follow both.
No conversion of old painting projects, backward compatibility work or changes
to the artist's existing files. Keep native save and reopen working throughout.

## A — Start making artwork

Work through A1–A4 together before returning to custom recipe internals.
Use one small UV-unwrapped model with two materials for the entire walkthrough.
Start with a fresh profile and Developer Extras off. Only fix gaps found in
existing controls. Reuse the native commands and shared panels.

| Order | Work | What the artist must be able to do |
| --- | --- | --- |
| A1 | First stroke and preview · 18.3p | From a new mesh, create or choose a material, find the painting workspace, choose resolution and start painting. Show missing UVs with a direct way to fix them. Select the first canvas and brush, enter paint mode and see the stroke immediately in 3D and 2D. Connect a standard new material for live preview without overwriting custom shader links. |
| A2 | One layer interface · 18.3p | Keep the layer list, active material, channel, mask and brush target clear and synchronized across the workspace, Properties, viewport and Image Editor. Add, rename, select, duplicate, group, reorder, hide, lock and delete layers. Adjust opacity, blend and clipping. Paint and erase a mask, switch back to color and undo or redo each edit. Respect pinned images. |
| A3 | Finish a material · 18.2aa and 18.3p | Paint color, roughness, metallic and height. Add fills, filters and a stock material. Switch materials and return to the correct canvas. Inspect channels, preview the composite, render and export textures from the same revision. Show actionable errors for unavailable targets and failed output. |
| A4 | Save and continue · 19.1t subset | Save a copy with hidden paint and a partly erased mask, quit and reopen in a fresh process. Compare pixels and layer settings, reveal the layer, paint again, undo, redo and export. Verify the previous save remains usable after a failed write. |

**First usable build.** Run the walkthrough through the actual interface, without
Python commands or an old painting panel. Fix any lost edits, wrong targets,
invisible strokes, crashes or dead ends before handing it over. Make the tested
local build available with a short start guide and known limitations. The artist
can use that build while the remaining workflows are replaced.

## B — Fully replace the old painting system for new projects

1. **Close alternate entry points (18.3p).** Inventory the previous controls
   against [Materials workflows](MATERIALS_PLAN.md). Track each action, its
   native equivalent and a check. Cover menus, search, shortcuts, texture sets,
   garment painting, shelf drops, workspace switching and scripting. Route each
   to the same native commands. Keep ordinary Blender image painting working.
2. **Finish multi-tile painting (18.3p).** Create consecutive and custom UDIMs,
   paint across tile and material boundaries, change active tiles, save, reopen
   and export. Replace the legacy UDIM button and batch setup paths.
3. **Complete assets and effects (18.2z, 18.2aa, 17.3aw).** Resume the pending
   detached recipe reader in material_legacy_import.py and material_smart.py.
   Verify it ships with the build. Insert independent smart materials and masks
   with undo. Test two instances, overrides, update, replace, reset, disconnect
   and offline reopen. Finish remaining Designer, mesh map, sculpt-driven mask,
   procedural and stylization controls. Check rebaking, merge, flatten, portable
   projects and batch exports without losing editable sources.
4. **Remove the legacy dependency (19.4, first portion).** Split 19.4 before
   implementation. Disable legacy evaluation in a test build, repeat A and the
   workflow inventory, and fix every remaining dependency. Remove superseded
   UI, generated per-layer shader construction, Python compositing and duplicate
   state. Keep shader output connections separate from editable painting data.
   Retain isolated reference fixtures only where useful.

**Replacement complete** means every inventoried new-project task works with the
old system unavailable. Hiding an old button alone does not count. Verify the
character walkthrough in Part I, including hidden masks, offline reopen and
editable UDIMs. Record remaining beta limitations separately from missing features.

## C — Polish, stress testing and release

- Refine spacing, icons, tooltips, shortcuts and responsiveness using feedback
  from real projects. Fix data loss or painting blockers immediately in any phase.
- Finish 19.1t. Exercise backups, autosave, failed writes, interrupted sessions,
  missing assets, long edits and recovery. Repeat the broad suite on the final
  build. The previous 158/158 run predates later changes.
- Profile and optimize measured bottlenecks under 19.2i. Repeat the 2K, 4K,
  sparse 8K and multi-channel benchmarks against the [baseline](materials/NATIVE_BASELINE.md).
  Run long tests in an agreed idle window.
- Keep actual device loss (17.6e) and physical pen-to-display timing open until
  appropriate equipment is available. Never reset the GPU driving the desktop.
  Record synthetic results separately. These checks do not block A or B.
- Finish 19.4 release verification, document recovery and rerun the full suite
  with legacy evaluation unavailable. No automatic push or production promotion.
  Start Part II sculpt layer hardening after the painting release gate.

Use disposable files and isolated profiles for checks. Run focused tests with
each change. Keep the artist's open session and working projects untouched.
