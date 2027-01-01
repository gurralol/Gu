/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Resolve a visible mesh region to immutable paint texels before touching any canvas. */

#include "BKE_attribute.hh"
#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_library.hh"
#include "BKE_lib_id.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_mesh.hh"
#include "BKE_object.hh"
#include "BLI_array.hh"
#include "BLI_listbase.hh"
#include "BLI_map.hh"
#include "BLI_math_vector.hh"
#include "BLI_set.hh"
#include "DEG_depsgraph_query.hh"
#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"
#include "IMB_imbuf_types.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_types.hh"

#include "paint_native_region.hh"
#include "paint_native_path.hh"

namespace blender {
namespace {

enum RegionMode { Face, Element, Island, Slot, BakedID };

/* Each stack may reuse a packed map across effects. Never silently choose between
 * independent bakes of the same role. Read all tiles before staging any edits. */
struct IDSelection {
  const char *role = nullptr;
  float value = 0;
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool{BKE_image_pool_new(),
                                                                  BKE_image_pool_free};

  const float4 *pixels(const MaterialPaintData &stack, int tile) const
  {
    Image *source = nullptr;
    for (const PaintStackItem &item : stack.items) {
      if (item.kind == PAINT_STACK_TARGET && STREQ(item.role, role)) {
        if (!item.image || (source && source != item.image)) {
          return nullptr;
        }
        source = item.image;
      }
    }
    if (!source || !BKE_image_has_packedfile(source) || !BKE_image_get_tile(source, tile)) {
      return nullptr;
    }
    ImageUser user = {};
    user.tile = tile;
    const ImBuf *buf = BKE_image_pool_acquire_ibuf(source, &user, pool.get());
    if (!buf || buf->x != stack.resolution || buf->y != stack.resolution || buf->channels != 4) {
      return nullptr;
    }
    return reinterpret_cast<const float4 *>(buf->float_buffer.data);
  }
};

/* Match the original island tool's six decimal places, independent of edge winding. */
static bool shared_uv(const int2 a, const int2 b, const Span<int> verts, const Span<float2> uv)
{
  const auto same = [&](const int i, const int j) {
    return std::round(double(uv[i].x) * 1e6) == std::round(double(uv[j].x) * 1e6) &&
           std::round(double(uv[i].y) * 1e6) == std::round(double(uv[j].y) * 1e6);
  };
  return verts[a.x] == verts[b.x] ? same(a.x, b.x) && same(a.y, b.y) :
                                    same(a.x, b.y) && same(a.y, b.x);
}

static Array<bool> select_faces(const Mesh &mesh,
                                const Span<float2> uv,
                                const Span<bool> visible,
                                const VArray<int> &slots,
                                const int seed,
                                const RegionMode mode)
{
  Array<bool> selected(mesh.faces_num, false);
  selected[seed] = true;
  if (mode == Face) {
    return selected;
  }
  if (mode == BakedID) {
    selected.as_mutable_span().copy_from(visible);
    return selected;
  }
  if (mode == Slot) {
    for (const int face : mesh.faces().index_range()) {
      selected[face] = visible[face] && slots[face] == slots[seed];
    }
    return selected;
  }
  const OffsetIndices faces = mesh.faces();
  const Span<int> edges = mesh.corner_edges();
  const Span<int> verts = mesh.corner_verts();
  Array<Vector<int, 2>> adjacent(mesh.edges_num);
  for (const int face : faces.index_range()) {
    if (visible[face]) {
      for (const int corner : faces[face]) {
        adjacent[edges[corner]].append(corner);
      }
    }
  }
  const Span<int> owners = mesh.corner_to_face_map();
  const auto ends = [&](const int corner) {
    const IndexRange face = faces[owners[corner]];
    return int2(corner, corner == face.last() ? face.first() : corner + 1);
  };
  Vector<int> visit = {seed};
  while (!visit.is_empty()) {
    for (const int corner : faces[visit.pop_last()]) {
      for (const int other : adjacent[edges[corner]]) {
        const int next = owners[other];
        if (!selected[next] && (mode == Element || shared_uv(ends(corner), ends(other), verts, uv))) {
          selected[next] = true;
          visit.append(next);
        }
      }
    }
  }
  return selected;
}

static const char *rasterize(const Mesh &mesh,
                             const Span<float2> uv,
                             const Span<Material *> materials,
                             const Span<bool> selected,
                             const IDSelection &ids,
                             const NativeSurfacePath *path,
                             const bool replace,
                             int64_t &limit,
                             PaintRegion &region)
{
  const MaterialPaintData &stack = region.material->native_paint;
  Image *image = bke::material_paint::active_image(stack);
  const int size = stack.resolution;
  if (!image || size <= 0 || size > 8192) {
    return "Select an unlocked paint canvas on each texture set";
  }
  const Span<int3> tris = mesh.corner_tris();
  const Span<int> faces = mesh.corner_tri_faces();
  Array<uint8_t> seen(path ? 0 : int64_t(size) * size);
  const bool stamping = path && !path->stamp.placements.is_empty();
  const bool decal = path && path->decal && !path->stencil;
  if (decal && (size > 4096 || !STREQ(image->colorspace_settings.name, "sRGB"))) {
    return "Choose an sRGB paint canvas up to 4096 for decals";
  }
  Array<float3> colors(decal ? int64_t(size) * size : 0);
  Array<float> coverage(path && !stamping ? int64_t(size) * size : 0);
  for (const ImageTile &tile : image->tiles) {
    seen.fill(0);
    coverage.fill(0);
    const int number = tile.tile_number;
    const float4 *map = ids.role ? ids.pixels(stack, number) : nullptr;
    if (ids.role && !map) {
      return "Each texture set needs one packed float ID map covering every tile";
    }
    const double2 origin((number - 1001) % 10, (number - 1001) / 10);
    for (const int i : tris.index_range()) {
      const int face = faces[i];
      if (materials[face] != region.material || (!replace && !selected[face])) {
        continue;
      }
      const auto point = [&](const int corner) {
        return (double2(uv[corner]) - origin) * size - 0.5;
      };
      const double2 a = point(tris[i].x), b = point(tris[i].y), c = point(tris[i].z);
      const double2 u = b - a, v = c - a;
      const double det = u.x * v.y - u.y * v.x;
      if (!std::isfinite(det)) {
        return "Invalid region UV coordinates";
      }
      if (std::abs(det) < 1e-10) {
        continue;
      }
      float3 base{}, edge_u{}, edge_v{}, normal{}, tangent{}, bitangent{};
      if (path) {
        const int3 tri = tris[i];
        const Span<int> verts = mesh.corner_verts();
        base = path->positions[verts[tri.x]];
        edge_u = path->positions[verts[tri.y]] - base;
        edge_v = path->positions[verts[tri.z]] - base;
        normal = math::normalize(math::cross(edge_u, edge_v));
        if (stamping) {
          const float3 du = (float(v.y) * edge_u - float(u.y) * edge_v) / float(det);
          const float3 dv = (float(u.x) * edge_v - float(v.x) * edge_u) / float(det);
          tangent = math::normalize(du);
          bitangent = math::cross(normal, tangent);
          if (math::dot(dv, bitangent) < 0) {
            bitangent = -bitangent;
          }
        }
      }
      const double2 lo = math::min(a, math::min(b, c));
      const double2 hi = math::max(a, math::max(b, c));
      const int2 start(math::clamp(math::ceil(lo), double2(0), double2(size)));
      const int2 end(math::clamp(math::floor(hi) + 1.0, double2(0), double2(size)));
      for (int y = start.y; y < end.y; y++) {
        for (int x = start.x; x < end.x; x++) {
          const double2 d = double2(x, y) - a;
          const double p = (d.x * v.y - d.y * v.x) / det;
          const double q = (u.x * d.y - u.y * d.x) / det;
          if (std::min({p, q, 1 - p - q}) < -1e-7) {
            continue;
          }
          const int index = y * size + x;
          if (path) {
            const float3 world = base + float(p) * edge_u + float(q) * edge_v;
            if (stamping) {
              const double3 position = double3(base) + p * double3(edge_u) + q * double3(edge_v);
              const auto sample = path->stamp.sample(position, normal, tangent, bitangent);
              if (sample.alpha > 0) {
                if (--limit < 0) {
                  return "Split material stamps into smaller layers";
                }
                region.fill.append(float4(x, y, number, sample.alpha));
                region.samples.append(sample);
              }
            }
            else if (path->decal) {
              const float4 value = path->projection ? path->sample_projection(world, normal) :
                                                      path->sample_decal(world, normal);
              if (value.w > coverage[index]) {
                coverage[index] = value.w;
                if (decal) {
                  colors[index] = value.xyz();
                }
              }
            }
            else {
              coverage[index] = std::max(coverage[index], path->coverage(world, normal, face));
            }
            continue;
          }
          uint8_t &flags = seen[index];
          const bool match = !map || (map[index].w > 0 && map[index].x == ids.value);
          flags |= replace ? 1 : 0;
          flags |= match && selected[face] ? 2 : 0;
        }
      }
    }
    if (path) {
      for (const int64_t i : coverage.index_range()) {
        if (coverage[i] > 0) {
          if (--limit < 0) {
            return "Split the surface stroke into smaller paths";
          }
          region.fill.append(float4(i % size, i / size, number, coverage[i]));
          if (decal) {
            region.colors.append(colors[i]);
          }
        }
      }
      continue;
    }
    /* Store each contiguous row interval once, independent of face order and overlap. */
    for (const int flag : {1, 2}) {
      if (flag == 1 && !replace) {
        continue;
      }
      Vector<float4> &runs = flag == 1 ? region.clear : region.fill;
      for (int y = 0; y < size; y++) {
        for (int x = 0; x < size;) {
          if (!(seen[y * size + x] & flag)) {
            x++;
            continue;
          }
          const int start = x++;
          while (x < size && (seen[y * size + x] & flag)) {
            x++;
          }
          if (--limit < 0) {
            return "Split the fill into smaller regions";
          }
          runs.append(float4(start, y, number, x - start));
        }
      }
    }
  }
  return !ids.role && region.fill.is_empty() ? "Selected region has no covered paint texels" : nullptr;
}
}  // namespace

const char *native_region_resolve(bContext *C,
                                  wmOperator &op,
                                  Object &object,
                                  int64_t limit,
                                  Vector<PaintRegion> &regions)
{
  if (object.type != OB_MESH) {
    return "Select a UV mesh";
  }
  const Mesh &original = *id_cast<Mesh *>(object.data);
  const Object *evaluated = DEG_get_evaluated(CTX_data_ensure_evaluated_depsgraph(C), &object);
  const Mesh *mesh = evaluated ? BKE_object_get_evaluated_mesh(evaluated) : nullptr;
  int seed = RNA_int_get(op.ptr, "region_face");
  if (!mesh || mesh->faces_num != original.faces_num || mesh->verts_num != original.verts_num ||
      seed < 0 || seed >= mesh->faces_num)
  {
    return "Pick a face on a mesh with unchanged topology";
  }
  const auto attributes = mesh->attributes();
  const auto uv = attributes.lookup<float2>(mesh->active_uv_map_name(), bke::AttrDomain::Corner);
  if (!uv || !uv.varray.is_span()) {
    return "Select the paint UV map";
  }
  const auto slots = *attributes.lookup_or_default<int>("material_index", bke::AttrDomain::Face, 0);
  const auto hidden = *original.attributes().lookup_or_default<bool>(".hide_poly", bke::AttrDomain::Face, false);
  const bool is_path = RNA_enum_get(op.ptr, "path_tool") != 0;
  const bool sets = !is_path && RNA_boolean_get(op.ptr, "region_sets");
  const Material *active = BKE_object_material_get(&object, object.actcol);
  Array<Material *> materials(mesh->faces_num, nullptr);
  Array<bool> visible(mesh->faces_num, false);
  for (const int face : mesh->faces().index_range()) {
    const int slot = slots[face];
    if (hidden[face] || slot < 0 || slot >= object.totcol) {
      continue;
    }
    Material *mat = BKE_object_material_get(&object, slot + 1);
    if (mat && (sets || mat == active)) {
      visible[face] = true;
      materials[face] = mat;
    }
  }
  if (RNA_enum_get(op.ptr, "path_tool") == 5) {
    for (const int face : visible.index_range()) {
      if (visible[face]) {
        seed = face;
        break;
      }
    }
  }
  if (!visible[seed]) {
    return "Pick a visible face of the current texture set";
  }
  const Span<float2> coords = uv.varray.get_internal_span();
  const RegionMode mode = RegionMode(RNA_enum_get(op.ptr, "region_mode"));
  Array<bool> selected = select_faces(*mesh, coords, visible, slots, seed, is_path ? BakedID : mode);
  NativeSurfacePath path;
  if (is_path) {
    if (const char *error = path.prepare(op, *evaluated, *mesh, visible)) {
      return error;
    }
    if (path.decal) {
      const int uid = RNA_int_get(op.ptr, "path_image");
      Image *image = uid ? id_cast<Image *>(BKE_libblock_find_session_uid(CTX_data_main(C), ID_IM, uid)) :
                           nullptr;
      if (const char *error = path.read_image(image)) {
        return error;
      }
    }
    else if (path.stamp.placements.is_empty()) {
      path.build_bounds(0, path.segments.size());
    }
  }
  IDSelection ids;
  if (!is_path && mode == BakedID) {
    ids.role = RNA_enum_get(op.ptr, "region_id_role") ? "OBJECT_ID" : "MATERIAL_ID";
    float2 hit;
    RNA_float_get_array(op.ptr, "region_uv", hit);
    if (!(hit.x >= 0 && hit.x < 10 && hit.y >= 0 && hit.y < 100)) {
      return "Pick a texel on an available tile";
    }
    const MaterialPaintData &stack = materials[seed]->native_paint;
    const int size = stack.resolution;
    const float4 *map = ids.pixels(stack, 1001 + int(hit.x) + 10 * int(hit.y));
    if (!map || size <= 0 || size > 8192) {
      return "Pick a set with a unique packed float ID map";
    }
    const int2 xy = math::min(int2((hit - math::floor(hit)) * size), int2(size - 1));
    const float4 sample = map[xy.y * size + xy.x];
    if (!(sample.w > 0) || !std::isfinite(sample.x)) {
      return "Pick a covered texel of the ID map";
    }
    ids.value = sample.x;
  }
  bool matched = false;
  Set<Material *> owners;
  Set<Image *> images;
  for (const int face : selected.index_range()) {
    Material *mat = materials[face];
    if (!selected[face] || !owners.add(mat)) {
      continue;
    }
    Image *canvas = bke::material_paint::active_image(mat->native_paint);
    if (!canvas) {
      return "Select an unlocked paint canvas on each texture set";
    }
    if (!mat->native_paint.version || !ID_IS_EDITABLE(mat) || ID_IS_OVERRIDE_LIBRARY(mat) ||
        !images.add(canvas))
    {
      return "Choose independent editable native paint sets";
    }
    regions.append(PaintRegion{mat, {}, {}, {}, {}, {}});
    PaintRegion &region = regions.last();
    if (const char *error = rasterize(*mesh, coords, materials, selected, ids, is_path ? &path : nullptr,
                                      RNA_boolean_get(op.ptr, "region_replace"), limit, region))
    {
      return error;
    }
    region.recipe = std::move(path.recipe);
    matched |= !region.fill.is_empty();
    if (region.fill.is_empty() && region.clear.is_empty()) {
      regions.remove_last();
    }
  }
  return matched ? nullptr : "No visible texels match the picked ID";
}

void native_region_properties(wmOperatorType *ot)
{
  native_path_properties(ot);
  static const EnumPropertyItem modes[] = {
      {Face, "FACE", 0, "Face", "Picked polygon"},
      {Element, "ELEMENT", 0, "Connected Element", "Visible edge-connected polygons"},
      {Island, "ISLAND", 0, "UV Island", "Stop at UV splits"},
      {BakedID, "ID", 0, "Baked ID", "Match the picked ID across visible faces"},
      {Slot, "MATERIAL", 0, "Material", "Visible polygons in the picked material slot"},
      {0, nullptr, 0, nullptr, nullptr},
  };
  static const EnumPropertyItem roles[] = {
      {0, "MATERIAL_ID", 0, "Material ID", ""},
      {1, "OBJECT_ID", 0, "Object ID", ""},
      {0, nullptr, 0, nullptr, nullptr},
  };
  RNA_def_enum(ot->srna, "region_id_role", roles, 0, "ID Map", "");
  RNA_def_float_vector(ot->srna, "region_uv", 2, nullptr, -FLT_MAX, FLT_MAX, "UV", "", 0, 1);
  RNA_def_enum(ot->srna, "region_mode", modes, Face, "Region", "");
  RNA_def_int(ot->srna, "region_face", -1, -1, INT_MAX, "Seed Face", "", -1, INT_MAX);
  RNA_def_boolean(ot->srna, "region_sets", false, "Across Texture Sets", "");
  RNA_def_boolean(ot->srna, "region_replace", false, "Replace Visible Coverage", "");
}
}  // namespace blender
