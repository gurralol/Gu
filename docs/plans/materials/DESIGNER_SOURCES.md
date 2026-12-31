# Material Designer source nodes

Search by the displayed node name in Add. Link scalar, height and mask fields directly. Color sockets use linear RGB with a separate alpha channel. Image coordinates start at the lower left. Every source samples pixel centers.

## Sources and Math

**Constant** supplies a number. **Uniform Color** supplies linear RGB and alpha. **Image** reads the node image. **Source Image** reads the current filter input. **Mesh Map** outputs the supplied bake as Color and exposes its first channel as Value. A missing image or bake reports the missing input at evaluation.

**UV** returns (u, v, 0). **Coordinates** offers pixel units, centered UV and physical coordinates in meters measured from the lower left. Physical width is the graph size. Height follows the pixel aspect ratio.

**Math** computes a binary operation or a function of A only. Choose a nonzero B for division and modulo. **Vector Math** returns both the vector result and its length. Normalize retains the original length and leaves zero vectors at zero. Dot returns the scalar product. **Remap** accepts reversed endpoints. **Clamp** bounds the range. **Compare** makes a mask. **Switch** selects between two numeric inputs.

Try the Math example. Centered coordinates feed Vector Math in Length mode. Remap sends the center to white and radius 0.5 outward to black.

## Checking the examples

Call `material_examples.tiny('Math')` from the startup operator package for an editable graph. Run `tests/python/sculpt_paint/materials/designer_sources.py` in factory Blender. For each family, run `designer_sources_benchmark.py Math OUTPUT_DIR` with the build's bundled Python, replacing Math with its example name. The script runs the CPU kernels directly at 512², saves the result as a PNG and records first-pass time, three repeat timings and Linux process peak RSS. The reproducible results are in the Stage4 work folder. Measurements include input expansion and result checks and exclude UI, shader compilation and thumbnail encoding.

| Example | First ms | Median repeat ms | Peak process KiB |
| --- | ---: | ---: | ---: |
| Math | 15.65 | 9.80 | 37,164 |
