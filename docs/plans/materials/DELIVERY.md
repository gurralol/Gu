# Texture sets and delivery

In Material Painting open **Texture Sets** to choose material slots. The checkbox controls batch membership. Use the padlock to keep a projected stroke off an entire material. The layer padlock still applies after unlocking a set. Choose a resolution per empty material before **Set Up Checked Sets**. Projection uses each material's active layer. Each active set has its own output map overrides for Preview Export and delivery. A regular rectangular override is scaled to each tile, and a tiled override needs all the UDIMs in the set. Use Non-Color for data.

**Output → Output Template** stores the map list on this material. Use + to add a map. Double-click its name to edit. Checked maps are delivered. Pick a source for each RGBA component, including a constant, and use the double arrow to invert it. For user channels enter the identifier such as `user_wear`. **Copy Output Settings** in Texture Sets transfers a separate template to the checked sets on the same object. It keeps their resolutions and overrides.

The filename accepts `{object}`, `{set}`, `{map}` and `{udim}`. Keep `{udim}` when painting several tiles. Extensions follow the selected codec. Each set has one normal convention and an edge padding in output pixels. Padding extends RGB into unpainted neighbors and leaves alpha untouched. Paint coverage and material opacity are separate. The default color output multiplies them for transparency.

Choose linear data for scalar and packed outputs. sRGB applies the Rec. 709 transfer curve to RGB, leaving alpha linear. Premultiplied mode multiplies RGB before encoding. PNG8, PNG16 and uncompressed RGBA TGA clamp to the unit interval. The operator reports clipped files. Use linear 32-bit EXR for HDR emission and signed displacement. A biased height route represents relief −1 through +1 as 0 through 1.

**Export Paint Maps** retains the original quick export. Its Preview Export is a channel proof. A custom file's routes, inversion and packing are applied when exporting textures.
