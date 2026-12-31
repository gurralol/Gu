# Material Designer source nodes

Search by the displayed node name in Add. Link scalar, height and mask fields directly. Color sockets use linear RGB with a separate alpha channel. Image coordinates start at the lower left. Every source samples pixel centers.

## Sources and Math

**Constant** supplies a number. **Uniform Color** supplies linear RGB and alpha. **Image** reads the node image. **Source Image** reads the current filter input. **Mesh Map** outputs the supplied bake as Color and exposes its first channel as Value. A missing image or bake reports the missing input at evaluation.

**UV** returns (u, v, 0). **Coordinates** offers pixel units, centered UV and physical coordinates in meters measured from the lower left. Physical width is the graph size. Height follows the pixel aspect ratio.

**Math** computes a binary operation or a function of A only. Choose a nonzero B for division and modulo. **Vector Math** returns both the vector result and its length. Normalize retains the original length and leaves zero vectors at zero. Dot returns the scalar product. **Remap** accepts reversed endpoints. **Clamp** bounds the range. **Compare** makes a mask. Equal and Not Equal show a tolerance for small differences. **Switch** selects between two numeric inputs.

Try the Math example. Centered coordinates feed Vector Math in Length mode. Remap sends the center to white and radius 0.5 outward to black.

## Shapes

Choose a rectangle, ellipse, regular polygon, star or capsule on **Shape**. Width and Height are fractions of the canvas. Center X and Y range from 0 to 1. Radius rounds rectangle corners. Sides sets polygon edges or star tips. Inner adjusts how far the gaps between tips reach into a star. Switching shapes retains values for hidden controls. Rotation is counterclockwise in degrees. Feather is the transition width in pixels, with a one-pixel minimum for antialiasing.

The Distance output is negative inside. One distance unit equals the shorter image edge. A box or capsule uses an exact distance. Ellipses use a gradient estimate near the edge. Stretched polygons and stars measure distances in their local shape space. Connect two distances to **Combine Signed Distances** for union, intersection or subtraction.

The Shapes example cuts a circle out of a five-point star. Shift the star across the canvas edge with repeat enabled to inspect the wrap.

## Transform and Compositing

**Affine Transform** scales and shears about the center, then rotates in degrees and moves by a UV offset. Use Nearest on discrete images and Linear on continuous images. **Mirror** flips one or both axes. **Crop** fits a normalized subregion to the frame. **Repeat** wraps a whole number of tiles even on a clamped graph. **Polar Coordinates** wraps a horizontal strip with U as angle and V as radius. Unwrap reads a disk back into a strip. The center and outer boundary can lose detail during resampling.

**Separate RGBA** and **Combine RGBA** preserve straight channels. **Alpha Over** puts B above A. **Blend** adds layer modes to that operation. Mask and opacity scale the foreground alpha. Transparent pixels carry zero color when both alphas vanish. RGB can exceed 1.

Try the Transform example to rotate a colored capsule before repeating it. Image, mesh-map and filter inputs resample to the requested dimensions. Object and Material ID bakes always use nearest sampling.

## Noise

**Gradient Noise** uses an integer number of seamless lattice periods. **Fractal Noise** adds octaves, doubling detail frequency each time. **Clouds** distorts that field with two broader signals. **Directional Noise** lengthens grain along an axis or diagonal. **Grunge** adds ridges and fine scratches. **Cells** outputs distance to the nearest point, an Edge field that falls to zero on borders, and a stable point ID. Increase Jitter to scatter cell centers. **Paint Pattern** shares Material Paint's Stripes, Weave, Dots and Checker signals.

Node Seed adds to the graph seed. For Paint Pattern, combined seed zero preserves the original phase. For the other generators, each lattice coordinate has an independent deterministic value. Varying memory budgets can change the batch size without changing the result.

The Noise example multiplies distorted clouds by cell distance. Try reducing cell jitter while keeping the cloud seed unchanged.

## Distribution

**Brick** sets staggered courses, rounded corners and bevels. **Tile Generator** arranges rectangles, ellipses, capsules, hexagons or scales. **Tile Sampler** takes a connected grayscale Pattern. **Splatter** starts with scattered positions and sizes. **Weave** interlaces ribbon profiles. Twill sets the number of threads to cross before passing under.

Columns and Rows set the grid. Offset shifts alternating rows by a fraction of a cell. Rotation acts in cell space. Scatter jitters the center. Scale Jitter reduces the size of individual marks. Density sets the probability of spawning a mark at its center. Mask clips the finished pattern at each pixel. Zero ID means background. Other IDs follow grid order and stay stable when a different cell is masked or omitted. Order chooses whether later rows or seeded priorities cover earlier marks. Wrapped copies retain their source ID.

The Distribution example stamps stars in alternating rows with randomized size and angle. Connect a pattern or noise field to Density to remove whole stars.

