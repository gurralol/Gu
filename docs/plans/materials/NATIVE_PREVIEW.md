# Native texture paint in Gu (Beta)

**Start a new project in the local Gu beta.** Use one UV tile per material.
Keep an untouched master and its external files. Saving a native project in an
older build can lose the layers. This build has no legacy layer backend or
project converter.

## First project

1. In Object Mode, select a mesh. Choose a material in Material Properties.
   Expand **Material Painting**, choose a resolution and click **Start Painting
   (Beta)**. If the mesh has no UVs, use **Create Paint UVs** first. You can
   also right-click a workspace tab, open **Material Paint Workspace** and
   choose **New Paint Material** on a mesh without an assigned material.
2. Paint in the 3D view or the Image Editor. The panel shows which material,
   layer and channel receive strokes. Standard new materials get live preview
   automatically. Custom shader wiring stays intact until you choose **Live**.
   Match the paint UV and render UV. Unpin the Image Editor to follow selection.
3. Choose **Paint** for a new paint layer or **Fill** for a uniform layer.
   Use the pencil to rename, arrows to reorder, folder to move to a group,
   duplicate to copy and trash to delete. Select a group before adding children.
   Click **+ Mask**, then Ctrl-drag with a Draw brush to hide parts of the
   layer. Draw to reveal them. Click **Color** to return to the paint canvas.
   The plus beside a channel adds an editable canvas. The checkbox enables
   its contribution. Use **Inspect Channel** to create a preview image.
4. On a material with a single Principled shader, use **Live** for incremental
   color, roughness and metallic updates while brushing or editing layers.
   Unlock a height channel before connecting to include signed height. A Bump
   node applies the painted height over your existing normal input. Click
   **Live** again if you unlock height after the first connection. Use
   **Publish** for a fixed snapshot. **Disconnect** restores the original links
   on an intact adapter. Edited or shared output images suspend live refresh.
   For unlinked color, roughness or metallic inputs, disconnect preserves edits
   to either the original socket or the Paint Coverage base. If both changed
   differently, set them to the same desired value before disconnecting.
   Older connections may also require matching the values manually.
   Check the output after scripting direct pixel edits or changing dependencies.
   For animated shader inputs, connect an animated source node before publishing.
   Direct animation on an unlinked input blocks publication. Move any animation
   you added to paint output nodes before disconnecting. Live paint follows keyframed
   channel values on main-thread frame changes. Background Cycles and EEVEE
   sequences are covered. Check threaded interactive rendering separately.
   Shared materials and collection instances sample the render UV of each
   mesh. Check that the painting UV and render UV match before painting.
   A new Publish replaces the connected output images. Live edits refresh
   those images in place.
5. **Merge to Copy** and **Flatten to Copy** create separate materials. Assign
   the result explicitly to inspect it. Merge keeps hidden copies of the sources.
   Flatten keeps the baked canvases. Both support standard channels and sparse
   tiles with available sources. Check the original before discarding any copy.

6. Save a numbered .blend in a new location. Close and reopen it in this
   build. Reveal a hidden layer and check the mask before doing a long session.
   Undo history starts over on reopen. **Export EXR** writes color, roughness,
   metallic, height and normal maps to a new directory. Keep the .blend for
   editable layers. **Save Material Asset** writes a separate packed revision.

## Beta limits and recovery

- Use local meshes and materials. Group or layer deletion requires unlocked
  layers, no incoming anchors and no animated paint channels on the material.
- Custom UDIM setup, the full shelf and Designer, sculpt-to-paint transfer,
  advanced brush paths, packaging and template exports are pending in
  [Phase B](../PAINTING_RESUME.md). Weathered Painted Steel and EXR export
  are available now. Painting in a standard Blender image remains available.
- Keep versioned backups. If saving fails, keep Gu open. Check available disk
  space, destination permissions and **Check Stored Paint Sources** diagnostics. Restore
  missing images, save to a fresh path and verify that copy before closing.
  If recovery is needed, copy the .blend1 backup to a new .blend before opening.
- Extended stress tests, performance work, hardware timing and real device loss
  remain open. No old project migration is required or supported.
