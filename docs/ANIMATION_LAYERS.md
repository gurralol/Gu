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

## Physics takes

Open **Action Editor → Sidebar → Action → Physics Takes**.

* **Capture Editable Keys** samples the active object's visual transforms,
  pose bones and scalar numeric custom properties at each whole frame of
  the scene range. The new Action has a fake user. The live Action stays
  assigned. Disable live constraints or drivers on a playback copy to avoid
  applying their effects twice.
* For Strand, Cloth and tetrahedral bodies, **Capture Geometry** bakes the
  entire simulation group over its physics range into a fresh point-cache
  slot. Give each take a unique name. Choose its button to play it, or
  **Return to Live** for an unbaked slot. Rewind before resimulating.
* Take selection checks source object names, guide offsets or mesh connectivity.
  Keep upstream topology fixed. Renaming objects or cache slots can prevent
  recall. Use the panel to switch takes so the checks run. Blending cached
  positions can introduce intersections. The panel switches complete takes.