## Tone and Color

**Histogram** computes a global distribution, then equalizes or normalizes a grayscale input. The Histogram socket draws the bins. A flat input passes through unchanged. Reduce resolution or increase the budget if the full output cannot fit. **Levels** clips the input interval and applies gamma and an output range. **Histogram Scan** selects values above a threshold. **Range Select** uses two inclusive bounds. Width zero makes either a hard selection.

**Curves** uses five control points with linear or shape-preserving smooth interpolation. HDR and negative values follow the end slopes. **Gradient Map** interpolates three RGBA stops over 0–1. **Palette Quantization** chooses among two to four swatches by nearest linear RGB. **Color Adjustment** rotates hue around luminance, changes saturation, scales exposure and pivots contrast at 0.18. Adjustment preserves alpha and HDR unless Clamp is enabled.

The Color example remaps fractal noise to a teal and amber gradient. Raise In Black for more deep blue. The optional benchmark case Histogram runs at 2048² with a 48 MiB operation budget, using a single global bin table and stripe-local indices. It took 42.41 ms on first use and 32.69 ms median on repeats. Linux peak process RSS was 113,648 KiB, covering interpreter, source and previous outputs as well as operator workspace.

## Checking the examples

Call `material_examples.tiny('Math')` from the startup operator package for an editable graph. Run `tests/python/sculpt_paint/materials/designer_sources.py` in factory Blender. For each family, run `designer_sources_benchmark.py Math OUTPUT_DIR` with the build's bundled Python, replacing Math with its example name. The script runs the CPU kernels directly at 512², saves the result as a PNG and records first-pass time, three repeat timings and Linux process peak RSS. For a foreground check, run `designer_sources_live.py` in factory Blender with `--enable-event-simulate` and pass an existing output folder after `--`. The script adds and undoes a node for each example, then saves screenshots at 100% and 125% UI scale. The reproducible results are in the Stage4 work folder. Measurements include input expansion and result checks and exclude UI, shader compilation and thumbnail encoding.

| Example | First ms | Median repeat ms | Peak process KiB |
| --- | ---: | ---: | ---: |
| Math | 15.65 | 9.80 | 37,164 |
| Shapes | 108.50 | 87.20 | 37,172 |
| Transform | 101.71 | 56.22 | 55,236 |
| Noise | 271.58 | 155.47 | 38,288 |
| Distribution | 37.29 | 31.28 | 36,528 |
| Color | 123.62 | 59.19 | 45,056 |

## Reference graphs

The editable examples in `material_examples.py` require no external maps. Each publishes straight linear color, metallic, roughness, height, tangent-space normal and approximate height AO. Each construction assigns the same exposed control IDs, so presets remain meaningful on a regenerated copy.

- **Chipped Brick** uses stable cell IDs for firing color. Chip Depth changes edge loss. Changing Damage Seed leaves the courses in place.
- **Woven Twill** follows the Warp output of Weave to select vertical or horizontal fibers. Twill Run changes the number of threads passed over and under.
- **Layered Reptile Scales** overlaps offset rows around the tile and feeds the same porous relief to pigment, roughness, tangent normal and contact shading.

Run `designer_sources_examples.py -- OUTPUT_DIRECTORY 2048` inside a factory Blender with an existing empty output folder. The script compares a 256² preview before and after independent overrides, evaluates all six channels at export resolution, saves an editable blend file and reopens it. It also writes simple lit inspection views and timing data. The example folder in Stage4 contains one such run.

## Start from a template

In the Material Designer node editor, choose **Templates** beside the graph name. Each menu entry creates a new, editable graph. The three reference graphs are in the Examples section. Use the object button beside Templates to preview on the active unwrapped mesh. This switches the isolated Designer preview to Selected Mesh. The object's assigned material stays unchanged.

| Template | Starting point | Input needed |
| --- | --- | --- |
| Tileable Material | Glazed tiles with shared relief | None |
| Mesh Generator | A worn edge mask | A painted mesh with current curvature |
| Image Filter | Desaturation and contrast | A visible painted base color |
| Decal | Editable star and separate opacity | None |
| Brush Alpha | Grain and a soft circular falloff | A Draw brush in Texture Paint to equip the tip |
| Painterly Filters | Gouache, Bristle Oil, Cel Shading, Pastel, Blue Ink or Parchment | A visible painted base color |
| Lit Gouache | Baked highlights and directional grain | A painted base color with current Lighting and Curvature maps |

See [Painterly filters](INTEGRATIONS.md#painterly-filters) for the controls and a character example.

Before publishing, check the proposed channels in Publish. Connect linear RGBA to color and emission, a normal vector to normal, and scalar fields to roughness, metallic, height, opacity, mask and AO. The Image Filter template uses Filter Graph publication. Its color output must depend on Source Image.
