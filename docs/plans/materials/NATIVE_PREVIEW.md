# Native texture paint in Gu (Beta)

**Start a new project in the local Gu beta.** A material can use
one or several UV tiles.
Keep an untouched master and its external files. Saving a native project in an
older build can lose the layers. This build has no legacy layer backend or
project converter.

## First project

1. In any workspace, select a mesh and choose a material in Material Properties.
   In **Material Painting**, set the resolution and click **Start Painting**.
   The workspace and editors stay as they are. If the mesh has no UVs, use
   **Create Paint UVs** first. Solid and wireframe 3D views switch to Material
   Preview so the paint is visible.
   Leave **UV Tiles** empty to use every UDIM tile of the material's UVs, or
   type the ones you want, such as `1001, 1003`. UVs that cross tile borders
   start with 1001. Faces on a tile you left out show pink, and brushes skip
   them. To add tiles later, click the plus beside the resolution below the
   layers. Your paint stays as it is, and undo removes the new tiles.
   An object with several materials also has **Start All Materials**. The material
   list at the top then shows the size of each one, any problem, and a padlock.
   Close the padlock to protect all paint and layers of that material. A brush
   stroke can cross materials, and skips the locked ones.
2. Paint in the 3D view. **Brush Paints On** decides what a stroke changes:
   Color, Roughness, Metallic, Height or the Mask. A plus means the canvas is
   created when you click it. Value channels show a slider. The brush color
   returns when you go back to Color. To paint in 2D, open an Image Editor in
   Paint mode. It follows the selected canvas unless its image is pinned.
   Switch on **Paint Several Channels** to paint color, roughness, metallic and
   height with one stroke. Tick the channels and set their values, or pick one of
   the six **Material Presets**. Presets leave Height as it was, so tick it to
   paint relief. Missing canvases are added with the first stroke, and one undo
   takes the stroke out of every channel. **Record Strokes** works on one channel
   at a time, and is off while this is on.
   Open **Strokes and Paths** under the layer and switch on **Record Strokes** to
   keep each brush stroke editable. The list shows strokes, fills and paths with
   the newest first. The eye hides one, the percentage changes its strength, and
   its size for strokes made in the Image Editor, and the cross deletes it. The
   curve button shows the points of a ribbon, decal or projection, so that you
   can aim it again. Undo works for all of it. Strokes painted without recording
   cannot be changed this way, and brushing by hand on a canvas with recorded
   strokes stops further edits to them.
   The brush lies on the surface, like the sculpt brushes. The circle tilts with
   the mesh, and strokes, tips and stamps keep their shape where the surface turns
   away from you. Off the mesh the circle is flat. To paint straight from the view
   instead, switch off **Follow Surface** under **Shape** in the header. Stencils,
   Tiled textures and the **Projection** tool are always aimed from the view.
   **Limit Brush To**, below the channels, keeps the brush on one part of the
   shape: edges, crevices, open or sheltered areas, surfaces that face up or
   down, the upper part, or wherever an image is bright. Stripes show what the
   brush will skip, and the eye hides them. Drag **Start** and **Full** to cover
   more or less, and use the arrows to swap the two sides. Each material has its
   own limit. Click the refresh button after changing the mesh.
   The **Mask** brush protects areas by hand. Click **Create Stencil**, then draw
   to protect and Ctrl-drag to release. It covers the first UV tile only. For the
   **Clone** brush, Ctrl-click the source first.
   **Right-click** in the 3D view or Image Editor for the palette. Click one of
   the 12 favorite brushes, or the large preview for all brushes. The star adds
   the current brush to the favorites or takes it out. Below are the color
   wheel, the colors of your latest strokes and your saved colors. The plus saves
   the brush color, and both color rows are stored in the file. On Roughness, Metallic
   and Height the palette shows a value instead of colors.
