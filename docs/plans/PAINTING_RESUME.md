# Native painting — finish the artist workflow first

**Phase A complete in the local Gu beta. Next session starts at B1.**
See the [artist guide](materials/NATIVE_PREVIEW.md) and [implementation checks](NATIVE_LAYER_BACKENDS_PLAN.md).
Use the numbered steps and commit rules in Part I. Keep Phase A usable through
the remaining work. No legacy fallback, old project conversion or changes to
the artist's existing files.

## A — Finish everyday painting and remove the old backend

A1–A5 passed with factory settings and Developer Extras off. The local
build uses native painting exclusively. Existing Gu layer projects from the
old system are unsupported.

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

### Handoff to Phase B

The [source inventory and historical test registrations](../../tools/painting/phase_b/README.md)
are outside the runtime. These are required work for B1. The original source
at 76f46a16d5a provides the workflow reference. Do not copy the old evaluator
back into Gu.

| Deferred in A | Original steps | Restore in |
| --- | --- | --- |
| Custom UDIM creation and tile selection, full texture set operations, projection controls, recorded paths, stamps, clones and editing tools | 16, 18.3p | B2 |
| Shelf, library, catalog, browser, custom recipes, smart masks, asset updates and remote workflows | 18.2z, 18.2aa | B3 |
| Designer editing, complex mesh baking, sculpt transfer and simultaneous coverage, pattern controls, remaining procedural and style tools | 17.3aw, 18.2aa | B4 |
| Delivery templates, batch exports, portable packaging, advanced inspection, history, scripting and other integrations | 18.2aa, 18.3p | B5 |

The 54 active checks cover Phase A. The 92 previous registrations include
historical migration cases and tests that require removed APIs. Review each
during B1 and restore functional coverage for each planned native workflow.
The complete suite, endurance runs and hardware checks remain Phase C work.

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
