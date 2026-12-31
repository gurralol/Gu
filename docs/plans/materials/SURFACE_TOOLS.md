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

## Decal

Select a single source image with alpha. Choose the material channels to affect. **Base Color** uses the image RGB. Set roughness, metallic and signed height values on the resulting paint layer. **New Decal** starts placement. Click the center. A second handle can set the right edge, overriding Width. Scale and Rotation adjust either placement. The blue outline in the viewport is the local projection plane. Enter commits. Use **Load Settings** and **Edit Points** to reposition it.

**Depth** limits distance from the local plane on either side. **Facing Limit** rejects faces whose normals point away from the decal. Keep it below 90° for thin objects. **Wrap over Curves** approximates the arc along bends using face normals. It works best on smoothly tessellated surfaces. It does not unwrap folds or perform an occlusion bake. A single placement can cross UV tiles in the active set. Pack the source image before sharing an editable file.

## Project an image or stencil

Choose **Projection** in the 3D View, select an image and set Scale, Rotation and flips. Overlay Opacity controls the reference while placing. Opacity controls the painted layer. Drag the reference to move it. Lock View suppresses zoom and orbit. Esc exits with the previous view and paint intact. Enter uses the view projection to place color through the source alpha. Only forward-facing, unoccluded texels of the visible active set receive paint. Other objects do not block this projector.

**Use as Stencil** projects linear luminance through the same alpha and uses the layer's color. Apply Settings reuses the saved projection. Edit Points starts a fresh placement from the current view.