3. Use the plus beside the layer list for a paint layer, fill, group, pattern,
   stylization or stock material. With a group selected, new paint and fill
   layers go inside. Drag a row to reorder it. Drop it on the middle of a group
   to move it inside, or on the empty rows to move it to the bottom. The text by
   the pointer says where it will land, or why it can't go there. The arrows and
   **Move to Group** in the small menu do the same without dragging. That menu
   also opens with a right-click and can duplicate, lock, clip, merge or flatten.
   Click the triangle to collapse a group. This is saved with the file. A dot
   marks a collapsed group that holds the selected layer, and the brush keeps
   painting on that layer. Double-click a name to rename it.
   Shift-click selects a range and Ctrl-click adds one layer. Drag, the arrows,
   the minus and the menu below it then change all of them. That menu also
   duplicates layers and whole groups, puts the selection in a new group and
   isolates it, which hides everything else until **Show All Layers**. Small
   pictures show what is painted on each layer.
   Fill layers have checkboxes and values for each channel. They cannot be
   brushed directly. Use **Add Mask**, then draw to reveal and Ctrl-drag to
   hide. Brushing a fill in 3D offers the same choice.
   **Smart Material** in the same menu adds a group of editable layers: brass,
   leather, stone, pottery, wood or weathered steel. **Smart Mask** in the plus
   beside Effects limits the selected layer to edges, cavities, upward faces,
   scratches and more, 18 in all. Both read the shape of the mesh. The maps
   are made the first time, for all UV tiles, and reused until the mesh changes.
   Adding tiles makes them again. Maps you bound by hand need binding again.
   **Image** in the plus beside the layer list adds a layer from an image file
   or from an image already in the file. The image button beside a channel of a
   fill layer uses an image for that channel, and **Image Mask** in the plus
   beside Effects shows the layer where the image is bright. An image with
   transparency masks by its transparency. Gu keeps its own copy, so you can
   move or delete the original. Open **Color · Image** under Effects to place
   it: **UV** follows the UV map, **From Above** projects it straight down and
   **Box** projects it from all sides without visible seams. Repeat, size,
   position and rotation are below. Click the image name to swap the image and
   keep the placement. Normal maps cannot be used this way yet.
4. Standard Principled materials show the paint automatically. For a custom
   shader, choose **Show on Model**. The **More** menu holds
   **Channel to Image**, which writes one channel into a new image, Save Material Asset, Bind Mesh Map, **Reconnect Live Preview**, **Use Fixed
   Snapshot** and **Disconnect from Shader**. Adding or enabling height
   reconnects automatically.
   Disconnect restores the original links on an intact adapter. Edited or
   shared output images suspend live refresh. If an unlinked input was changed
   both on the shader and on Paint Coverage, match the values first.
   Animated inputs need an animated source node before connecting.
   Match the paint UV and render UV.
5. The toolbar in Texture Paint has tools that paint on the surface. Settings are
   in the header. **Polygon Fill** fills the clicked face, connected element, UV
   island, material or baked ID color. Ctrl-click erases. Baked ID needs an ID map
   from **Mesh Maps > Maps > Color by Material** or **Color by Part**. **Ribbon**, **Stitches** and **Trails** follow
   points that you click. **Decal** wraps an image over the surface and
   **Projection** paints an image or stencil from the view. **Material Stamp**
   adds bolts, scars, seams and panels to every channel, and **Aligned Clone**
   copies all channels from one place to another. Press Enter to apply or Esc
   to cancel. Each mark gets its own layer. Select it and click the curve button
   in the panel to move the points again. Editing a stamp or clone makes a new layer and
   hides the previous one. Hide modifiers that change the topology, such as
   Subdivision, while using these tools.
   To paint on the flat image, switch any editor to an Image Editor while you
   paint. It shows the current layer, ready for the brush.
   **Patterns** in the header puts scales, skin, bark and other patterns on the
   brush. Click one to use it, and **Clear Pattern** to go back.
   **Mesh Maps** at the bottom of Material Painting measures the shape, so that
   masks can follow edges, crevices and shade. Choose where the detail comes from
   and click **Bake Mesh Maps**:
   - **This Mesh:** the mesh as it is shown.
   - **Sculpted Detail:** the finest Multires level. Lower **Level Viewport** in
     the modifier first. The bake brings back what the lower level hides.
   - **High-Poly Object** or **Collection:** other meshes in the same place. They
     can be hidden. **Match by Name** pairs names such as `arm_low` and `arm_high`.

   Fine detail becomes the locked layer **Baked Detail**. You can keep working
   while Gu bakes. Progress and a stop button are at the bottom of the window.
   Masks that already follow the mesh, and **Limit Brush To**, use the new maps.
   The header says **Out of Date** after the mesh or an option changed. Modifiers
   count too, but not the objects or textures that a modifier uses. If some of the
   surface finds no detail, turn on **Set Reach** under **Options**, or use an
   inflated copy of the mesh as the **Cage**. Collection instances are not read.
   **Show**, at the top of Material Painting, changes what you see on the model
   while you paint. It never changes the material, the file's textures or a
   render. Pick one channel, such as **Roughness**, to see it without light.
   Small dark checks mean that nothing is painted there. Mid gray is flat in
   Height. **Highlight Layer** tints the area of the selected layer red, and
   **Layer Mask** shows it in black and white, without the layer's opacity.
   **UV Checker** shows stretched UVs, and each baked mesh map can be shown too.
   Click the cross to return to the material. Viewport overlays must be on. The
   sun button beside it lights the model with a soft gray studio instead of the
   lights of your scene. Click it again for the light you had before.
   **Change Resolution:** click the size under the layers, such as 2048 × 2048 px,
   and choose a new one. Larger paint does not get sharper, but new strokes do.
   **Transfer Paint** in the **More** menu moves the paint to another UV map of
   the same mesh, or copies it to another mesh in the same place, such as a
   retopology. Select that mesh too and it is filled in for you. For a new UV map,
   add one under Data and unwrap it first. Gu tells you when parts found no paint,
   and **Limit Brush To** can then keep the brush on those parts. Both commands
   work on a copy. The original material stays in the file under a longer name.
   Recorded strokes stay editable when the size changes, except for a few that
   were made in fixed pixels. After a transfer they become normal paint.
