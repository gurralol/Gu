# Painting that follows the surface

The texture paint brush lies on the mesh, and the paint lands inside its circle. A round dab on a wall
that tilts away from the view stays round on the wall. Work on `gu`, build and test in
`~/Projects/build_gu_work`. One commit per step, and tick the step in the same commit.

Gustav approved this plan on 2027-01-02.

- [x] 1. **Paint on the surface.** Measure each dab on the mesh instead of on the screen, for all channels
      and mirrored painting. Average the direction of the surface under the brush around edges.
      Done when a dab on a wall tilted 70° is as round as one painted straight on.
- [ ] 2. **Lay the circle on the surface**, also during a stroke. Done when the edge of the paint matches
      the circle on flat, tilted and curved surfaces, and it stays smooth on a dense mesh.
- [ ] 3. **Space the dabs along the surface**, with flow, scatter and tapered ends. Done when a stroke
      running away from the camera has even dabs from start to end.
- [ ] 4. **Bring the other brushes along:** brush tips, stamps, decals, smear, blur, clone and recorded
      strokes. Done when a square stamp stays square on a tilted wall, and a recorded stroke matches
      the same stroke painted live.
- [ ] 5. **Add the Follow Surface switch and try it for real.** Update the artist guide and test in a real
      window. Done when the switch off gives exactly the old result, and painting feels as fast as before.

## Decisions

- On from the start, also in older files. The switch stores "paint from the view", so unset means on.
- Off the mesh, the brush is flat and paints from the view as before.
- Only visible surfaces are painted, and the Angle setting still fades out steep ones.
- Brush size still follows the zoom. It is measured at the depth of the point below the cursor.
- The Projection tool, stencils and repeating textures (Tiled) stay aimed from the view.
- Repeating surface textures from the material library can still stretch. That is a later step.

## Code

`mesh/paint_surface.cc` finds the surface below the cursor with a ray cast, without sculpt data. The
painter (`mesh/paint_image_proj.cc`) then measures pixels in the plane of that dab.
Test: `tests/python/sculpt_paint/materials/native_surface_brush.py`.
