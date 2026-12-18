/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include "quad_remesh.hh"

#include "BKE_attribute.hh"
#include "BKE_context.hh"
#include "BKE_mesh.hh"
#include "BKE_object.hh"
#include "BKE_object_types.hh"
#include "BKE_paint.hh"
#include "BKE_paint_bvh.hh"

#include "DNA_object_types.h"

#include "DEG_depsgraph_query.hh"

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
    if (BKE_sculpt_multires_active(CTX_data_scene(C), &object)) {
      error = "The active Multires grids cannot be captured as a regular mesh";
      return false;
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
