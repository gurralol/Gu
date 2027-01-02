/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <string>

#include "BLI_array.hh"
#include "DNA_vec_types.h"

#include <memory>

#include "BLI_function_ref.hh"
#include "BLI_math_vector_types.hh"
#include "BLI_set.hh"
#include "BLI_span.hh"
#include "BLI_string_ref.hh"
#include "BLI_vector.hh"

namespace blender {
struct Depsgraph;
struct Main;
struct Material;
struct MaterialPaintData;
struct PaintStackItem;
struct Image;
struct ImBuf;
namespace bke::material_paint {

/** One-based positions are persistent node and image tags. Only append new roles.
 * Adapter-only evaluations omit the export default and retain coverage for the shader. */
struct ShaderChannel {
  const char *role;
  const char *socket;
  const char *evaluation;
};

inline constexpr ShaderChannel shader_channels[] = {
    {"color", "Base Color", "color"},
    {"roughness", "Roughness", "roughness"},
    {"metallic", "Metallic", "metallic"},
    {"height", "Normal", "height"},
    {"emission", "Emission Color", "shader.emission"},
    {"opacity", "Alpha", "shader.opacity"},
    {"specular", "Specular IOR Level", "shader.specular"},
    {"specular_tint", "Specular Tint", "shader.specular_tint"},
    {"subsurface", "Subsurface Weight", "shader.subsurface"},
    {"subsurface_scale", "Subsurface Scale", "shader.subsurface_scale"},
    {"subsurface_ior", "Subsurface IOR", "shader.subsurface_ior"},
    {"subsurface_anisotropy", "Subsurface Anisotropy", "shader.subsurface_anisotropy"},
    {"transmission", "Transmission Weight", "shader.transmission"},
    {"dispersion_scale", "Transmission Dispersion Scale", "shader.dispersion_scale"},
    {"dispersion_abbe", "Transmission Dispersion Abbe Number", "shader.dispersion_abbe"},
    {"ior", "IOR", "shader.ior"},
    {"diffuse_roughness", "Diffuse Roughness", "shader.diffuse_roughness"},
    {"anisotropic", "Anisotropic", "shader.anisotropic"},
    {"anisotropic_rotation", "Anisotropic Rotation", "shader.anisotropic_rotation"},
    {"coat", "Coat Weight", "shader.coat"},
    {"coat_roughness", "Coat Roughness", "shader.coat_roughness"},
    {"coat_ior", "Coat IOR", "shader.coat_ior"},
    {"coat_tint", "Coat Tint", "shader.coat_tint"},
    {"sheen", "Sheen Weight", "shader.sheen"},
    {"sheen_roughness", "Sheen Roughness", "shader.sheen_roughness"},
    {"sheen_tint", "Sheen Tint", "shader.sheen_tint"},
    {"emission_strength", "Emission Strength", "shader.emission_strength"},
    {"thin_film_thickness", "Thin Film Thickness", "shader.thin_film_thickness"},
    {"thin_film_ior", "Thin Film IOR", "shader.thin_film_ior"},
    {"subsurface_radius", "Subsurface Radius", "shader.subsurface_radius"},
    {"tangent", "Tangent", "shader.tangent"},
    {"thin_wall", "Thin Wall", "shader.thin_wall"},
    {"tangent_normal", "Normal", "shader.tangent_normal"},
    {"coat_normal", "Coat Normal", "shader.coat_normal"},
};

/** Sample a single layer at selected linear pixel offsets, in associated linear RGBA. */
const char *sample_layer(const MaterialPaintData &stack,
                         const PaintStackItem &layer,
                         StringRef role,
                         int tile,
                         Span<int> indices,
                         MutableSpan<float4> output);

/** Native channel formats. Unregistered user channels are linear scalar data. */
bool color_channel(StringRef role);
bool vector_channel(StringRef role);
bool channel_pattern(StringRef role);
const char *output_roles(const MaterialPaintData &stack, Vector<const char *> &roles);

/** Allocate a source or output with the same tile layout as the material, unless it is given. */
const char *create_canvas(Main &main,
                          const MaterialPaintData &stack,
                          const char *name,
                          bool floating,
                          bool data,
                          const float initial[4],
                          Image *&image,
                          Span<int> tiles = {});

/** UDIM numbers of the material. A material without tiled images has 1001. */
Vector<int> tile_numbers(const MaterialPaintData &stack);

/** Bake all tiles of one channel. Caller owns any allocated image, even on failure. */
const char *bake_output(Main &main,
                        const MaterialPaintData &input,
                        const char *role,
                        const char *name,
                        Image *&image);

/** Write premultiplied scene-linear RGBA, or a replicated data value plus coverage. */
const char *evaluate(const MaterialPaintData &stack,
                     StringRef role,
                     int tile,
                     int block,
                     MutableSpan<float4> output,
                     float normal_strength = 4.0f);

/** Straight color and coverage under a top-level graph, or the full stack on insertion. */
const char *graph_input(const MaterialPaintData &stack,
                        int tile,
                        const char *before_uid,
                        MutableSpan<float4> output);

/** Export using a validated live color cache when possible, without updating it. */
const char *evaluate_delivery(Material &material,
                              StringRef role,
                              int tile,
                              MutableSpan<float4> output,
                              float strength);

/** Sample every fourth source pixel and run style kernels on that reduced grid. */
const char *style_preview(const MaterialPaintData &stack, int tile, MutableSpan<float4> output);

/** Return false without touching any source if the CPU reference is required. */
bool evaluate_gpu(const MaterialPaintData &stack,
                  StringRef role,
                  int tile,
                  MutableSpan<float4> output,
                  int &r_uploads);

/** Refresh a transient output. Reject existing authored images and edited previews. */
const char *refresh_preview(const MaterialPaintData &stack,
                            StringRef role,
                            int tile,
                            int block,
                            float strength,
                            Image &image,
                            ImBuf &buffer,
                            bool create,
                            int &r_changed_blocks);

/** Where one layer shows with its masks, without its opacity. */
struct LayerView {
  std::string settings;
  int64_t revision = -1;
  Array<float> pixels;
};
/** Evaluate again only where something changed. The region is empty when nothing did. */
const char *refresh_layer_view(const MaterialPaintData &stack,
                               const PaintStackItem &layer,
                               int tile,
                               LayerView &view,
                               rcti &r_changed);

/** Mesh maps that can be shown on the model. Only append. */
inline constexpr const char *mesh_map_roles[] = {
    "AO", "CURVATURE", "CAVITY", "THICKNESS", "POSITION", "NORMAL", "WORLD_NORMAL",
    "BENT_NORMAL", "HEIGHT", "MATERIAL_ID", "OBJECT_ID", "ATTRIBUTE",
};
/** The image that the shader reads for a channel, by its one-based position. Null without one. */
Image *live_output(const Material &material, int channel);

/** Owned output textures are disposable. Losing the adapter never prevents editing sources. */
inline constexpr char live_tag[] = "_gu_native_live_v1";
inline constexpr char output_tag[] = "_gu_native_output_v1";
const char *refresh_live(Material &material, bool pack = false);
/** Refresh each live material using one or more changed images once per transaction. */
void refresh_live(Main &main, const Set<Image *> &changed);
/** Outputs are also stored by commands that do not paint, so undo can bring back an older one while
 * its sources stay as they are. Call while the undo tags of the data-blocks are still set. */
void refresh_live_after_undo(Main &main);
/** Sample evaluated keys while retaining ownership of the original live images. */
void refresh_animated(Main &main, const Depsgraph &depsgraph);

struct Snapshot;

/** Only render_snapshot runs off the main thread. No Blender IDs are retained by a snapshot. */
const char *snapshot_create(const MaterialPaintData &stack,
                            StringRef role,
                            int tile,
                            int64_t budget,
                            std::shared_ptr<Snapshot> &snapshot);
/** Stage all three live channels together and validate their ownership again on completion. */
const char *snapshot_live(Material &material,
                          int tile,
                          int64_t budget,
                          Vector<std::shared_ptr<Snapshot>> &jobs);
bool publish_live(Material &material, Span<std::shared_ptr<Snapshot>> jobs);
bool render_snapshot(Snapshot &snapshot, int2 focus, FunctionRef<bool()> stop);
bool snapshot_current(const Snapshot &snapshot, const MaterialPaintData &stack);
Span<float4> snapshot_pixels(const Snapshot &snapshot);

}  // namespace bke::material_paint
}  // namespace blender
