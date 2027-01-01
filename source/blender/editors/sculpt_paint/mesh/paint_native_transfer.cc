/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edsculpt
 * Resample every canvas of a copied native paint stack, for a new resolution, other UVs or
 * another mesh. The operator only changes materials without fake user that were copied for it.
 */

#include <algorithm>

#include "BLI_array.hh"
#include "BLI_index_mask.hh"
#include "BLI_kdopbvh.hh"
#include "BLI_listbase.hh"
#include "BLI_map.hh"
#include "BLI_math_geom_c.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_vector.hh"
#include "BLI_set.hh"
#include "BLI_string_utf8.hh"
#include "BLI_task.hh"
#include "BLI_vector.hh"

#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_mesh_types.h"
#include "DNA_object_types.h"

#include "BKE_attribute.hh"
#include "BKE_bvhutils.hh"
#include "BKE_context.hh"
#include "BKE_idprop.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_library.hh"
#include "BKE_main.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_mesh.hh"
#include "BKE_object.hh"
#include "BKE_report.hh"

#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_build.hh"
#include "DEG_depsgraph_query.hh"

#include "IMB_colormanagement.hh"
#include "IMB_imbuf_types.hh"
#include "IMB_partial_update.hh"

#include "RNA_access.hh"
#include "RNA_define.hh"

#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"

namespace blender {
namespace {

constexpr char history_key[] = "_gu_native_dabs";

struct Texel {
  float2 uv;
  /** Triangle of the source, or -1 where no paint was found. */
  int tri = -1;
};

/** Where each texel of a tile reads its paint. Empty reads the same place. */
using Texels = Array<Texel>;

/** All tiles of an image, for reading. */
class Source {
  Image &image_;
  Map<int, ImBuf *> tiles_;

