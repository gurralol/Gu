# BlendPhys garment creation

**Complete** — All four phases and 20 steps accepted.

Build garments from flat patterns, sew them together and drape them on a character.
Start with the existing Tools editor, mesh editing tools and Cloth solver. Keep
the default workspaces and the BlendPhys name.

## Review process

Preview each step before implementation. Test it on a small example, show the
result and stop for review. Check off the step once accepted. Keep editable
patterns separate from simulation results so a fit can be revised.

## Phase 1 — Basic garment construction

- [x] **1.1 Garment Setup in Tools** — Add a scene-owned Garment Setup entry
  alongside Character Setup. Give each garment a name, character reference
  and fabric preset. Reuse the stack's collapse, duplicate, move and remove
  controls. Show empty pattern and seam counts without inactive action buttons.
- [x] **1.2 Flat patterns** — Create, name and edit flat fabric panels. Start
  with two rectangles, then shape a front and back with openings for the
  neck and arms. Use existing mesh tools for this first pass.
- [x] **1.3 Sewing** — Pair two boundary edges or edge runs, preview stitch
  direction, reverse it and remove a seam. Start with matching point counts.
  Flag incompatible selections before creating stitches.
- [x] **1.4 Arrangement** — Position and orient the panels around the
  character. Check front and back placement and preserve the flat patterns.
- [x] **1.5 Sewing and draping** — Generate Cloth input from the panels and
  seams using the existing loose-edge sewing controls. Test closing seams,
  collision against the character, settling and resetting the drape.

**Milestone** — Make a sleeveless shirt from two panels. Sew the shoulders
and sides, leave the neck, armholes and hem open, then drape it on a character.

### Step 1.1 — Accepted

Open **Tools → Add Tool → Garment Setup**. Each garment has its own entry.
The example shows two garments using the same character.

```text
Tools    Scene                            + Add Tool
▸ Character Setup   [ Mira                 ] [⌄] [×]
▼ Garment Setup     [ Shirt                ] [⌄] [×]
        Character   [ Mira                      ▾ ]
           Fabric   [ Cotton                    ▾ ]

        Patterns      0             Seams      0
▸ Garment Setup     [ Trousers             ] [⌄] [×]
```

Allow a garment to be named and saved before a character is available.
Resolve the character by a stable reference so renaming or reordering tools
keeps the assignment. If it is removed, show an unassigned field and preserve
the garment. Selecting a fabric stores a choice for the later Cloth setup.

**Review** — Create Shirt and Trousers for Mira. Change one fabric, duplicate
and reorder entries, rename Mira and reopen the file. Verify that each garment
keeps its settings. Remove one setup and check that other setups and scene
objects remain intact. Step 1.1 creates no meshes, modifiers or simulations.

**Verification** — Tested the Add Tool menu, character assignment and fabric
selection in the editor. The Tools regression covers independent garments,
legacy characters, duplication, reordering, renaming, save and reload, and
removal. Tools, module loading and character generation tests passed.

### Steps 1.2–1.5 — Accepted

In **Tools → Garment Setup**, set the character and fabric. Use **Add Rectangle**
twice, or **Sleeveless Shirt** for two shaped panels with four paired seams.
New Pattern Dimensions affects newly created panels. Edit in local XZ.
Changes to topology require re-pairing the affected seams.

Use **Select Seam Edges** and select one open boundary run per panel with
the same number of edges. Choose **Sew Selected Edges** and check the orange
lines with viewport overlays and Show Stitches enabled. Reverse or remove
individual seams as needed.

Choose **Arrange on Character**, check the front and back and adjust placement
in Object Mode. **Simulate Garment** builds a separate Cloth mesh and a hidden
collision form from the character at the physics start frame. This fitting
uses a static pose. **Return to Patterns** discards the fitting and preserves
the source panels and seams.

**Verification** — Tested manual pairing, mismatched counts, reversing,
removal, duplication, topology changes, saving, reopening and resetting.
The cotton sample closed 42 stitches along both sides and shoulders and
remained on the form through frame 40. Tools, Cloth and module loading passed.

## Phase 2 — Pattern design

- [x] **2.1 2D Pattern Editor** — Edit flat pieces in a dedicated view and
  keep selection synchronized with the 3D garment.
- [x] **2.2 Curved edges** — Shape necklines, armholes and sleeves with
  Bézier handles. Preserve seams as curves change.
- [x] **2.3 Measurements** — Set precise dimensions and compare the lengths
  of paired seams in scene units.
- [x] **2.4 Mirrored and linked patterns** — Edit paired pieces together and
  allow a piece to become independent.
- [x] **2.5 Internal cuts, darts and folds** — Add shaping inside a pattern
  and check the effect on fit after draping.

**Milestone** — Fit a shirt with curved armholes, matched sleeves and darts.

### Steps 2.1–2.5 — Accepted

Choose **Pattern Editor** in the editor selector of a second area next
to the 3D Viewport. In **Tools → Garment Setup**, choose **Short Sleeve
Shirt** for the four-piece example. No workspace changes are required.

- **Edit** selects the same mesh in both views. Drag a blue boundary point
  or an orange Bézier handle. Scroll to zoom, middle-drag to pan and use
  Home to frame all pieces.
- **Curve** fits a cubic between two boundary points along the shorter
  edge path. It preserves vertex indices and existing seam assignments.
- **Measure** compares each pair of sewn runs. Use **Piece → Dimensions**
  to set width and height in scene units.
- **Piece → Mirror Linked** reflects a shared mesh. Use **Make Independent**
  before editing one side alone. The shirt sleeves start linked.
