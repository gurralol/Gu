# Animation layers

## Physics evaluation order

Key transforms, attachment strength and other modifier inputs on the object's
Action. Put a key for the resting value on the base, then add a layer for the
release. The Action (including any NLA time mapping) supplies the input to
the modifier stack. Changes to layer settings on simulated objects invalidate
live group caches and flag downstream groups for replay. Rewind to the
simulation start and play forward after editing. A baked take stays frozen.

For an output correction, animate a Geometry Nodes transform **after** Strand
or Cloth. The solver sees geometry at its own position in the stack. A layer
called "Correction" has no special ordering power. Animating the object
transform or putting the node before the simulation changes the solver input.