 public:
  explicit Source(Image &image) : image_(image)
  {
    for (const ImageTile &tile : image.tiles) {
      ImageUser user;
      BKE_imageuser_default(&user);
      user.tile = tile.tile_number;
      ImBuf *ibuf = BKE_image_acquire_ibuf(&image, &user, nullptr);
      if (ibuf) {
        tiles_.add(image.source == IMA_SRC_TILED ? tile.tile_number : 1001, ibuf);
      }
    }
  }
  ~Source()
  {
    for (ImBuf *ibuf : tiles_.values()) {
      BKE_image_release_ibuf(&image_, ibuf, nullptr);
    }
  }
  bool valid(const int size) const
  {
    return tiles_.size() == BLI_listbase_count(&image_.tiles) &&
           std::all_of(tiles_.values().begin(), tiles_.values().end(), [&](const ImBuf *ibuf) {
             return ibuf->x == size && ibuf->y == size && ibuf->channels == 4 &&
                    (ibuf->float_data() || ibuf->byte_data());
           });
  }
  bool floating() const
  {
    return (*tiles_.values().begin())->float_data() != nullptr;
  }
  const ImBuf *find(const int2 tile) const
  {
    if (tile.x < 0 || tile.x > 9 || tile.y < 0) {
      return nullptr;
    }
    return tiles_.lookup_default(1001 + tile.x + tile.y * 10, nullptr);
  }
  /** Premultiplied bilinear sample inside one tile. */
  static float4 sample(const ImBuf &ibuf, const float2 uv)
  {
    const float2 position = uv * float2(ibuf.x, ibuf.y) - 0.5f;
    const float2 low = math::floor(position);
    const float2 blend = position - low;
    float4 result(0.0f);
    for (const int i : IndexRange(4)) {
      const float weight = (i & 1 ? blend.x : 1.0f - blend.x) *
                           (i >> 1 ? blend.y : 1.0f - blend.y);
      if (weight <= 1e-5f) {
        continue;
      }
      const int x = std::clamp(int(low.x) + (i & 1), 0, ibuf.x - 1);
      const int y = std::clamp(int(low.y) + (i >> 1), 0, ibuf.y - 1);
      const int64_t index = (int64_t(y) * ibuf.x + x) * 4;
      if (const float *pixels = ibuf.float_data()) {
        result += float4(pixels + index) * weight;
      }
      else {
        const uchar *p = ibuf.byte_data() + index;
        const float4 color = float4(p[0], p[1], p[2], p[3]) / 255.0f;
        result += float4(color.xyz() * color.w, color.w) * weight;
      }
    }
    return result;
  }
};

/** Average the area that a texel covers in the source, so that shrinking does not skip detail. */
void resample_tile(const Source &source,
                   const Texels &texels,
                   const int tile,
                   const int from_size,
                   const float4 &fill,
                   ImBuf &to)
{
  const int size = to.x;
  const float2 origin((tile - 1001) % 10, (tile - 1001) / 10);
  float *floats = to.float_data() ? to.float_data_for_write() : nullptr;
  uchar *bytes = floats ? nullptr : to.byte_data_for_write();
  const auto texel = [&](const int x, const int y) {
    if (texels.is_empty()) {
      return Texel{origin + (float2(x, y) + 0.5f) / size, 0};
    }
    return texels[int64_t(y) * size + x];
  };
  const auto step = [&](const Texel &center, const int2 a, const int2 b) {
    if (texels.is_empty()) {
      return float2(0.0f);
    }
    for (const int2 other : {a, b}) {
      if (other.x < 0 || other.y < 0 || other.x >= size || other.y >= size) {
        continue;
      }
      const Texel next = texel(other.x, other.y);
      const float2 delta = other == a ? next.uv - center.uv : center.uv - next.uv;
      /* Neighbors on another UV island are far away. */
      if (next.tri != -1 && math::length(delta) * from_size < 12.0f) {
        return delta;
      }
    }
    return float2(0.0f);
  };
  threading::parallel_for(IndexRange(size), 16, [&](const IndexRange rows) {
    for (const int y : rows) {
      for (const int x : IndexRange(size)) {
        const Texel center = texel(x, y);
        float4 color = fill;
        const int2 from_tile = int2(math::floor(center.uv));
        const ImBuf *from = center.tri == -1 ? nullptr : source.find(from_tile);
        if (from) {
          float2 dx(1.0f / size, 0.0f), dy(0.0f, 1.0f / size);
          if (!texels.is_empty()) {
            dx = step(center, {x + 1, y}, {x - 1, y});
            dy = step(center, {x, y + 1}, {x, y - 1});
          }
          const float2 local = center.uv - float2(from_tile);
          const int nx = std::clamp(int(std::ceil(math::length(dx) * from->x - 0.01f)), 1, 16);
          const int ny = std::clamp(int(std::ceil(math::length(dy) * from->x - 0.01f)), 1, 16);
          color = float4(0.0f);
          for (const int j : IndexRange(ny)) {
            for (const int i : IndexRange(nx)) {
              color += Source::sample(*from,
                                      local + dx * ((i + 0.5f) / nx - 0.5f) +
                                          dy * ((j + 0.5f) / ny - 0.5f));
            }
          }
          color /= float(nx * ny);
        }
        const int64_t index = (int64_t(y) * size + x) * 4;
        if (floats) {
          std::copy_n(&color.x, 4, floats + index);
        }
        else {
          const float4 straight = color.w > 1e-5f ? float4(color.xyz() / color.w, color.w) :
                                                    float4(0.0f);
          for (const int c : IndexRange(4)) {
            bytes[index + c] = uchar(std::clamp(straight[c], 0.0f, 1.0f) * 255.0f + 0.5f);
          }
        }
      }
    }
  });
}

/** The surface of one object that carries the paint, or receives it. */
struct Surface {
  const Mesh *mesh;
  float4x4 transform;
  Span<float3> positions;
  Span<int> corner_verts;
  Span<int3> tris;
  Span<int> tri_faces;
  VArraySpan<float2> uv;
  Array<bool> faces;

  Surface(const Object &ob, const Mesh &mesh, const StringRef uv_map, const Span<const Material *> materials)
      : mesh(&mesh),
        transform(ob.object_to_world()),
        positions(mesh.vert_positions()),
        corner_verts(mesh.corner_verts()),
        tris(mesh.corner_tris()),
        tri_faces(mesh.corner_tri_faces()),
        uv(*mesh.attributes().lookup<float2>(uv_map, bke::AttrDomain::Corner)),
        faces(mesh.faces_num, false)
  {
    const VArray<int> slots = *mesh.attributes().lookup_or_default<int>(
        "material_index", bke::AttrDomain::Face, 0);
    for (const int face : faces.index_range()) {
      const int slot = std::clamp(slots[face], 0, std::max(0, ob.totcol - 1));
      faces[face] = materials.contains(
          BKE_object_material_get(const_cast<Object *>(&ob), slot + 1));
    }
  }