- Drag **Cut**, **Dart** or **Fold** along internal mesh edges. Darts need a
  straight quad strip. Fold depth is signed. Remove guides in **Piece**.
  Cutting, pinching and folding affect the drape copy, keeping the flat
  source intact. A released curve keeps its current shape.
- Arrange on a character with arms extended along X and simulate. The
  sleeve panels wrap around the arm axes when the fitting is generated.
  Click a piece in the Pattern Editor to inspect its outline in the 3D
  Viewport with overlays on. Return to Patterns to edit and refit.

**Verification** — Rebuilt BlendPhys and tested panel selection, handle
dragging, cutting, folding, measurements and fitted sleeve highlighting in
the editor. All ten seam lengths matched their partners in the example.
The largest sewing gap was 0.7 mm at frames 25 and 40. Reopened both shirt
examples and repeated the fitting with an internal cut and fold. The Tools,
module loading and Cloth regression suites passed.

## Phase 3 — Fabric and sewing

- [x] **3.1 Fabric presets** — Expand fabric choices and compare drape,
  stretch and bending on the same pattern.
- [x] **3.2 Seam types and allowances** — Distinguish stitching lines from
  cut edges and support adjustable seam allowances.
- [x] **3.3 Elastic and gathering** — Gather unequal lengths and test an
  elastic waistband.
- [x] **3.4 Fasteners** — Add buttons, zippers and other closures. Test
  opening and closing a garment.
- [x] **3.5 Clothing layers** — Control garment order and check collisions
  between a shirt and a jacket during movement.

**Milestone** — Dress a character in trousers, a shirt and a jacket with
working closures and stable layering.

### Steps 3.1–3.5 — Accepted

- **Fabric Settings** adjusts weight, stretch resistance and bend resistance.
  Linen, jersey, wool and canvas use relative changes to Cotton or Denim.
  These are starting points for fitting, not measured textile samples.
- **Seams** expands each run to choose plain or double stitching, extra
  allowance and a closure. Red indicates the cut edge and gold the stitch
  line in the Pattern Editor. Double stitching needs a straight quad strip.
- **Elastic & Gathering** sets contraction and band width on each panel.
  Trousers include an optional waist pin. Enable Gather Unequal Runs before
  sewing to distribute unmatched points along the shorter run.
- **Fasteners** sets zipper travel or the spacing of buttons and snaps.
  Open, Half and Close change the simulated attachment points and replay
  the fitting. Hardware indicators are viewport overlays.
- In **Clothing Layers**, include garments assigned to the same character,
  set the layer order, arrange each garment, then choose **Simulate Outfit**.
  The shared group uses the largest drape frame count. Reset Entire Outfit
  discards all fits in that group. Round Torso Panels helps separate layers
  before sewing.

**Verification** — Compared the four new fabrics to cotton on the same shirt.
Tested gathering, extra allowance, double stitching and repeated closure
changes. Reopened the three-garment sample, played through frame 40 with a
3.5 cm lateral movement, then saved and reloaded the fit, closed the jacket
and reset all three layers. Tools, Cloth and module loading passed.

**Limits** — The outfit form follows object transforms. Deforming characters
remain in Phase 4.5. Contact and seam gaps depend on pattern size, clearance,
resolution and sewing force. Watch for clipping near tight seams.

## Phase 4 — Finishing and integration

- [x] **4.1 Pattern UVs** — Generate UVs from flat patterns and check that a
  printed design stays aligned after draping.
- [x] **4.2 Thickness and hems** — Add finished edges and fabric thickness
  while preserving the editable simulation mesh.
- [x] **4.3 Visible stitching** — Generate adjustable stitch detail along seams.
- [x] **4.4 Material Painting** — Paint and export garment materials using
  the existing layer, mask and output controls.
- [x] **4.5 Animation and physics** — Test an animated character with cloth,
  soft tissue and hair. Check contact, repeatable playback and cache behavior.
  Evaluate two-way effects such as waistband compression separately.

**Milestone** — Animate a dressed character with painted, finished garments
and verify that a pattern adjustment can be carried through to the final result.

### Steps 4.1–4.5 — Accepted

- **Pattern UVs** assigns each flat piece a padded area of the Pattern UV map.
  Keep Pattern UVs retains placement through refits when piece order, count
  and topology stay the same. Check the print again after recutting a piece.
- **Finishing** adds thickness, rolled edges and visible seam stitches after
  Cloth. Update Finish changes these details without rebuilding the pattern.
  Stitch count uses the resting seam length. Trim has a separate material.
- **Material Painting** opens the existing layer, mask and output controls.
  Use Material Preview to see the composite. Finish Painting returns to the
  garment controls. The fabric material stays with Garment Setup after reset.
- **Simulation** can follow the evaluated skin and include Strand guides from
  the default group. A shared fit uses one collider and cache. Free the outfit
  bake before changing closures. To reset a baked outfit, also free the default
  group bake under Scene Properties → Physics Groups so members can return.

**Verification** — Widened a front panel by 3% and refitted the three garments.
The UVs matched exactly. Reopened the painted sample with four layers, a mask
and both bakes intact. Exported five PNG maps. Sequential replays matched at
frames 17, 21, 30 and 40. The jacket kept 15,862 evaluated vertices. Checked
body contact at frames 17, 30 and 40. A shirt vertex reached about 0.28 mm
inside the body at frame 17. No sampled jacket or trouser vertex was inside.
These vertex checks do not rule out face intersections.

**Limits** — The fitting surface follows the animated soft body one way.
At frame 17 the body matched a separate simulation without clothing. The
waistband pins follow object transforms. Two-way compression would require
solver work. Hems and stitches are visual details outside the contact solve.
