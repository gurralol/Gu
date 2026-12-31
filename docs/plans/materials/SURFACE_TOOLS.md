# Painting on the surface

Set up an editable stack in Material Properties. In the 3D Viewport or Image Editor open the sidebar with N and choose **Tool → Surface Tools**. The same settings follow the scene between editors. Use Material Preview to see the shaded result. Ctrl Z undoes a completed action.

## Polygon Fill

Choose a paint layer or its mask. The panel names the current target. Choose Face, Connected Element, UV Island, Material or Baked ID. As in [Painter's polygon fill](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/painting/paint-tools/polygon-fill), clicking applies paint directly. Click **Pick Region to Fill**, then click a visible face or UV island. Esc cancels. Ctrl click erases once.

**Add** reveals the region with the current strength. **Subtract** erases that fraction. **Replace** clears visible coverage in each affected set before adding the region. Connected Element crosses shared edges. UV Island also checks that the endpoints match in UV space. Hidden faces stop traversal. Stacked or mirrored UVs share their pixels, even if a face is hidden. In 2D the first visible overlapping triangle supplies the hit.

For ID fill, bake a Material ID or Object ID map first. The tool samples that exact pass index. **Across Texture Sets** uses the active coverage or mask of each affected material, at its own resolution. A locked target cancels the entire operation. For recorded layers use a separate mask or an unrecorded paint layer.

## Surface paths

Choose **Stitches** and set the mark width and center spacing in world units. Click **New Stitches**. Click to add points, drag a point to move it or Shift drag to pull its tangent handle. Backspace removes the last point. Enter builds a layer above the active layer. Esc discards the entire edit. The guide shows the control polygon. Smooth bends redistribute samples on the surface. Set Closed Loop for a uniform repeating count, or Taper to narrow both ends of an open path. Twist rotates each stitch around its local surface normal.

Select an existing path layer and choose **Load Settings** before trying different controls. **Apply Settings** renders the same anchors again, including after a mesh deformation. **Edit Points** lets you drag them first. As in [Painter's path tools](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/painting/path-tools/path), the points belong to the surface. Mesh indices and visible faces must remain valid. Apply topology-changing modifiers on a copy first. Use a separate mask for hand touchups. Regenerating a source replaces its coverage.

## Ribbon

Use **Ribbon** for continuous trim. Width Profile can stay constant, swell in the middle or pulse three times. Corners are rounded. Open ends can be Round, Flat or Square. Turn on Stripe Texture and set Spacing in scene units. Texture Phase advances the stripe by a fraction of one period. Closed loops round to a whole number of periods. Paths are saved independently on each generated layer.
