# Physical Groom

1. Select editable hair Curves with Strand, pause on the simulation start frame and enter Curves Sculpt. Use an unbaked local cache. Keep Deform Curves on Surface above Strand and generated children below it.
2. Select the lock beside the ear. Enable Physical Groom in the header. Drag Comb out and around the ear. The first two points stay bound. Use Ctrl-Z and Ctrl-Shift-Z over the viewport to step through preview strokes. The preview keeps up to 32 strokes, fewer on dense guides.
3. Choose Tool → Groom → Settle. Esc or Cancel discards the session. Repeat the drag and choose Apply Style to keep the last combed shape without passive sag. Ctrl-Z now undoes that single commit.
4. Save, reopen and play from the start. Check the roots through the head turn. To recover the original, return to the start, enable Physical Groom and use Restore Base.

## Try the ponytail

From the checkout, run this once with a new output filename.

```sh
../build_gu/bin/blender -b --factory-startup --python-exit-code 1 \
  --python tests/python/sculpt_paint/physical_groom_ponytail.py -- /tmp/Ponytail.blend
```

Open the file in Gu and play from frame 1. Twelve guides follow the turn. Clip Grip drops between frames 19 and 22. Painted wetness rises from frame 24 to 36 and partially dries by 48. The example uses keyframes for the water effect. The liquid tests cover immersion. The script reopens its saved file and checks the moving roots, attachment strength, wetness and original style.

## Working in the viewport

Press **N** and open **Tool** in Curves Sculpt. Select the **Comb** brush in the asset shelf. Ordinary sculpting remains available with Physical Groom off.

- **With Physical Groom on**, choose **Groom → Groom Brush**. Grab gathers a lock. Pin holds the points marked in pink. Release lets them move again. Green marks roots. Part, Clump, Fluff, Flatten, Smooth and Relax share Comb's size, strength, pressure and selection. Clump during a stroke leaves Strand clump groups intact.
- **With Physical Groom off**, use **Layers → Capture Style** to import the saved base and current result. Capture again after an Apply to record the difference. Select the layer name, click its strength to rename or blend it, and use Mask from Selection to limit its influence. The controls beside the list duplicate, reorder, merge or remove layers. Topology changes require an inactive preview. Guide Topology offers a hidden backup before editing.
- **Rest Shape** changes curl or straightens selected guides. Twist uses the oriented rod material angle. **Curling Cylinder** previews the wrap until Release. **Three-Lock Braid** sorts roots across the bundle and splits them into thirds. Select guides with matching resolution, at least eight points and five segments per turn. The tool separates matching samples. Inspect tight crossings between samples before playback.
- **Physics Properties → Strand** keeps the standard physics preset selector and material controls. Compare Strand Materials previews the six hair presets from Curves Sculpt. They change mechanics while preserving the authored style.
- For a persistent **clip**, pin a selected lock at the rest frame and choose **Create Clip**. Choose an object or an armature and bone. A Collision mesh binds within 0.01 scene units. Other targets get a hidden-from-render binding mesh parented to the target. Clip creation records membership separately from Apply Style. Keyframe Clip Grip from 1 to 0 for release. Delete the binding mesh too if removing its parent.
- For a **hair tie**, select guides with preview off. Use Hair Tie to choose the location along the guides. Animate the controller's position, Radius, Grip and Friction. Grip zero releases the lock. Friction limits axial sliding. An unreachable initial placement is rejected. Animated ties can slip over the tips. Use Remove Last Tie to detach the controller.
- For **wetness**, paint the Curves selection, choose Wetness from Selection and set the amount. Use zero to erase the selected area. Keyframe the Wetness slider. A painted value of 0.5 at full slider fills half the remaining dry fraction. For example, 40% liquid contact plus that mask produces 70% wetness. Contact dries on the Strand drying time. Manual paint stays until edited or faded. Full saturation adds 50% effective mass and 4/s velocity damping. Use Wet Clumping in Strand for adhesion. Painted guides use host dynamics.

## Preview limits and validation

The live overlay uses a CPU simulation. During a stroke the active viewport temporarily stops evaluating the stack after Strand. Release restores downstream geometry. Render evaluation keeps the complete stack. At 1,600 points and above the preview runs at most one 60 Hz interval per timer callback with one substep and up to four iterations. Check playback at authored quality before baking.

Run `tests/python/sculpt_paint/physical_groom_profile.py` in background mode with four threads for the continuous Comb measurement. On a Ryzen 9 3900X with factory settings, simple 16-point guides and object collisions disabled, the largest tested size below 33 ms was 1,000 guides. Drawing, initialization, stroke history snapshots and rendering are excluded. The process peaked at 584 MiB over the three sizes.

| Guides | Median | 95th percentile |
| ---: | ---: | ---: |
| 100 | 6.8 ms | 8.1 ms |
| 1,000 | 19.8 ms | 20.6 ms |
| 10,000 | 179.4 ms | 186.7 ms |

Keep the existing workspace for now. The header toggle, Tool sidebar, asset shelf and physics panels remain reachable in the tested 800 × 600 layout. Collapse the sidebar for more stroke space at 150% UI scale. The foreground regression switches through Sculpt and Texture Paint, tests ordinary Comb and exercises preview history, layers, braid undo and mouse input. Automated pressure samples cover zero, half and full pressure. Physical tablet feel still needs a hands-on check.
