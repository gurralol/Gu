# Native painting — finish the artist workflow first

**Next session starts at A1.** The current local Gu beta defaults to native
single-tile setup. This plan sets the order for the remaining work in
[Part I](NATIVE_LAYER_BACKENDS_PLAN.md). Use its numbered steps, tests and commit
rules. Split large steps before coding. Record what works in the installed local
build, what still blocks painting and the next step after each session.

**Phase A ships with only the native Gu painting backend.** Keep the core
workflow below. Temporarily omit controls for unfinished features and carry
every planned feature forward to Phase B. Old project conversion and backward
compatibility remain out of scope. Leave existing artwork untouched.

## A — Finish everyday painting and remove the old backend

Work through A1–A5 before starting the rest of the feature list.
Use one small UV-unwrapped model with two materials for the entire walkthrough.
Start with a fresh profile and Developer Extras off. Only fix gaps found in
existing controls. Reuse the native commands and shared panels.

| Order | Work | What the artist must be able to do |
| --- | --- | --- |
| A1 | First stroke and preview · 18.3p | From a new mesh, create or choose a material, find the painting workspace, choose resolution and start painting. Show missing UVs with a direct way to fix them. Select the first canvas and brush, enter paint mode and see the stroke immediately in 3D and 2D. Connect a standard new material for live preview without overwriting custom shader links. |
| A2 | One layer interface · 18.3p | Keep the layer list, active material, channel, mask and brush target clear and synchronized across the workspace, Properties, viewport and Image Editor. Add, rename, select, duplicate, group, reorder, hide, lock and delete layers. Adjust opacity, blend and clipping. Paint and erase a mask, switch back to color and undo or redo each edit. Respect pinned images. |
| A3 | Finish a material · 18.2aa and 18.3p | Paint color, roughness, metallic and height. Add fills, filters and a stock material. Switch materials and return to the correct canvas. Inspect channels, preview the composite, render and export textures from the same revision. Show actionable errors for unavailable targets and failed output. |
| A4 | Remove the old Gu painting backend · 19.4a–b | Every available painting action uses the native stack. No legacy setup, hidden fallback or old evaluator remains in the build. |
| A5 | Save and continue · 19.1t subset | Save a copy with hidden paint and a partly erased mask, quit and reopen in a fresh process. Compare pixels and layer settings, reveal the layer, paint again, undo, redo and export. Verify the previous save remains usable after a failed write. |

### A4 removal checklist

1. Trace menus, search, shortcuts, texture sets, garment painting, shelf drops,
   workspace switching and scripting. Route supported actions to native commands.
   Remove unsupported actions and registrations, including custom UDIM setup
   if it still needs the old backend. Do not silently create a single tile.
2. Remove the old stack implementation, generated per-layer shader construction,
   Python compositing, duplicate state and runtime imports. Keep ordinary Blender
   image painting and the native output adapter. Never discard saved native
   content just because a control is unavailable.
3. Check a clean install for startup errors and stale operators. Run A1–A3
   again in that build, then A5. Verify the active workflow needs no old modules.

**First usable build.** Complete A1–A5 through the interface with Developer Extras
off. Fix lost edits, wrong targets, invisible strokes, crashes and dead ends.
Provide the local build, a short start guide and a list of deferred features.
For each planned feature omitted in A, record its original plan step and the
Phase B task that will deliver it. This keeps the first build usable while
the rest of the work proceeds.

## B — Complete every planned painting feature

The full feature scope comes from [Painting](PAINTING_PLAN.md) sections 1–13,
[Materials](MATERIALS_PLAN.md) and [Native layer backends](NATIVE_LAYER_BACKENDS_PLAN.md)
Part I. Artist feedback can change the order. Every planned painting feature
must work natively by the end of B. Keep the old backend removed.

1. **B1 — Reconcile the original plans.** Check each feature against the
   installed Phase A build, including previously completed steps that depended
   on the old backend. For each, record the native entry point and passing
   check or open a numbered implementation task. Include all A4 omissions.
   The groups below organize the work without limiting its scope.
2. **B2 — Painting and texture sets.** Finish brush controls, dynamics, mixing,
   previews, multichannel painting, masks, layers, projection and reprojection.
   Complete consecutive and custom UDIMs, cross-tile strokes, multi-material
   editing and batch setup. Verify 2D and 3D workflows and shortcuts (18.3p).
3. **B3 — Materials and libraries.** Finish custom smart materials and masks,
   asset creation, shelf and browser workflows, independent instances, local
   overrides, update, replace, reset, disconnect and offline reopen (18.2z,
   18.2aa). Keep recipe handling independent of old project conversion.
4. **B4 — Procedural authoring.** Complete Designer, mesh maps, generators,
   filters, anchors, surface patterns, sculpt-driven masks and stylization.
   Verify editing, deformation, regeneration and rebaking (17.3aw).
5. **B5 — Integration and delivery.** Finish every remaining UI and scripting
   entry point, preview, inspection, merge, flatten, baking, rendering, export,
   portable project and delivery workflow (18.2aa, 18.3p). Check that output
   matches the saved revision and editable sources survive reopening.

**Phase B is complete** when every feature in B1 has a working native path and
a passing functional check, with no deferred features left. Run the full Part I
character walkthrough across materials and UDIMs, including offline reopen,
hidden masks, undo, rendering and export. Resolve any missing functionality
before moving to C.

## C — Polish and optimization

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
- Finish 19.4c release verification, document recovery and rerun the full suite
  with legacy evaluation unavailable. No automatic push or production promotion.
  Start Part II sculpt layer hardening after the painting release gate.

Use disposable files and isolated profiles for checks. Run focused tests with
each change. Keep the artist's open session and working projects untouched.
