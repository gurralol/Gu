# OpenPBR material channels

**Decision.** Explore a versioned map profile first. A group of textures cannot
establish identical lighting across renderers. Use the [ASWF OpenPBR Surface
specification and reference implementation](https://github.com/AcademySoftwareFoundation/OpenPBR)
to pin the exact target revision before evaluating a mapping.

**Prototype boundary.** Compare base color, base metalness, specular roughness,
geometry normal and opacity against explicit source semantics. Keep coverage
separate. Record the normal basis, color space and scale. Leave coat weight,
coat roughness and anisotropy as explicit optional inputs to a trial profile.
List transmission, subsurface and volume as unmapped until tested. Never silently
fold them into diffuse color. Retain the native authored graph and existing
Principled route.

**Dependencies and distribution.** Use a separate MaterialX test harness with
a pinned node definition and renderer. The ASWF repository identifies Apache
2.0 licensing. Record the actual shipped files, notices and changes before
bundling any implementation. Author comparison scenes in Gu and check each
renderer and sample asset independently.

**Evidence needed.** Export dielectric and metal ramps, clear coat over paint,
a transparent cutout, tangent-normal sphere and a signed relief tile. Compare
linear maps numerically and side-by-side neutral-light renders with matched
camera, exposure and display transform. Document semantic losses per channel.
No current OpenPBR import, export or equivalence claim.
