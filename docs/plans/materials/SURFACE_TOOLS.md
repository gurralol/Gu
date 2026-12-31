# Painting on the surface

Set up an editable stack in Material Properties. In the 3D Viewport or Image Editor open the sidebar with N and choose **Tool → Surface Tools**. The same settings follow the scene between editors. Use Material Preview to see the shaded result. Ctrl Z undoes a completed action.

## Polygon Fill

Choose a paint layer or its mask. The panel names the current target. Choose Face, Connected Element, UV Island, Material or Baked ID. As in [Painter's polygon fill](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/painting/paint-tools/polygon-fill), clicking applies paint directly. Click **Pick Region to Fill**, then click a visible face or UV island. Esc cancels. Ctrl click erases once.

**Add** reveals the region with the current strength. **Subtract** erases that fraction. **Replace** clears visible coverage in each affected set before adding the region. Connected Element crosses shared edges. UV Island also checks that the endpoints match in UV space. Hidden faces stop traversal. Stacked or mirrored UVs share their pixels, even if a face is hidden. In 2D the first visible overlapping triangle supplies the hit.

For ID fill, bake a Material ID or Object ID map first. The tool samples that exact pass index. **Across Texture Sets** uses the active coverage or mask of each affected material, at its own resolution. A locked target cancels the entire operation. For recorded layers use a separate mask or an unrecorded paint layer.
