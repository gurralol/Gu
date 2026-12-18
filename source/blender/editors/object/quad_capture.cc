/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include <climits>

#include "quad_remesh.hh"

#include "BLI_array.hh"

#include "BKE_attribute.hh"
#include "BKE_context.hh"
#include "BKE_mesh.hh"
#include "BKE_modifier.hh"
#include "BKE_object.hh"
#include "BKE_object_types.hh"
#include "BKE_paint.hh"
#include "BKE_paint_bvh.hh"
#include "BKE_subdiv_ccg.hh"

#include "DNA_modifier_types.h"
#include "DNA_object_types.h"

#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_query.hh"

#include "MOD_quad_remesh.hh"

#include "object_intern.hh"
#include "quad_modifier.hh"

namespace blender::ed::object::quad {

static bool capture_mesh(const Mesh &mesh,
                         const Span<float3> positions,
                         Surface &surface,
                         std::string &error)
{
  if (mesh.faces_num == 0 || positions.size() != mesh.verts_num) {
    error = "No matching mesh surface is available";
    return false;
  }

  /* Keep hidden faces. Visibility is a sculpt selection aid and must not cut
   * holes in the copy. A polygon's triangles inherit the same Face Set. */
  const Span<int3> tris = mesh.corner_tris();
  const Span<int> faces = mesh.corner_tri_faces();
  const VArray<int> sets = *mesh.attributes().lookup_or_default<int>(
      ".sculpt_face_set", bke::AttrDomain::Face, 0);
  surface.positions.assign(positions.begin(), positions.end());
  surface.triangles.resize(tris.size());
  bke::mesh::vert_tris_from_corner_tris(mesh.corner_verts(), tris, MutableSpan(surface.triangles));
  surface.groups.resize(tris.size());
  for (const int i : tris.index_range()) {
    surface.groups[i] = sets[faces[i]];
  }
  return true;
}

bool capture_input(bContext *C,
                   Object &object,
                   QuadRemeshModifierData &data,
                   Surface &surface,
                   std::string &error)
{
  Depsgraph *graph = CTX_data_ensure_evaluated_depsgraph(C);
  auto *eval = reinterpret_cast<QuadRemeshModifierData *>(
      BKE_modifier_get_evaluated(graph, &object, &data.modifier));
  if (!eval || eval == &data || eval->capture) {
    error = "Quad Remesh input is unavailable";
    return false;
  }

  /* Do not read the final evaluated object. The snapshot must precede our own
   * saved result and everything below it, even when the modifier is hidden. */
  struct Request {
    Surface &surface;
    std::string &error;
    bool captured = false;
  } request{surface, error};
  QuadRemeshCapture capture{&request, [](void *user_data, const Mesh &input) {
                             auto &request = *static_cast<Request *>(user_data);
                             request.captured = capture_mesh(
                                 input, input.vert_positions(), request.surface, request.error);
                           }};
  const ModifierMode mode = eval->modifier.mode;
  eval->modifier.mode &= ~eModifierMode_DisableTemporary;
  eval->capture = &capture;
  object_force_modifier_bind_simple_options(graph, &object, &data.modifier);
  eval->capture = nullptr;
  eval->modifier.mode = mode;
  DEG_id_tag_update(&object.id, ID_RECALC_GEOMETRY);
  if (!request.captured && error.empty()) {
    error = "No mesh reached Quad Remesh in the modifier stack";
  }
  return request.captured;
}

static bool capture_grids(const Mesh &base,
                          const SubdivCCG &grids,
                          Surface &surface,
                          std::string &error)
{
  const CCGKey key = BKE_subdiv_ccg_key_top_level(grids);
  const int size = key.grid_size;
  const int64_t samples = int64_t(grids.grids_num) * key.grid_area;
  const int64_t triangles = int64_t(grids.grids_num) * (size - 1) * (size - 1) * 2;
  if (size < 2 || grids.grids_num == 0 || grids.grids_num != base.corners_num ||
      grids.faces.size() != base.faces_num || grids.positions.size() != samples)
  {
    error = "Multires grids do not match the sculpt base mesh";
    return false;
  }
  if (samples > INT_MAX || triangles > INT_MAX) {
    error = "Lower the Multires sculpt level to reduce the size of the snapshot";
    return false;
  }

  /* Grid samples are duplicated at face centers, edges and corners. Share
   * only topological duplicates, never spatial neighbors on a nearby fold. */
  Array<int> indices(samples, -1);
  surface.positions.reserve(samples);
  SubdivCCGNeighbors neighbors;
  for (const int i : indices.index_range()) {
    if (indices[i] != -1) {
      continue;
    }
    const int vertex = int(surface.positions.size());
    indices[i] = vertex;
    surface.positions.push_back(grids.positions[i]);
    const SubdivCCGCoord coord = SubdivCCGCoord::from_index(key, i);
    if (coord.x == 0 || coord.y == 0 || coord.x == size - 1 || coord.y == size - 1) {
      BKE_subdiv_ccg_neighbor_coords_get(grids, coord, true, neighbors);
      for (const SubdivCCGCoord duplicate : neighbors.duplicates()) {
        indices[duplicate.to_index(key)] = vertex;
      }
    }
  }

  const VArray<int> sets = *base.attributes().lookup_or_default<int>(
      ".sculpt_face_set", bke::AttrDomain::Face, 0);
  surface.triangles.reserve(triangles);
  surface.groups.reserve(triangles);
  for (const int grid : grids.grid_to_face_map.index_range()) {
    const int group = sets[grids.grid_to_face_map[grid]];
    for (int y = 0; y < size - 1; ++y) {
      for (int x = 0; x < size - 1; ++x) {
        /* Same diagonal and clockwise grid ordering as create_tri_index_grids. */
        const int i = bke::ccg::grid_xy_to_vert(key, grid, x, y);
        const int a = indices[i], b = indices[i + 1];
        const int c = indices[i + size + 1], d = indices[i + size];
        surface.triangles.emplace_back(a, c, b);
        surface.triangles.emplace_back(a, d, c);
        surface.groups.push_back(group);
        surface.groups.push_back(group);
      }
    }
  }
  return true;
}

bool capture(bContext *C, Object &object, Surface &surface, std::string &error)
{
  surface = {};
  error.clear();
  if (object.type != OB_MESH || !ELEM(object.mode, OB_MODE_OBJECT, OB_MODE_SCULPT)) {
    error = "Select a mesh in Object Mode or Sculpt Mode";
    return false;
  }
  if (const SculptSession *ss = object.runtime->sculpt_session) {
    if (ss->bm) {
      error = "Turn off Dyntopo before quad remeshing";
      return false;
    }
    if (ss->cache || ss->filter_cache || ss->expand_cache) {
      error = "Finish the active sculpt operation before quad remeshing";
      return false;
    }
  }

  Depsgraph *depsgraph = CTX_data_ensure_evaluated_depsgraph(C);
  if (object.mode == OB_MODE_SCULPT) {
    const SculptSession *ss = object.runtime->sculpt_session;
    const MultiresModifierData *multires = BKE_sculpt_multires_active(CTX_data_scene(C), &object);
    const SubdivCCG *grids = ss ? ss->subdiv_ccg : nullptr;
    if (multires || grids) {
      /* A regular evaluated mesh can be just the cage in Sculpt Mode.
       * Read the already displaced grids at the current sculpt level. */
      if (!grids || (multires && grids->level != multires->sculptlvl)) {
        error = "The current Multires sculpt level is unavailable";
        return false;
      }
      return capture_grids(*id_cast<const Mesh *>(object.data), *grids, surface, error);
    }
    /* Use the same positions as the sculpt brushes. These include the visible
     * layer mix, even if the latest completed stroke has not been stored yet. */
    const bke::pbvh::Tree *tree = bke::object::pbvh_get(object);
    if (tree && tree->type() == bke::pbvh::Type::Mesh) {
      const Mesh &mesh = *id_cast<const Mesh *>(object.data);
      return capture_mesh(mesh, bke::pbvh::vert_positions_eval(*depsgraph, object), surface, error);
    }
  }

  const Object *evaluated = DEG_get_evaluated(depsgraph, &object);
  const Mesh *mesh = BKE_object_get_evaluated_mesh(evaluated);
  if (!mesh) {
    error = "No evaluated mesh is available";
    return false;
  }
  return capture_mesh(*mesh, mesh->vert_positions(), surface, error);
}

}  // namespace blender::ed::object::quad
