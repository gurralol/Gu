# Material Designer image filters

In Material Designer use Add or Search to select a node by name. Connect its input,
then inspect the output in 2D before routing it to a material channel. The graph
controls edge addressing. Wrap repeats the texture across every edge. With Wrap
off, reads beyond an edge repeat the last pixel. Angle zero points right and
positive angles turn toward the top of the image. Operations use linear float32
samples. Color variants treat RGB and coverage alpha as independent channels.

The examples in `tests/python/sculpt_paint/materials/designer_filters_graph.py`
create editable node trees. In factory Blender, run `designer_filters.py` with
`-- <review-folder>` for 256² thumbnails and one measured CPU pass per family.
The peak in each JSON report counts Python and NumPy allocations during that pass.
It excludes Blender, existing inputs and allocator overhead. The evaluation budget
limits additional filter workspace. Local filters first reduce their 128-pixel
tile size. If even the smallest tile and the output cannot fit, lower resolution
or raise the budget. No GPU backend is used here.

## Neighborhood filters

Connect **Shape** → **Gaussian Blur** → Height. Try Radius 14 on a star. Radius
is the furthest tap, from 0 to 32 pixels. Gaussian Blur uses a separable kernel
with standard deviation one third of that radius and a half-pixel minimum.
Directional Blur takes equally spaced samples on a line. Slope Blur travels up
the Slope height field. Choose Mean to soften, Min to shrink highlights or Max
to extend them. This separate source and slope follows the familiar
[Designer slope blur controls](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/substance-graphs/nodes-reference-for-substance-graphs/node-library/filters/blurs/slope-blur).

High Pass returns the signed difference from Gaussian Blur. Sharpen adds that
detail back to the source with a Strength multiplier. Both preserve color alpha.
Edge Detect clamps local slope magnitude into a mask. Relief returns a signed
directional derivative. These two nodes reach one pixel beyond the output.

## Distortion

Connect **Shape** → **Swirl** → Height. Move Center X and Center Y in normalized
UV coordinates. Radius is a fraction of the shorter dimension and Strength
sets the rotation at the center in degrees.

These are inverse mappings. A positive X offset samples further right, moving
features left. Warp derives an offset from the gradient of Height. Directional
Warp uses a signed Amount along the chosen angle. Vector Warp reads signed X
and Y in pixels. Displace UV reads them in texture widths and heights. Both
ignore Z. Each has a corresponding Color version. Local reads use a bounded
window. For remote, wrapped or unbounded offsets the filter reads the full
input directly and reduces coordinates before indexing. Huge floating-point
offsets can lose subpixel precision.

## Morphology

Connect **Shape** → **Bevel** → Height. Increase Width to soften the inner edge.
All five nodes threshold the mask first. Width is a radius in pixels or meters.
The graph's physical size is the image width in meters and pixels are square.

Distance Transform measures center-to-center Euclidean distances. Signed values
are positive inside and negative outside. Inside and Outside modes return only
the positive magnitude on the requested side. For an empty or full mask the
image diagonal stands in for the missing boundary. Dilate and Erode expand and
shrink by a disk. Outline covers both sides and includes holes. Uniform inputs
stay uniform and give an empty outline. Wrap can join regions across an edge.

The exact distance pass uses full-frame scalar buffers plus a variable number
of row and column strips. Allow at least 16 bytes per pixel and one strip of
64 bytes per pixel along the longest axis plus 256 bytes. Smaller budgets trade
more strips for less memory. Below this minimum, use a lower resolution.
