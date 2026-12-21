# Gu Chroma

Add six color themes alongside Gu Monochrome. Someone who likes the contrast of
Monochrome Darker should be able to switch to Chroma Darker and keep the same
visual hierarchy. Give each theme a distinct material, accent palette and splash
composition. Keep all existing presets, artwork and defaults intact.

Start with reference images. Review the artwork and interface together before
implementing presets. Tick each numbered step once its result has been checked.

## Palette studies

Use the full preset names below in Preferences. The study names are shorthand
for the artwork. These sRGB colors are starting points for mockups. The base is
a panel color, and the two accents need separate variants for text, fills and
active states.

| Preset | Study | Base | Primary | Secondary |
| --- | --- | --- | --- | --- |
| Gu Chroma OLED | Ultraviolet | `#000000` | `#B59AFF` | `#75EEFF` |
| Gu Chroma Darker | Black Cherry | `#17161C` | `#F29BCB` | `#B9A6FF` |
| Gu Chroma Dark | Arctic Blue | `#2C3038` | `#85C9FF` | `#85E6D0` |
| Gu Chroma Gray | Tangerine | `#55545D` | `#FFB38D` | `#FFD89B` |
| Gu Chroma Light Gray | Aqua | `#CCD2D5` | `#237F83` | `#6975B8` |
| Gu Chroma Bright | Bubblegum | `#FFF9FC` | `#D94E94` | `#8966D4` |

Aim for roughly 85% neutral or gently tinted surfaces, 10% primary accents for
selections and active controls, and 5% secondary accents for details and icon
categories. Keep the viewport neutral for painting and material work. Preserve
axis colors, warnings, errors and other colors with established meanings.

## Splash direction

Move from translucent Y2K electronics at the dark end to playful inflatables
and Japanese pop graphics at the bright end. Tie the collection to Gu's
sculpting and physics tools by showing how each material behaves.

Keep the recognizable rounded Gu silhouette, camera angle, left-side placement
and approximate logo size of the existing 2:1 splashes. Leave the right side
quiet and check the actual splash overlay. Vary the lighting, surrounding
geometry and interaction with the lettering. Each scene should still be
recognizable in grayscale with its title hidden.

| Study | Scene |
| --- | --- |
| **Ultraviolet** | **Fiber Bloom** (approved second concept). Violet light swirls inside smoked glass lettering against true black. A Y2K fiber-optic lamp sits beside the u. Its strands rise through three stacked chrome rings and arc over the letters, with glowing lavender tips and a few cyan glints. |
| **Black Cherry** | A chrome ribbon presses into raspberry gel, leaving a shallow indentation. Beads of liquid metal gather along its edge under soft plum studio lighting. |
| **Arctic Blue** | Frosted blue acrylic shells separate around the lettering like an exploded view of a translucent music player. Aqua light catches polished edges against a graphite grid. |
| **Tangerine** | Orange rubber loops stretch around brushed silver letters and flatten at contact points. Warm studio shadows and small registration marks suggest electronics packaging. |
| **Aqua** | **Zero Gravity**. Clear Gu letters sit half-filled with turquoise water. Leave the G unobstructed. A large lens floats beside the u, above a splash crown and concentric ripples on a silver-blue pool. |
| **Bubblegum** | Pink vinyl letters bulge at the seams and press against inflatable stars and flowers. Holographic stickers, halftones and peach reflections frame the pearl-white scene. |

## 1. Explore three reference scenes

- [ ] 1.1 Gather the current Monochrome, Jelly, Midnight and Sorbet splashes from
  `release/branding/` on a comparison sheet. Mark the logo bounds and overlay area.
- [ ] 1.2 Generate two or three references each for Black Cherry, Tangerine and
  Bubblegum. Explore different compositions and material interactions within
  each study. Use the existing Gu artwork as the lettering reference.
- [ ] 1.3 Review the studies beside the originals at splash size and as grayscale
  thumbnails. Pick one direction per scene and record which lighting, framing
  and graphic details should carry across the family.
- [ ] 1.4 Develop Ultraviolet, Arctic Blue and Aqua references using those choices.
  Review all six together for variety and a coherent progression.

## 2. Test the colors in Gu

- [ ] 2.1 Sample the chosen references and refine the palette studies. Match each
  base, raised control, separator and text value to its Monochrome counterpart
  by perceived brightness. Keep OLED panels black.
- [ ] 2.2 Mock up the same workspace in all six pairs. Include selected and
  unselected objects, sliders, toggles, menus, icons and text fields. Compare
  normal, hovered, focused, active and disabled states.
- [ ] 2.3 Measure text contrast against actual fills, including selected rows.
  Check grayscale legibility and color vision simulations. Adjust foregrounds
  and fills independently where accents lose contrast.
- [ ] 2.4 Review the mockups alongside their splashes and record the chosen
  colors by interface role before producing the final assets.

## 3. Produce the artwork

- [ ] 3.1 Finish six 2:1 PNG splashes. Check the Gu letterforms against the
  original artwork and inspect edges, reflections and overlay clearance.
- [ ] 3.2 Create six transparent 256 × 256 PNG icons using the G and material
  from each splash. Simplify reflections where needed at menu and window sizes.
- [ ] 3.3 Review the six splash, icon and interface combinations side by side.
  Check icon silhouettes on both light and dark backgrounds.

## 4. Integrate and verify

- [ ] 4.1 Add six `Gu_Chroma_*.xml` files in `scripts/presets/interface_theme/`,
  starting from the corresponding Monochrome presets. Apply the reviewed
  colors and restore coordinated icon colors.
- [ ] 4.2 Follow `release/branding/README.md` and the existing Monochrome artwork
  mapping. Give Chroma assets distinct filenames, package them and connect
  preset selection to the splash, top menu G, About and window icons.
  Update the branding table and themed desktop entries where supported.
- [ ] 4.3 Build and test all six presets. Switch themes live, save preferences,
  restart and reopen the splash. Check mapping at multiple UI scales and
  verify project, application template and custom splash overrides still win.
- [ ] 4.4 Compare modeling, sculpting, texture painting, shading, animation and
  physics workspaces with the matching Monochrome themes. Check node sockets,
  keyframes, selection outlines, brush cursors and simulation warnings.
- [ ] 4.5 Recheck existing Gu themes, fallback artwork and the default launcher.
  Record the build, platforms tested, screenshots and any remaining issues.
