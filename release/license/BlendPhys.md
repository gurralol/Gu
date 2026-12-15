# BlendPhys notices and credits

BlendPhys is an independent fork of [Blender](https://www.blender.org/).
The Blender Foundation does not publish or endorse this fork. Blender is a
registered trademark of the Blender Foundation. We thank the Foundation
and [Blender contributors](https://www.blender.org/about/credits/) for their work.

## Changes through 15 December 2026

BlendPhys contributors modified Blender, now based on 5.3.1 (commit
`6dba84d904e6`), to add character simulation, tetrahedral mesh tools,
sculpting and painting tools, shape key folders, panoramic rendering,
Cycles viewport playblasts and portable Windows builds. The project history
records individual changes, dates and authors.

The BlendPhys icon and splash illustration were created for this fork.
Their source is in `release/branding/generate.py`. The splash uses
[Space Grotesk Bold](https://github.com/floriankarsten/space-grotesk)
(© 2020 The Space Grotesk Project Authors). The font file is not bundled.

## Licensing and source

The application is distributed under the [GNU GPL version 3](spdx/GPL-3.0-or-later.txt).
Individual components retain their own licenses and copyright notices.
See the [license inventory](license.md) and each file's SPDX header.
Changes to Cycles retain the [Apache License 2.0](spdx/Apache-2.0.txt).
External GPU SDKs and drivers have separate terms. The application license
does not grant rights to redistribute those SDKs.

[Source and build instructions](https://github.com/gurralol/BlendPhys)
include the build scripts. For a release, use the exact commit linked in
its release notes. Fetch Git LFS objects and the platform submodules as
described in the README. If you redistribute binaries, make the corresponding
source for your build available in accordance with GPL section 6.

## TetGen

BlendPhys links [TetGen](https://www.wias-berlin.de/software/tetgen/) 1.6.0,
copyright © 2002–2020 Hang Si, under the GNU Affero GPL version 3 or later.
The source is based on libigl/tetgen commit
`4f3bfba3997f20aa1f96cfaff604313a8c2c85b6`. BlendPhys contributors changed
in-memory output and mesh optimization on 19 November 2026 and corrected
segment recovery and point handling on 30 November 2026.
TetGen includes robust geometric predicates placed in the public domain
by Jonathan Richard Shewchuk.
See the [AGPL text](spdx/AGPL-3.0-or-later.txt) and the original TetGen
notice in `extern/tetgen/LICENSE` (installed as `others/TetGen.txt`).

Section 13 of both licenses permits this combination. The AGPL's network
interaction requirements apply to the combination. If the modified program
supports remote interaction over a network, prominently offer those users
free access to the corresponding source of the running version, including
the combined GPL-covered code.

## Research behind the solver

- Macklin, Müller and Chentanez (2016).
  [XPBD: Position-Based Simulation of Compliant Constrained Dynamics](https://matthias-research.github.io/pages/publications/XPBD.pdf).
- Müller, Macklin, Chentanez, Jeschke and Kim (2020).
  [Detailed Rigid Body Simulation with Extended Position Based Dynamics](https://matthias-research.github.io/pages/publications/PBDBodies.pdf).
- Kelager, Niebe and Erleben (2010).
  [A Triangle Bending Constraint Model for Position-Based Dynamics](https://diglib.eg.org/items/d4ab8f97-3d23-4869-914e-d881b36c403c).
- Deul, Kugelstadt, Weiler and Bender (2018).
  [Direct Position-Based Solver for Stiff Rods](https://animation.rwth-aachen.de/publication/0557/).
