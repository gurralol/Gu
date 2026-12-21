# Research and validation

| Area | Reference | How to reproduce |
| --- | --- | --- |
| Surface detail and brush response | [Sculpting validation](../../tools/sculpt_dev/VALIDATION.md) | [Clay comparisons](../../tests/python/sculpt_paint/clay_compare.py) |
| Quad layout and topology | [Remesh validation](../../tools/quad_remesh/VALIDATION.md) | [Fixture generation](../../tools/quad_remesh/fixtures.py) |
| Fluid behavior and performance | [Liquid measurements](../plans/LIQUID_PLAN.md) | [CUDA tests](../../tests/python/modeling/modifiers/physics_liquid_cuda.py) |
| Character contacts | [Solver work](../plans/PHYSICS_PLAN.md) | [Benchmarks](../../tests/python/modeling/modifiers/physics_solver_benchmark.py) |
| Painting | [Brush development](../plans/PAINTING_PLAN.md) | [Benchmarks](../../tests/python/sculpt_paint/stylized/benchmark.py) |

Keep private study meshes and working renders outside the checkout. The local review gallery lives at `~/Documents/ChatGPT/Gu/index.html`.

[Development overview](../index.html)
