# Additional graph math

**Decision.** Small additions are feasible. Defer a general expression language
until real authoring tasks show a gap. [Existing arithmetic](../DESIGNER_SOURCES.md)
already handles scalar and vector operations, comparison and conditional selection.

**Prototype boundary.** Start by authoring smooth minimum and maximum as groups.
Measure whether a dedicated operation saves work on signed distance shapes.
Define a zero smoothing width as ordinary min or max. Specify negative width,
equal inputs, out-of-range floats and nonfinite errors before assigning stable
operation IDs. Keep unsigned masks distinct from signed distances.

**Dependencies and distribution.** A reference implementation can use the current
CPU tile evaluator and NumPy. Keep it independent of external code, expression
evaluation, shader compilers and third-party node libraries. Use original graphs
and generated numeric inputs. Record source and license for any imported code.

**Evidence needed.** Compare a two-disc union, crossed ramps and a constant
field at 63 × 127 and 4096². Include tile boundaries, wrapping, zero width and
extreme inputs. Compare the group, optimized CPU and any subsequent GPU path.
Check a skipped branch, undo, saved overrides, migration and headless export.
Keep old graph files readable without installing any extension.