6. **Merge Visible to New Material** and **Flatten to New Material** create separate materials. Assign
   the result explicitly to inspect it. Merge keeps hidden copies of the sources.
   Flatten keeps the baked canvases. Both support standard channels and sparse
   tiles with available sources. Check the original before discarding any copy.

7. Save a numbered .blend in a new location. Close and reopen it in this
   build. Reveal a hidden layer and check the mask before doing a long session.
   Undo history starts over on reopen. Keep the .blend for editable layers.
   **Save Material Asset** writes a separate packed revision.
8. Open **Export Textures** to use the paint in another program. Choose the
   program under **For**, and a folder. The list shows the files you will get,
   and a note names painted channels that the preset leaves out. Press
   **Export**, or Esc to stop. Files with the same names are only replaced
   when you tick **Replace Existing Files**, and only once all new files are
   ready. Materials with textures or nodes below the paint need
   **Fill Unpainted Areas** turned off. **Export Raw Channels** in the **More**
   menu writes every channel as EXR to a new folder.
9. Open **Material Library** and press **Add Materials** to add packs of
   ready-made materials. Choose a folder that contains packs, or ZIP files. They
   are copied into Gu, so the originals can move. **Check Files** finds missing
   or changed files, and **Repair** copies a damaged pack again. Removing a pack
   keeps its files on disk for older projects.
10. Press **Browse Materials**, or **+** and **From Library** beside the layers.
    Search, or choose a category on the left. Click a picture to use it. Clicking
    another material swaps the one you just tried, and dragging it onto the model
    always adds a new layer. **Repeat** and **Box** under the layer change the
    size and placement of all its images. Stamps and decals go on the current
    brush: click and drag on the model to place one. Lights only change the
    viewport. The star keeps an item under **Favorites**.
11. To reuse your own work, select a layer or group and press **Save … for
    Reuse** in the Material Library section. It gets a picture of your model and
    appears under My Library, ready for any other model. Masks and mesh maps are
    made again for that model. What you painted by hand is only saved when you
    turn on **Include Painting**, because it follows the UV map. **Layer Options**
    also has **Save Mask to My Library** for a layer with masks.
12. A group that came from the library stays fully editable. Save it again with
    **Replace** to make a new version. Other models then show **Update from
    Library**, which keeps the changes you made there. **Reset to Library** drops
    those changes and keeps the painting. To move My Library to another computer,
    open **Packs**, press the export button beside it, and add the ZIP file there
    with **Add Materials**.
13. For a painted look, press **+** beside the layers and open **Painting
    Style**: Gouache, Bristle Oil, Cel Shading, Pastel, Blue Ink or Parchment.
    It is a layer that changes how everything below looks. Your paint stays as
    it is. Pick another style at the top of its settings, or use Opacity or a
    mask to limit it. **Convert to Paint** makes it a normal layer to paint on.
14. **Export Textures** can write several materials in one go. Set **Export** to
    **Selected Objects** or **All Materials**; they all use the settings shown.
    **For: Custom** lets you choose the files and what goes in red, green, blue
    and alpha. The button beside it saves the settings for other projects, and
    **New Folder Each Time** keeps earlier exports in v001, v002 and so on.
15. **File > Save Copy for Another Computer** saves a copy with its images,
    fonts, sounds and linked files inside. Your project stays as it is. Movies
    and simulation caches cannot go inside; they are listed after saving.

## Beta limits and recovery

- Use local meshes and materials. Group or layer deletion requires unlocked
  layers, no incoming anchors and no animated paint channels on the material.
- Designer, sculpt-to-paint transfer, online libraries and baking the finished
  look into a texture are still open in [the plan](../PAINTING_RESUME.md).
  216 items of the material packs need Designer and stay hidden until then.
- Keep versioned backups. If saving fails, keep Gu open. Check available disk
  space, destination permissions and **Check Stored Paint Sources** diagnostics. Restore
  missing images, save to a fresh path and verify that copy before closing.
  If recovery is needed, copy the .blend1 backup to a new .blend before opening.
- Extended stress tests, performance work, hardware timing and real device loss
  remain open. No old project migration is required or supported.
