/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "BLI_math_vector.hh"
#include "BKE_lib_query.hh"
#include "BKE_modifier.hh"
#include "BLT_translation.hh"
#include "DNA_mesh_types.h"
#include "DNA_object_types.h"
#include "DNA_screen_types.h"
#include "MOD_liquid.hh"
#include "MOD_physics_world.hh"
#include "MOD_ui_common.hh"
#include "RNA_prototypes.hh"
#include "UI_interface_layout.hh"
#include "UI_resources.hh"

namespace blender {

/* Rasterize triangle crossings along X. Half-open projected edges assign a
 * shared diagonal to exactly one triangle, including on an axis-aligned cube. */
const char *physics_world::sample_liquid(LiquidSource &source, const Mesh &mesh)
{
  if (mesh.faces_num == 0) {
    return "Liquid requires a closed mesh with faces";
  }
  Array<int> uses(mesh.edges_num, 0);
  for (int e : mesh.corner_edges()) {
    uses[e]++;
  }
  for (int count : uses) {
    if (count != 2) {
      return "Liquid requires a closed manifold mesh. Repair open or loose edges";
    }
  }
  double3 lo = source.vertices[0], hi = lo;
  for (const double3 &v : source.vertices) {
    lo = math::min(lo, v);
    hi = math::max(hi, v);
  }
  const double d = source.spacing;
  const double3 size = (hi - lo) / d;
  if (math::reduce_min(size) < 0.999999) {
    return "No liquid particles fit. Reduce Particle Spacing or enlarge the mesh";
  }
  if (!(size.x * size.y * size.z <= 1000000.0)) {
    return "Liquid fill exceeds one million cells. Increase Particle Spacing";
  }
  const int3 n(size + 1e-6);
  const double3 origin = (lo + hi - double3(n - 1) * d) * 0.5;
  std::vector<std::vector<double>> rows(n.y * n.z);
  for (const int3 &tri : source.triangles) {
    const double3 a = (source.vertices[tri.x] - origin) / d;
    double3 b = (source.vertices[tri.y] - origin) / d;
    double3 c = (source.vertices[tri.z] - origin) / d;
    const auto edge = [](const double3 &u, const double3 &v, double y, double z) {
      return (v.y - u.y) * (z - u.z) - (v.z - u.z) * (y - u.y);
    };
    double area = edge(a, b, c.y, c.z);
    if (area == 0) {
      continue;
    }
    if (area < 0) {
      std::swap(b, c);
      area = -area;
    }
    const auto inside = [](double w, const double3 &u, const double3 &v) {
      return w > 0 || (w == 0 && (u.z < v.z || (u.z == v.z && u.y < v.y)));
    };
    const double3 low = math::min(a, math::min(b, c));
    const double3 high = math::max(a, math::max(b, c));
    for (int z = std::max(0, int(std::ceil(low.z))); z < n.z && z <= high.z; z++) {
      for (int y = std::max(0, int(std::ceil(low.y))); y < n.y && y <= high.y; y++) {
        const double u = edge(b, c, y, z), v = edge(c, a, y, z), w = edge(a, b, y, z);
        if (inside(u, b, c) && inside(v, c, a) && inside(w, a, b)) {
          rows[z * n.y + y].push_back((u * a.x + v * b.x + w * c.x) / area);
        }
      }
    }
  }
  for (int z = 0; z < n.z; z++) {
    for (int y = 0; y < n.y; y++) {
      auto &row = rows[z * n.y + y];
      if (row.size() % 2) {
        return "Ambiguous liquid boundary. Check mesh intersections or adjust Particle Spacing";
      }
      std::sort(row.begin(), row.end());
      for (size_t i = 0; i < row.size(); i += 2) {
        for (int x = std::max(0, int(std::ceil(row[i]))); x < n.x && x < row[i + 1]; x++) {
          source.fill.push_back(origin + double3(x, y, z) * d);
        }
      }
    }
  }
  return source.fill.empty() ? "Empty liquid fill. Reduce Particle Spacing" : nullptr;
}

static void init_data(ModifierData *md)
{
  auto *data = reinterpret_cast<LiquidModifierData *>(md);
  INIT_DEFAULT_STRUCT_AFTER(data, modifier);
}

static Mesh *modify_mesh(ModifierData *md, const ModifierEvalContext *ctx, Mesh *mesh)
{
  auto &data = *reinterpret_cast<LiquidModifierData *>(md);
  Mesh *result = physics_world::liquid_mesh(*ctx, *mesh, data);
  return result ? result : mesh;
}

static void foreach_ID_link(ModifierData *md, Object *object, IDWalkFunc walk, void *user_data)
{
  auto *data = reinterpret_cast<LiquidModifierData *>(md);
  walk(user_data, object, reinterpret_cast<ID **>(&data->collision_pair_object), IDWALK_CB_NOP);
}

static bool depends_on_time(Scene * /*scene*/, ModifierData * /*md*/)
{
  return true;
}

static void panel_draw(const bContext * /*C*/, Panel *panel)
{
  ui::Layout &layout = *panel->layout;
  PointerRNA *ptr = modifier_panel_get_property_pointers(panel, nullptr);
  layout.label(RPT_("Settings are inside the Physics tab"), ICON_NONE);
  modifier_error_message_draw(layout, ptr);
}

static void panel_register(ARegionType *region_type)
{
  modifier_panel_register(region_type, eModifierType_Liquid, panel_draw);
}

ModifierTypeInfo modifierType_Liquid = {
    /*idname*/ "Liquid",
    /*name*/ N_("Liquid"),
    /*struct_name*/ "LiquidModifierData",
    /*struct_size*/ sizeof(LiquidModifierData),
    /*srna*/ &RNA_LiquidModifier,
    /*type*/ ModifierTypeType::Constructive,
    /*flags*/ eModifierTypeFlag_AcceptsMesh | eModifierTypeFlag_Single |
        eModifierTypeFlag_UsesPointCache,
    /*icon*/ ICON_MOD_FLUIDSIM,

    /*copy_data*/ BKE_modifier_copydata_generic,
    /*deform_verts*/ nullptr,
    /*deform_matrices*/ nullptr,
    /*deform_verts_EM*/ nullptr,
    /*deform_matrices_EM*/ nullptr,
    /*modify_mesh*/ modify_mesh,
    /*modify_geometry_set*/ nullptr,
    /*init_data*/ init_data,
    /*required_data_mask*/ nullptr,
    /*free_data*/ nullptr,
    /*is_disabled*/ nullptr,
    /*update_depsgraph*/ physics_world::update_depsgraph,
    /*depends_on_time*/ depends_on_time,
    /*depends_on_normals*/ nullptr,
    /*foreach_ID_link*/ foreach_ID_link,
    /*foreach_tex_link*/ nullptr,
    /*free_runtime_data*/ nullptr,
    /*panel_register*/ panel_register,
    /*blend_write*/ nullptr,
    /*blend_read*/ nullptr,
    /*foreach_cache*/ nullptr,
    /*foreach_working_space_color*/ nullptr,
};

}  // namespace blender