  float3 point(const int tri, const int corner) const
  {
    return math::transform_point(transform, positions[corner_verts[tris[tri][corner]]]);
  }
};

bool same_topology(const Mesh &a, const Mesh &b)
{
  return a.verts_num == b.verts_num && a.faces_num == b.faces_num &&
         a.corners_num == b.corners_num &&
         std::equal(a.face_offsets().begin(), a.face_offsets().end(), b.face_offsets().begin()) &&
         std::equal(a.corner_verts().begin(), a.corner_verts().end(), b.corner_verts().begin());
}

struct Fragment {
  int64_t index;
  int tri;
  float3 weights;
};

/** Texel centers inside the UV triangles of the faces that receive paint. */
Vector<Fragment> rasterize(const Surface &surface, const int tile, const int size)
{
  Vector<Fragment> result;
  const float2 origin((tile - 1001) % 10, (tile - 1001) / 10);
  for (const int tri : surface.tris.index_range()) {
    if (!surface.faces[surface.tri_faces[tri]]) {
      continue;
    }
    float2 p[3];
    for (const int i : IndexRange(3)) {
      p[i] = (surface.uv[surface.tris[tri][i]] - origin) * float(size) - 0.5f;
    }
    const float2 e1 = p[1] - p[0], e2 = p[2] - p[0];
    const double area = double(e1.x) * e2.y - double(e1.y) * e2.x;
    if (std::abs(area) < 1e-9) {
      continue;
    }
    const float2 low = math::min(math::min(p[0], p[1]), p[2]);
    const float2 high = math::max(math::max(p[0], p[1]), p[2]);
    if (high.x < 0 || high.y < 0 || low.x > size - 1 || low.y > size - 1) {
      continue;
    }
    const int2 first = math::max(int2(0), int2(math::ceil(low)));
    const int2 last = math::min(int2(size - 1), int2(math::floor(high)));
    for (int y = first.y; y <= last.y; y++) {
      for (int x = first.x; x <= last.x; x++) {
        const float2 d = float2(x, y) - p[0];
        const double b = (double(d.x) * e2.y - double(d.y) * e2.x) / area;
        const double c = (double(e1.x) * d.y - double(e1.y) * d.x) / area;
        if (b >= -1e-6 && c >= -1e-6 && b + c <= 1 + 1e-6) {
          result.append({int64_t(y) * size + x, tri, float3(1 - b - c, b, c)});
        }
      }
    }
  }
  return result;
}

struct NearestData {
  const Surface &surface;
  Span<float3> points;
  float3 normal;
};

/** Nearest front side, so that thin parts do not take paint from behind. */
void nearest_front(void *userdata, const int index, const float co[3], BVHTreeNearest *nearest)
{
  const NearestData &data = *static_cast<const NearestData *>(userdata);
  const float3 *p = &data.points[int64_t(index) * 3];
  const float3 normal = math::cross(p[1] - p[0], p[2] - p[0]);
  if (math::dot(normal, data.normal) <= 0.0f) {
    return;
  }
  float3 closest;
  closest_on_tri_to_point_v3(closest, co, p[0], p[1], p[2]);
  const float distance = math::distance_squared(closest, float3(co));
  if (distance < nearest->dist_sq) {
    nearest->index = index;
    nearest->dist_sq = distance;
    copy_v3_v3(nearest->co, closest);
  }
}

/** Repeat the border of the islands, because rendering also reads the texels around them. */
void pad(Texels &texels, const int size, const int steps)
{
  Vector<int64_t> border;
  const auto neighbors = [&](const int64_t i, const auto &fn) {
    const int x = i % size, y = i / size;
    for (const int2 o : {int2(1, 0), int2(-1, 0), int2(0, 1), int2(0, -1)}) {
      if (x + o.x >= 0 && y + o.y >= 0 && x + o.x < size && y + o.y < size) {
        fn(i + o.x + int64_t(o.y) * size);
      }
    }
  };
  for (const int64_t i : texels.index_range()) {
    if (texels[i].tri >= 0) {
      border.append(i);
    }
  }
  for ([[maybe_unused]] const int step : IndexRange(steps)) {
    Vector<int64_t> next;
    for (const int64_t i : border) {
      neighbors(i, [&](const int64_t other) {
        /* Missed texels inside the islands stay empty. */
        if (texels[other].tri == -1 && texels[other].uv.x == 0.0f) {
          texels[other] = texels[i];
          next.append(other);
        }
      });
    }
    border = std::move(next);
  }
}

/** Marks texels that belong to the surface but found no paint. */
const float2 missed_uv(-1.0f);

Texels surface_texels(const Surface &from,
                      const Surface &to,
                      const BVHTree *tree,
                      const Span<float3> points,
                      const float distance,
                      const int tile,
                      const int size)
{
  Texels texels(int64_t(size) * size, Texel{float2(0.0f), -1});
  const Vector<Fragment> fragments = rasterize(to, tile, size);
  Array<Texel> found(fragments.size());
  threading::parallel_for(fragments.index_range(), 512, [&](const IndexRange range) {
    for (const int64_t i : range) {
      const Fragment &fragment = fragments[i];
      int tri = fragment.tri;
      float3 weights = fragment.weights;
      if (tree) {
        const float3 p[3] = {to.point(tri, 0), to.point(tri, 1), to.point(tri, 2)};
        const float3 position = p[0] * weights.x + p[1] * weights.y + p[2] * weights.z;
        NearestData data{from, points, math::cross(p[1] - p[0], p[2] - p[0])};
        BVHTreeNearest nearest;
        nearest.index = -1;
        nearest.dist_sq = distance * distance;
        BLI_bvhtree_find_nearest(tree, position, &nearest, nearest_front, &data);
        tri = nearest.index;
        if (tri != -1) {
          const float3 *q = &points[int64_t(tri) * 3];
          interp_weights_tri_v3(weights, q[0], q[1], q[2], nearest.co);
        }
      }
      if (tri == -1 || !from.faces[from.tri_faces[tri]]) {
        found[i] = {missed_uv, -1};
        continue;
      }
      const int3 &corners = from.tris[tri];
      found[i] = {from.uv[corners[0]] * weights.x + from.uv[corners[1]] * weights.y +
                      from.uv[corners[2]] * weights.z,
                  tri};
    }
  });
  for (const int64_t i : fragments.index_range()) {
    Texel &texel = texels[fragments[i].index];
    if (found[i].tri != -1 || texel.tri == -1) {
      texel = found[i];
    }
  }
  return texels;
}

Image *recorded_base(const Image &image)
{
  const IDProperty *history = IDP_GetPropertyFromGroup_null(image.id.properties, history_key);
  const IDProperty *base = history && history->type == IDP_GROUP ?
                               IDP_GetPropertyFromGroup_null(history, "base") :
                               nullptr;
  ID *id = base && base->type == IDP_ID ? IDP_ID_get(base) : nullptr;
  return id && GS(id->name) == ID_IM ? id_cast<Image *>(id) : nullptr;
}

const char *resample(Main &main,
                     const MaterialPaintData &stack,
                     Image &source_image,
                     const int from_size,
                     const bool white,
                     const Span<int> tiles,
                     const Map<int, Texels> &texels,
                     Image *&result)
{
  if (ID_IS_LINKED(&source_image) || BKE_image_is_multiview(&source_image)) {
    return "Paint canvases must be local images with one view";
  }
  const Source source(source_image);
  if (!source.valid(from_size)) {
    return "Restore missing paint canvases first";
  }
  const float4 fill(white ? 1.0f : 0.0f);
  if (const char *error = bke::material_paint::create_canvas(
          main,
          stack,
          source_image.id.name + 2,
          source.floating(),
          IMB_colormanagement_space_name_is_data(source_image.colorspace_settings.name),
          fill,
          result,
          tiles))
  {
    return error;
  }
  STRNCPY_UTF8(result->colorspace_settings.name, source_image.colorspace_settings.name);
  for (const ImageTile &tile : result->tiles) {
    ImageUser user;
    BKE_imageuser_default(&user);
    user.tile = tile.tile_number;
    ImBuf *to = BKE_image_acquire_ibuf(result, &user, nullptr);
    if (!to) {
      return "Not enough memory for the new canvases";
    }
    static const Texels same;
    resample_tile(source,
                  texels.is_empty() ? same : texels.lookup(tile.tile_number),
                  tile.tile_number,
                  from_size,
                  fill,
                  *to);
    IMB_partial_update_mark_full(to);
    IMB_mark_dirty(to);
    BKE_image_release_ibuf(result, to, nullptr);
  }
  result->alpha_mode = source_image.alpha_mode;
  return BKE_image_memorypack(result) ? nullptr : "Could not pack the new canvases";
}

/** Replace all canvases. Recorded strokes stay editable when only the size changes. */
const char *resample_stack(Main &main,
                           Material &material,
                           const int from_size,
                           const Span<int> tiles,
                           const Map<int, Texels> &texels)
{
  MaterialPaintData &stack = material.native_paint;
  Map<Image *, Image *> images;
  const auto convert = [&](Image &image, const bool white) -> const char * {
    if (images.contains(&image)) {
      return nullptr;
    }
    Image *result = nullptr;
    const char *error = resample(
        main, stack, image, from_size, white, tiles, texels, result);
    if (result) {
      images.add_new(&image, result);
    }
    return error;
  };
  for (const PaintStackItem &item : stack.items) {
    if (!item.image || !native_follows_tiles(item) || images.contains(item.image)) {
      continue;
    }
    const bool white = native_starts_white(stack, item);
    if (const char *error = convert(*item.image, white)) {
      return error;
    }
    Image *result = images.lookup(item.image);
    if (item.image->id.properties) {
      result->id.properties = IDP_CopyProperty(item.image->id.properties);
    }
    Image *base = recorded_base(*item.image);
    bool recorded = false;
    if (base && texels.is_empty()) {
      if (const char *error = convert(*base, white)) {
        return error;
      }
      recorded = native_resize_records(
          stack, item, *base, *images.lookup(base), *result, from_size, stack.resolution);
    }
    if (IDProperty *props = result->id.properties) {
      const auto discard = [&](const StringRef key) {
        if (IDProperty *prop = IDP_GetPropertyFromGroup_null(props, key)) {
          IDP_FreeFromGroup(props, prop);
        }
      };
      if (!recorded) {
        discard(history_key);
      }
      if (!texels.is_empty()) {
        /* Handles of marks refer to faces and UVs of the previous surface. */
        for (const char *key : {"_gu_native_stamp", "_gu_native_clone", "_gu_native_clone_source"}) {
          discard(key);
        }
      }
    }
  }
  for (PaintStackItem &item : stack.items) {
    if (item.image && native_follows_tiles(item)) {
      Image *result = images.lookup(item.image);
      id_us_min(&item.image->id);
      id_us_plus(&result->id);
      item.image = result;
    }
  }
  Set<Image *> kept;
  for (const PaintStackItem &item : stack.items) {
    for (Image *image = item.image; image && kept.add(image);) {
      image = recorded_base(*image);
    }
  }
  /* The sources belong to the copy, so nothing else needs them. */
  Set<ID *> unused;
  for (const auto item : images.items()) {
    id_us_min(&item.value->id);
    const std::string name = item.key->id.name + 2;
    unused.add(&item.key->id);
    BKE_id_rename(main, item.key->id, name + ".previous");
    BKE_id_rename(main, item.value->id, name);
    if (!kept.contains(item.value)) {
      unused.add(&item.value->id);
    }
  }
  BKE_id_multi_delete(&main, unused);
  return nullptr;
}

wmOperatorStatus resample_exec(bContext *C, wmOperator *op)
{
  Main &main = *CTX_data_main(C);
  const auto fail = [&](const char *error) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  };
  const auto find_material = [&](const char *prop) {
    return id_cast<Material *>(
        BKE_libblock_find_name(&main, ID_MA, RNA_string_get(op->ptr, prop).c_str()));
  };
  Material *material = find_material("material");
  Material *original = find_material("original");
  if (!material || !original || material == original || !ID_IS_EDITABLE(material) ||
      !material->native_paint.version || bke::material_paint::validate(material->native_paint))
  {
    return fail("Copy the painted material first");
  }
  MaterialPaintData &stack = material->native_paint;
  for (const PaintStackItem &item : original->native_paint.items) {
    for (const PaintStackItem &copy : stack.items) {
      if (item.image && item.image == copy.image) {
        return fail("Copy the painted material first");
      }
    }
  }
  const int from_size = stack.resolution;
  const int size = RNA_int_get(op->ptr, "resolution");
  Vector<int> tiles;
  if (const char *error = native_parse_tiles(RNA_string_get(op->ptr, "tiles"), tiles)) {
    return fail(error);
  }
  if (tiles.is_empty()) {
    tiles = bke::material_paint::tile_numbers(stack);
  }

