# Vector input for patterns, stencils and decals

**Decision.** A bounded, static path source is feasible. Start with an authored
Blender Curve converted to normalized 2D contours. Use the [SVG path
specification](https://www.w3.org/TR/SVG2/paths.html) to define any subsequent
file subset.

**Prototype boundary.** Trial absolute and relative straight lines, cubic and
quadratic segments, closed contours, holes and fill rules. Record the source
bounds, units, origin and transforms. Scale curve flattening tolerance with
the requested output resolution. Test stroke widths separately. Report
unsupported arcs, text, gradients and effects explicitly. Avoid fetching remote
resources or executing content. Keep an embedded fallback mask.

**Dependencies and distribution.** First use existing curve data and a CPU
raster reference. A file reader needs bounded input sizes, nesting and point
counts plus a parser review. Check the exact license and notices before shipping
a parser. Use original contour fixtures, with permission records for external
artwork and fonts.

**Evidence needed.** Compare a compound ring, reflected emblem, thin seam and
self-crossing outline at 256², 2K and 4K. Compare coverage and edge continuity
across a wrap, a UDIM border and a non-square crop. Check changing resolution,
undo, reopening without the original and a rejected input leaving no new layers.