  Map<int, Texels> texels;
  const std::string from_name = RNA_string_get(op->ptr, "source");
  if (!from_name.empty()) {
    Object *from_ob = id_cast<Object *>(BKE_libblock_find_name(&main, ID_OB, from_name.c_str()));
    Object *to_ob = CTX_data_active_object(C);
    if (!from_ob || !to_ob || from_ob->type != OB_MESH || to_ob->type != OB_MESH) {
      return fail("Choose two mesh objects");
    }
    Depsgraph *depsgraph = CTX_data_ensure_evaluated_depsgraph(C);
    const Object *from_eval = DEG_get_evaluated(depsgraph, from_ob);
    const Object *to_eval = DEG_get_evaluated(depsgraph, to_ob);
    const Mesh *from_mesh = BKE_object_get_evaluated_mesh(from_eval);
    const Mesh *to_mesh = BKE_object_get_evaluated_mesh(to_eval);
    if (!from_mesh || !to_mesh) {
      return fail("Show both objects in the scene first");
    }
    bool matching = same_topology(*from_mesh, *to_mesh);
    if (!matching) {
      const Mesh *from_orig = id_cast<const Mesh *>(from_ob->data);
      const Mesh *to_orig = id_cast<const Mesh *>(to_ob->data);
      if (same_topology(*from_orig, *to_orig)) {
        from_mesh = from_orig;
        to_mesh = to_orig;
        matching = true;
      }
    }
    const std::string from_uv = RNA_string_get(op->ptr, "source_uv");
    const std::string to_uv = RNA_string_get(op->ptr, "target_uv");
    if (!from_mesh->uv_map_names().contains(from_uv) || !to_mesh->uv_map_names().contains(to_uv)) {
      return fail("Both meshes need a UV map");
    }
    /* The original objects know the materials that were just assigned. */
    const Surface from(*from_ob, *from_mesh, from_uv, {material, original});
    const Surface to(*to_ob, *to_mesh, to_uv, {material});
    Array<float3> points;
    std::unique_ptr<BVHTree, BVHTreeDeleter> tree;
    if (!matching) {
      points.reinitialize(from.tris.size() * 3);
      tree.reset(BLI_bvhtree_new(from.tris.size(), 0.0f, 2, 6));
      for (const int tri : from.tris.index_range()) {
        for (const int i : IndexRange(3)) {
          points[tri * 3 + i] = math::transform_point(
              from_eval->object_to_world(),
              from.positions[from.corner_verts[from.tris[tri][i]]]);
        }
        if (from.faces[from.tri_faces[tri]]) {
          BLI_bvhtree_insert(tree.get(), tri, points[tri * 3], 3);
        }
      }
      BLI_bvhtree_balance(tree.get());
    }
    const Vector<int> painted = bke::material_paint::tile_numbers(stack);
    const auto tile_at = [](const float2 uv) {
      const int2 tile = int2(math::floor(uv));
      return tile.x < 0 || tile.x > 9 || tile.y < 0 ? 0 : 1001 + tile.x + tile.y * 10;
    };
    int64_t covered = 0, missed = 0;
    Map<int, Vector<int64_t>> gaps;
    for (const int tile : tiles) {
      Texels map = surface_texels(
          from, to, tree.get(), points, RNA_float_get(op->ptr, "distance"), tile, size);
      for (const int64_t i : map.index_range()) {
        Texel &texel = map[i];
        if (texel.tri != -1 && !painted.contains(tile_at(texel.uv))) {
          texel = {missed_uv, -1};
        }
        covered += texel.tri != -1;
        if (texel.tri == -1 && texel.uv.x < 0.0f) {
          missed++;
          gaps.lookup_or_add_default(tile).append(i);
        }
      }
      pad(map, size, std::max(4, size / 256));
      texels.add_new(tile, std::move(map));
    }
    if (!covered) {
      return fail("No paint is close enough. Place the objects on top of each other first");
    }
    const std::string guide = RNA_string_get(op->ptr, "guide");
    if (missed && !guide.empty()) {
      MaterialPaintData layout;
      layout.resolution = size;
      const float black[4] = {0, 0, 0, 1};
      Image *image = nullptr;
      if (const char *error = bke::material_paint::create_canvas(
              main, layout, guide.c_str(), false, true, black, image, tiles))
      {
        return fail(error);
      }
      for (const auto item : gaps.items()) {
        ImageUser user;
        BKE_imageuser_default(&user);
        user.tile = item.key;
        ImBuf *ibuf = BKE_image_acquire_ibuf(image, &user, nullptr);
        if (ibuf) {
          uchar *pixels = ibuf->byte_data_for_write();
          for (const int64_t i : item.value) {
            std::fill_n(pixels + i * 4, 4, uchar(255));
          }
          IMB_partial_update_mark_full(ibuf);
          IMB_mark_dirty(ibuf);
        }
        BKE_image_release_ibuf(image, ibuf, nullptr);
      }
      BKE_image_memorypack(image);
      IDPropertyTemplate value{};
      value.d = double(missed) / double(missed + covered);
      IDP_AddToGroup(IDP_EnsureProperties(&image->id), IDP_New(IDP_DOUBLE, &value, "missed"));
    }
  }

  stack.resolution = size;
  if (const char *error = resample_stack(main, *material, from_size, tiles, texels)) {
    return fail(error);
  }
  DEG_relations_tag_update(&main);
  BKE_texpaint_slot_refresh_cache(CTX_data_scene(C), material, CTX_data_active_object(C));
  DEG_id_tag_update(&material->id, ID_RECALC_SHADING);
  WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, material);
  return OPERATOR_FINISHED;
}

}  // namespace

void PAINT_OT_native_resample(wmOperatorType *ot)
{
  ot->name = "Resample Paint";
  ot->idname = "PAINT_OT_native_resample";
  ot->description = "Convert every canvas of a copied material to another size, UV map or mesh";
  ot->exec = resample_exec;
  ot->flag = OPTYPE_REGISTER | OPTYPE_UNDO | OPTYPE_INTERNAL;
  RNA_def_string(ot->srna, "material", nullptr, MAX_ID_NAME - 2, "Material", "The copy to change");
  RNA_def_string(ot->srna, "original", nullptr, MAX_ID_NAME - 2, "Original", "The painted material");
  RNA_def_int(ot->srna, "resolution", 2048, 1, 8192, "Resolution", "", 32, 8192);
  RNA_def_string(ot->srna, "tiles", nullptr, 1024, "Tiles", "UDIM numbers. Empty keeps them");
  RNA_def_string(ot->srna,
                 "source",
                 nullptr,
                 MAX_ID_NAME - 2,
                 "Source",
                 "Object with the paint. Empty keeps the UVs");
  RNA_def_string(ot->srna, "source_uv", nullptr, 256, "Source UV Map", "");
  RNA_def_string(ot->srna, "target_uv", nullptr, 256, "Target UV Map", "");
  RNA_def_float_distance(
      ot->srna, "distance", 0.05f, 0.0f, 1e6f, "Distance", "Largest gap between the surfaces", 0, 100);
  RNA_def_string(ot->srna,
                 "guide",
                 nullptr,
                 MAX_ID_NAME - 2,
                 "Guide",
                 "Name for an image that marks where no paint was found");
  native_forget_options(ot);
}

}  // namespace blender
