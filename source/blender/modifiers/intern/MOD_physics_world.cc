/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup modifiers
 *
 * Feeds physics bodies (their meshes, pins and attachments), colliders and force fields to the
 * XPBD solver in `SIM_xpbd_world.hh`, and stores the result in Blender's point cache.
 */

#include <algorithm>
#include <cmath>
#include <cstring>
#include <iterator>
#include <limits>
#include <memory>
#include <numeric>
#include <optional>

#include "BLI_array.hh"
#include "BLI_listbase.hh"
#include "BLI_math_matrix_c.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_vector_c.hh"
#include "BLI_math_vector.hh"
#include "BLI_rand_c.hh"
#include "BLI_set.hh"
#include "BLI_time.hh"

#include "BKE_action.hh"
#include "BKE_anim_data.hh"
#include "BKE_attribute.hh"
#include "BKE_attribute_legacy_convert.hh"
#include "BKE_armature_jiggle.hh"
#include "BKE_collection.hh"
#include "BKE_collision.h"
#include "BKE_curves.h"
#include "BKE_curves.hh"
#include "BKE_geometry_set.hh"
#include "BKE_groom_preview.hh"
#include "BKE_deform.hh"
#include "BKE_effect.h"
#include "BKE_lib_id.hh"
#include "BKE_mesh_types.hh"
#include "BKE_mesh.hh"
#include "BKE_mesh.h"
#include "BKE_mesh_runtime.hh"
#include "BKE_physics_attachment_preview.hh"
#include "BKE_idprop.hh"
#include "BKE_modifier.hh"
#include "BKE_object.hh"
#include "BKE_object_types.hh"
#include "BKE_pointcache.h"
#include "BKE_rigidbody.h"
#include "BKE_scene.hh"
#include "BKE_scene_runtime.hh"
#include "BLI_string.hh"
#include "BKE_unit.hh"
#include "DEG_depsgraph_build.hh"
#include "DEG_depsgraph_physics.hh"
#include "DEG_depsgraph_query.hh"
#include "DEG_physics_mesh.hh"
#include "DNA_action_types.h"
#include "DNA_anim_types.h"
#include "DNA_armature_types.h"
#include "DNA_cloth_types.h"
#include "DNA_constraint_types.h"
#include "DNA_curves_types.h"
#include "DNA_meshdata_types.h"
#include "DNA_object_force_types.h"
#include "DNA_object_types.h"
#include "DNA_rigidbody_types.h"
#include "DNA_scene_types.h"
#include "GEO_mesh_tetrahedra.hh"
#include "MEM_guardedalloc.h"
#include "MOD_physics_world.hh"
#include "MOD_liquid.hh"
#include "MOD_tetrahedral_collision.hh"
#include "SIM_xpbd_world.hh"

namespace blender::physics_world {

namespace collision = tetrahedral_collision;
namespace contact = xpbd::contact;

static xpbd::MaterialProperty material_property(const Mesh &mesh,
                                                const char *group_name,
                                                const double base,
                                                const double full_weight)
{
  xpbd::MaterialProperty result{base, {}};
  if (!group_name[0]) {
    return result;
  }
  const int group = BKE_id_defgroup_name_index(&mesh.id, group_name);
  if (group >= 0) {
    const Span<MDeformVert> vertices = mesh.deform_verts();
    if (base != full_weight) {
      result.per_vertex.reinitialize(vertices.size());
    }
    result.weights.reinitialize(vertices.size());
    for (const int i : vertices.index_range()) {
      const double weight = std::clamp(BKE_defvert_find_weight(&vertices[i], group), 0.0f, 1.0f);
      result.weights[i] = float(weight);
      if (base != full_weight) {
        result.per_vertex[i] = std::lerp(base, full_weight, weight);
      }
    }
  }
  return result;
}

/* Force fields are recorded at each frame like pins and colliders, so a replay pushes the body
 * exactly as the first run did. Blender's own field code evaluates the recorded copies. */
namespace force_fields {

/** One field object as it was at a recorded frame. */
struct Field final : xpbd::FieldRecord {
  PartDeflect settings;
  /* Blender reads the transform of point, plane and line fields through an object. This is a
   * private stand-in for the evaluated field object, which doesn't outlive its frame. */
  bke::ObjectRuntime runtime;
  Object object;

  Field(const PartDeflect &pd, const float4x4 &object_to_world) : settings(without_ids(pd))
  {
    runtime.object_to_world = object_to_world;
    object.runtime = &runtime;
  }
  Field(const Field &) = delete;
  Field &operator=(const Field &) = delete;

  bool matches(const PartDeflect &pd, const float4x4 &object_to_world) const
  {
    const PartDeflect other = without_ids(pd);
    return runtime.object_to_world == object_to_world &&
           std::memcmp(&settings, &other, sizeof(PartDeflect)) == 0;
  }

 private:
  /* Texture and flow source fields are not supported, and evaluated IDs may be freed. */
  static PartDeflect without_ids(const PartDeflect &pd)
  {
    PartDeflect result = pd;
    result.tex = nullptr;
    result.f_source = nullptr;
    return result;
  }
};

/** Every field acts at full strength, like Blender's default field weights. */
static EffectorWeights full_weights()
{
  EffectorWeights weights{};
  std::fill(std::begin(weights.weight), std::end(weights.weight), 1.0f);
  weights.global_gravity = 1.0f;
  return weights;
}

/** The checks #BKE_effectors_create makes for fields that move points. */
static bool is_relevant(const PartDeflect &pd)
{
  if (pd.forcefield == PFIELD_NULL || !(pd.flag & PFIELD_DO_LOCATION)) {
    return false;
  }
  if (pd.forcefield == PFIELD_TEXTURE) {
    return pd.tex != nullptr && pd.f_strength != 0.0f;
  }
  if (pd.f_strength != 0.0f || pd.f_noise > 0.0f || pd.f_flow != 0.0f) {
    return true;
  }
  switch (pd.forcefield) {
    case PFIELD_VORTEX:
      return pd.shape != PFIELD_SHAPE_POINT;
    case PFIELD_DRAG:
      return pd.f_damp != 0.0f;
    default:
      return false;
  }
}

/**
 * Record the scene's force fields, keyed by the field object's session UID. A field that did
 * not change keeps its earlier record.
 */
static xpbd::Fields sample(const ModifierEvalContext &ctx,
                           const xpbd::Fields &known,
                           bool &r_unsupported)
{
  xpbd::Fields result;
  const ListBaseT<EffectorRelation> *relations = DEG_get_effector_relations(ctx.depsgraph,
                                                                            nullptr);
  if (!relations) {
    return result;
  }
  for (const EffectorRelation &relation : *relations) {
    if (relation.psys) {
      /* Particle systems that act as fields need their particles at every recorded frame. */
      r_unsupported = true;
      continue;
    }
    const Object *object = DEG_get_evaluated(ctx.depsgraph, relation.ob);
    if (object == ctx.object || !object->pd || !is_relevant(*object->pd)) {
      continue;
    }
    const PartDeflect &pd = *object->pd;
    if (ELEM(pd.forcefield, PFIELD_GUIDE, PFIELD_BOID)) {
      /* These steer particles. They don't push other bodies. */
      continue;
    }
    if (ELEM(pd.shape, PFIELD_SHAPE_SURFACE, PFIELD_SHAPE_POINTS) ||
        ELEM(pd.forcefield, PFIELD_TEXTURE, PFIELD_FLUIDFLOW))
    {
      r_unsupported = true;
      continue;
    }
    const unsigned int id = DEG_get_original(object)->id.session_uid;
    const auto found = known.find(id);
    /* Every record in the history was made here. */
    if (found != known.end() &&
        static_cast<const Field &>(*found->second).matches(pd, object->object_to_world()))
    {
      result.emplace(id, found->second);
      continue;
    }
    result.emplace(id, std::make_shared<const Field>(pd, object->object_to_world()));
  }
  return result;
}

/** Blender's field evaluation of the records of one frame. */
class Evaluator final : public xpbd::FieldEvaluator {
  Vector<EffectorCache> caches_;
  ListBaseT<EffectorCache> list_ = {nullptr, nullptr};
  EffectorWeights weights_ = full_weights();
  double meters_per_unit_;

 public:
  Evaluator(const xpbd::Fields &fields,
            Depsgraph *depsgraph,
            Scene *scene,
            const double meters_per_unit)
      : meters_per_unit_(meters_per_unit)
  {
    caches_.reserve(fields.size());
    for (const auto &item : fields) {
      const Field &field = static_cast<const Field &>(*item.second);
      EffectorCache cache{};
      cache.depsgraph = depsgraph;
      cache.scene = scene;
      cache.ob = const_cast<Object *>(&field.object);
      cache.pd = const_cast<PartDeflect *>(&field.settings);
      cache.frame = -1;
      caches_.append(cache);
    }
    /* The reserved storage doesn't move, so the list can link its elements. */
    for (EffectorCache &cache : caches_) {
      BLI_addtail(&list_, &cache);
    }
  }

  /* The part of a field that acts along surfaces is Blender's wind force, set by the field's
   * Wind Factor. The solver presses it on the faces that meet the air. */
  bool evaluate(const Span<double3> positions,
                const Span<double3> velocities,
                const uint32_t tick,
                MutableSpan<double3> r_body,
                MutableSpan<double3> r_air) override
  {
    for (EffectorCache &cache : caches_) {
      cache.rng = BLI_rng_new(uint32_t(cache.pd->seed) + tick);
    }
    bool has_air = false;
    for (const int vertex : positions.index_range()) {
      /* Blender's fields work in scene units per second, as for particles of unit mass. */
      float3 location(positions[vertex] / meters_per_unit_);
      float3 velocity(velocities[vertex] / meters_per_unit_);
      EffectedPoint point{};
      point.loc = location;
      point.vel = velocity;
      point.index = vertex;
      point.vel_to_sec = 1.0f;
      point.vel_to_frame = 1.0f;
      point.charge = 1.0f;
      float3 force(0.0f);
      float3 wind_force(0.0f);
      BKE_effectors_apply(&list_, nullptr, &weights_, &point, force, wind_force, nullptr);
      r_body[vertex] = double3(force) * meters_per_unit_;
      r_air[vertex] = double3(wind_force) * meters_per_unit_;
      has_air = has_air || !math::is_zero(wind_force);
    }
    for (EffectorCache &cache : caches_) {
      BLI_rng_free(cache.rng);
      cache.rng = nullptr;
    }
    return has_air;
  }
};

}  // namespace force_fields

/** An attachment of a body, before it is bound to a surface. */
static xpbd::PatchSettings patch_settings(const PhysicsAttachment &a)
{
  return {a.patch_stiffness, a.patch_falloff, a.break_force, a.release_time};
}

struct AttachmentSpec {
  xpbd::PatchSettings patch;
  /** The attached vertices, in the body's own indices. */
  Vector<int> points;
  /** The session UID of the target body's object. */
  unsigned int target;
  double strength;
  double max_distance;
  int attachment_index = -1;
  int control = -1;
  double2 bend = double2(1);
  std::string name;
  double bone_position = 1.0;
  bool surface_slide = false;
  bool pivot = false;
  int guide = -1;
  bool routed = false;
  double eyelet_smoothness = 0.0;
  bool unrestricted = false;
  Vector<float2> bend_weights;
  double spring_strength = 2.0;
  double surface_smoothing = 0.0;
  Vector<float2> slide_weights;
  bool operator==(const AttachmentSpec &) const = default;
};

/** What a world body was built from, in the body's own vertex indices. */
struct BodyKey {
  /** The session UID of the body's original object. */
  unsigned int object;
  Vector<tetrahedralize::Cell> cells;
  /** The mesh triangles. Those that belong to no cell are cloth. */
  Array<int3> triangles;
  Array<xpbd::ClothFitTriangle> cloth_fit;
  const char *fit_warning = nullptr;
  /** Edges of no face or cell. */
  Vector<int2> strands;
  Vector<int> pins;
  contact::Surface surface;
  Vector<AttachmentSpec> attachments;
};

/** What a rigid member of a world was built from. */
struct RigidKey {
  unsigned int object;
  /** The rigid body settings, without runtime data. */
  RigidBodyOb settings;
  /** The mesh that the shape is made of and the object's bounds and scale. */
  Array<float3> positions;
  Array<int3> triangles;
  float3 bounds_min, bounds_max;
  float3 scale;
  /** In the vertices of the object's own mesh. */
  Vector<AttachmentSpec> attachments;

  bool operator==(const RigidKey &other) const
  {
    return this->object == other.object &&
           std::memcmp(&this->settings, &other.settings, sizeof(RigidBodyOb)) == 0 &&
           this->positions.as_span() == other.positions.as_span() &&
           this->triangles.as_span() == other.triangles.as_span() &&
           this->bounds_min == other.bounds_min && this->bounds_max == other.bounds_max &&
           /* Extracting scale from an animated rotation introduces float roundoff.
            * Rebuilding here would bind the attachments again on the moving frame. */
           math::almost_equal_relative(this->scale, other.scale, 1e-6f) &&
           this->attachments == other.attachments;
  }
};

/** What a joint between two rigid members was built from. */
struct JointKey {
  unsigned int object;
  RigidBodyCon settings;
  unsigned int first, second;
  float4x4 transform;

  bool operator==(const JointKey &other) const
  {
    return this->object == other.object &&
           std::memcmp(&this->settings, &other.settings, sizeof(RigidBodyCon)) == 0 &&
           this->first == other.first && this->second == other.second &&
           this->transform == other.transform;
  }
};

/** What the jiggle bones of a rig in a world were built from. */
struct JiggleKey {
  unsigned int object;
  Vector<std::string> bones;
  Vector<int> parents;
  Vector<bJiggleConstraint> settings;
  bool animated = false;
  Vector<Vector<AttachmentSpec>> attachments;
  Vector<float> lengths;
  float scale;

  bool operator==(const JiggleKey &other) const
  {
    return this->object == other.object && this->bones == other.bones &&
           this->attachments == other.attachments && this->parents == other.parents &&
           this->lengths == other.lengths && this->scale == other.scale &&
           this->settings.size() == other.settings.size() &&
           animated == other.animated &&
           (animated || std::memcmp(this->settings.data(),
                       other.settings.data(),
                       sizeof(bJiggleConstraint) * this->settings.size()) == 0);
  }
};

/**
 * The world of a soft body object. Its first body is the object itself, followed by the other
 * soft bodies that are set to simulate with it.
 */
struct RecordedRigid {
  Object *original;
  std::string bone;
  double radius, length;
  bool operator==(const RecordedRigid &) const = default;
};

struct RigidPreviewAnchor {
  int point, rigid;
  double3 local;
};

struct AttachmentPreview {
  Vector<xpbd::AttachmentPreviewAnchor> surface;
  Vector<RigidPreviewAnchor> rigid;

  int64_t size() const
  {
    return surface.size() + rigid.size();
  }
};

struct TetSoftbodyCache : xpbd::World {
  /* While previewing, keep production checkpoints and solver state untouched.
   * Only the preview may hold a reference to the other runtime. */
  bool preview = false;
  std::shared_ptr<TetSoftbodyCache> production;
  /* Runtime history belongs to one editable cache slot. */
  const PointCache *slot;
  int baked_input_identifier = 0;
  const char *invalidation_reason = "";
  std::shared_ptr<LiquidSource> liquid_source;
  unsigned int liquid_owner = 0;
  Array<float3> liquid_output;
  /** A baked take may be opened without a live world. */
  mutable std::unique_ptr<xpbd::DeviceSolver> replay_device;
  Array<int> liquid_ids;
  LiquidStats stats;
  Array<float3> wet_output;
  Vector<BodyKey> keys;
  Map<std::pair<unsigned int, int>, AttachmentPreview> preview_anchors;
  /** Published segments in world-space scene units. */
  Map<std::pair<unsigned int, int>, Vector<std::array<float3, 2>>> attachment_links;
  /** Surfaces whose connectivity changed during this run. Rebind at the start frame. */
  Set<unsigned int> invalid_collider_targets;
  Vector<RigidKey> rigid_keys;
  Vector<RecordedRigid> recorded_rigid;
  Vector<JointKey> joint_keys;
  Vector<JiggleKey> jiggle_keys;
  /** Each rigid member's object (session UID) and its world transform without scale, in scene
   * units, at the last evaluated time. */
  Vector<unsigned int> output_rigid_objects;
  /** Empty for a rigid body, the bone's name for a jiggle bone. */
  Vector<std::string> output_rigid_bones;
  Vector<float4x4> output_rigid;
  /**
   * What the members read: each body's object (session UID) and points, and each body's
   * positions in its own object's local space at the last evaluated time. Blender's point
   * cache stores the same frame for a shared world.
   */
  Vector<unsigned int> output_objects;
  Vector<float4x4> output_transforms;
  Vector<IndexRange> output_ranges;
  Array<float3> output;
  /* Open chain start, second vertex and continuous material edge coordinate; local guide. */
  Map<unsigned int, Vector<std::array<float3, 2>>> routed_paths;
  std::optional<double> output_time;
  /* Retain the last accepted state until this frame can be solved from its own inputs. */
  std::optional<int> rejected_volume_frame;
  float solve_ms = 0;
  GroupStatistics diagnostic_stats;
  Vector<DiagnosticLine> lines;
  unsigned int diagnostic_owner = 0;
};

/* The volume's cells, or none for a mesh without Tetrahedralize data, which is all cloth. */
static std::optional<Vector<tetrahedralize::Cell>> read_cells(const Mesh &mesh)
{
  const bke::AttributeAccessor attributes = mesh.attributes();
  if (!attributes.contains(tetrahedralize::cell_ab_attribute) &&
      !attributes.contains(tetrahedralize::cell_cd_attribute) &&
      !attributes.contains(tetrahedralize::center_attribute))
  {
    return Vector<tetrahedralize::Cell>();
  }
  return tetrahedralize::read_cells(mesh);
}

static Array<int3> mesh_triangles(const Mesh &mesh)
{
  const Span<int3> corner_tris = mesh.corner_tris();
  const Span<int> corner_verts = mesh.corner_verts();
  Array<int3> result(corner_tris.size());
  for (const int i : corner_tris.index_range()) {
    const int3 &tri = corner_tris[i];
    result[i] = int3(corner_verts[tri.x], corner_verts[tri.y], corner_verts[tri.z]);
  }
  return result;
}

static Array<double3> gather_pins(const Span<double3> positions, const Span<int> pins)
{
  Array<double3> result(pins.size());
  for (const int i : pins.index_range()) {
    result[i] = positions[pins[i]];
  }
  return result;
}

static const TetSoftbodyCache *group_runtime(const Scene &scene, const Object &object)
{
  const PhysicsGroup *group = BKE_scene_physics_group_for_object(scene, object);
  if (!group || !BKE_scene_physics_group_is_enabled(scene, *group)) {
    return nullptr;
  }
  const auto *slot = scene.runtime->physics_groups.lookup_ptr(group->identifier);
  return slot ? slot->get() : nullptr;
}

Span<std::array<float3, 2>> attachment_links(const Scene &scene,
                                            const Object &object,
                                            int attachment_index)
{
  const auto *cache = group_runtime(scene, object);
  if (cache && cache->output_time) {
    const auto *lines = cache->attachment_links.lookup_ptr(
        {DEG_get_original_id(&object.id)->session_uid, attachment_index});
    if (lines) {
      return *lines;
    }
  }
  return {};
}

int active_device(const Scene &scene, const int group_id)
{
  const auto *slot = scene.runtime->physics_groups.lookup_ptr(group_id);
  const TetSoftbodyCache *cache = slot ? slot->get() : nullptr;
  if (!cache || !cache->output_time || cache->history.empty()) {
    return PHYS_DEVICE_AUTO;
  }
  if (cache->device_solver || cache->liquid_device) {
    return PHYS_DEVICE_CUDA;
  }
  return cache->rigid_device && cache->rigid_device->executed && !cache->rigid_device->failed ?
             PHYS_DEVICE_CUDA : PHYS_DEVICE_CPU;
}

Span<DiagnosticLine> diagnostic_lines(const Scene &scene, const Object &object)
{
  const auto *cache = group_runtime(scene, object);
  if (!cache || !cache->output_time || !cache->diagnostics ||
      cache->diagnostic_owner != DEG_get_original_id(&object.id)->session_uid)
  {
    return {};
  }
  return cache->lines;
}

static void sample_diagnostics(TetSoftbodyCache &cache, const double unit)
{
  cache.lines.clear();
  cache.diagnostic_stats = {};
  if (!cache.diagnostics) {
    return;
  }
  GroupStatistics &stats = cache.diagnostic_stats;
  const auto &sim = cache.particles;
  const auto &x = sim.positions;
  const auto line = [&](const double3 &a, const double3 &b, const float4 color) {
    if (cache.lines.size() < 16384) {
      cache.lines.append({float3(a / unit), float3(b / unit), color});
    }
  };
  stats.unsettled_points = cache.residual_points.size();
  for (const int v : cache.residual_points) {
    line(x[v], x[v], float4(1, 0.1f, 0.8f, 1));
  }
  stats.attachment_force = cache.max_attachment_force;
  for (const auto &s : cache.contact_samples) {
    stats.peak_penetration = std::max(stats.peak_penetration, float(s.penetration * 1000));
    stats.peak_friction = std::max(stats.peak_friction, float(math::length(s.tangent) * 1000));
    line(s.point, s.point + s.normal * (0.01 + s.penetration), float4(0, 0.8f, 1, 1));
    if (!math::is_zero(s.tangent)) {
      line(s.point, s.point + s.tangent * 10.0, float4(1, 1, 0, 1));
    }
  }
  if (cache.rigid) {
    for (const int i : cache.rigid->members.index_range()) {
      const auto &body = cache.rigid->body(i);
      if (body.sleeping) {
        stats.sleeping_bodies++;
        line(body.state.position, body.state.position, float4(0.3f, 0.5f, 1, 1));
      }
    }
  }
  const auto edge = [&](const int i, const int j) {
    const double rest = math::distance(sim.rest[i], sim.rest[j]);
    if (rest > 1e-12) {
      const float strain = float(std::abs(math::distance(x[i], x[j]) / rest - 1.0));
      stats.peak_strain = std::max(stats.peak_strain, strain);
      if (strain > 0.1f) {
        line(x[i], x[j], float4(1, 0.4f, 0, 1));
      }
    }
  };
  for (const auto &body : cache.bodies) {
    for (const int2 &pair : body.strand_edges) {
      edge(pair.x, pair.y);
    }
    for (const int3 &face : body.shell_faces) {
      for (int i = 0; i < 3; i++) {
        edge(face[i], face[(i + 1) % 3]);
      }
    }
    if (body.volume) {
      for (const auto &tet : body.volume->cells) {
        const auto &[a, b, c, d] = tet.vertices;
        const double det = math::dot(x[b] - x[a], math::cross(x[c] - x[a], x[d] - x[a]));
        const bool flipped = det * tet.inverse_rest_determinant <= 0;
        stats.inverted_cells += flipped;
        for (int i = 0; i < 4; i++) {
          for (int j = i + 1; j < 4; j++) {
            edge(tet.vertices[i], tet.vertices[j]);
            if (flipped) {
              line(x[tet.vertices[i]], x[tet.vertices[j]], float4(1, 0, 0, 1));
            }
          }
        }
      }
    }
  }
  int64_t bytes = x.size() * (4 * sizeof(double3) + 2 * sizeof(double) + sizeof(int)) +
                  cache.output.size() * sizeof(float3) + cache.lines.size() * sizeof(DiagnosticLine);
  if (cache.liquid) {
    bytes += cache.liquid->state.positions.size() * (5 * sizeof(double3) + 2 * sizeof(float3));
  }
  for (const auto &body : cache.bodies) {
    if (body.volume) {
      bytes += body.volume->cells.size() * sizeof(xpbd::Tetrahedron);
    }
  }
  for (const auto &item : cache.history) {
    const auto &inputs = item.second;
    bytes += sizeof(inputs) + inputs.rigid.size() * sizeof(xpbd::RigidInputs) +
             inputs.links.size() * sizeof(xpbd::LinkControls) +
             inputs.joints.size() * sizeof(std::optional<xpbd::JointControls>);
    for (const auto &body : inputs.bodies) {
      bytes += sizeof(body) + (body.pins.size() + body.guides.size()) * sizeof(double3) +
               (body.pin_strengths.size() + body.pin_damping.size()) * sizeof(double);
    }
  }
  for (const auto &entry : cache.checkpoints) {
    const auto &state = entry.second;
    if (state.liquid) {
      bytes += 2 * state.liquid->positions.size() * sizeof(double3);
    }
    bytes += sizeof(state) + 2 * state.positions.size() * sizeof(double3) +
             state.sticking.size() * sizeof(int) + state.damage.size() * sizeof(double);
  }
  stats.state_kib = float(bytes / 1024.0);
}

GroupStatistics group_statistics(const Scene &scene, const int group_id)
{
  const auto *slot = scene.runtime->physics_groups.lookup_ptr(group_id);
  const TetSoftbodyCache *cache = slot ? slot->get() : nullptr;
  GroupStatistics result;
  if (!cache || !cache->output_time || cache->history.empty()) {
    return result;
  }
  result = cache->diagnostic_stats;
  result.checkpoint_count = int(cache->checkpoints.size());
  result.restored_frame = cache->last_checkpoint;
  result.invalidation_reason = cache->invalidation_reason;
  result.solve_ms = cache->solve_ms;
  result.particles = int(cache->particles.positions.size() + cache->liquid_output.size() / 2);
  result.rigid_bodies = cache->rigid ? int(cache->rigid->members.size()) : 0;
  result.embedded_points = int(cache->embeddings.size());
  for (const xpbd::Body &body : cache->bodies) {
    if (body.volume) {
      result.tetrahedra += int(body.volume->cells.size());
    }
    result.cloth_faces += int(body.shell_faces.size());
    result.strand_edges += int(body.strand_edges.size());
  }
  return result;
}

int active_device(const Object &object)
{
  Depsgraph *graph = DEG_get_depsgraph_by_id(object.id);
  if (!graph) {
    return PHYS_DEVICE_AUTO;
  }
  const Scene &scene = *DEG_get_evaluated_scene(graph);
  const PhysicsGroup *group = BKE_scene_physics_group_for_object(scene, object);
  return group ? active_device(scene, group->identifier) : PHYS_DEVICE_AUTO;
}
void free_runtime(void *runtime)
{
  MEM_delete(static_cast<TetSoftbodyCache *>(runtime));
}

/** The geometry of a body: a mesh, or hair curves whose points are strands. */
struct BodyGeometry {
  const Mesh *mesh = nullptr;
  const bke::CurvesGeometry *curves = nullptr;

  int points_num() const
  {
    return mesh ? mesh->verts_num : curves->points_num();
  }
  Span<float3> positions() const
  {
    return mesh ? mesh->vert_positions() : curves->positions();
  }
};

/* Look up the animation on the original ID. Evaluated IDs need not retain their actions.
 * Include drivers and NLA strips as well as the active action. */
static Set<std::string> animated_controls(const Object &object, const ModifierData &md)
{
  Set<std::string> paths;
  ID *id = DEG_get_original_id(const_cast<ID *>(&object.id));
  const std::string prefix = "modifiers[\"" + BLI_str_escape(md.name) + "\"].";
  BKE_fcurves_id_cb(id, [&](ID *, FCurve *curve) {
    if (!(curve->flag & FCURVE_MUTED) && curve->rna_path().startswith(prefix)) {
      paths.add(std::string(curve->rna_path().substr(prefix.size())));
    }
  });
  return paths;
}

/** One body of a world, read from its object and its soft body modifier. */
struct BodySource {
  bool has_sliding_volume() const
  {
    return !key.cells.is_empty() &&
           std::any_of(key.attachments.begin(), key.attachments.end(), [](const AttachmentSpec &a) {
             return a.surface_slide;
           });
  }

  const Object *object;
  BodyKey key;
  double3 rest_fiber = double3(0);
  double3x3 rest_transform = double3x3::identity();
  xpbd::BodySettings settings;
  std::optional<xpbd::SkinSettings> skin;
  /** World-space positions in meters at this time. */
  Array<double3> input;
  /** Pin strength per vertex, or -1 for vertices that no pin group holds. */
  Array<double> strengths;
  bool has_animated_input = false;
  bool kinematic_surface = false;
  /** Fully pinned points follow a driver or a bone. Otherwise they keep their input. */
  bool has_driver = false;
  /** Points held to their input, like the roots of hair. */
  Vector<int> held;
  xpbd::BodyInputs inputs;
};

/* Decide once per rebuild from the group's topology. Avoid changing
 * devices partway through playback based on transient load or timings.
 * Rigid coupling needs synchronous transfers and small solves favor CPU. */
static bool prefer_cuda(const Span<BodySource> sources)
{
  int64_t elements = 0;
  for (const BodySource &source : sources) {
    if (source.settings.plasticity.base > 0 ||
        !source.settings.plasticity.per_vertex.is_empty() || source.has_sliding_volume())
    {
      return false;
    }
    elements += source.key.cells.is_empty() ? source.key.triangles.size() :
                                              source.key.cells.size();
  }
  return elements >= 4096;
}

static unsigned int original_uid(const Object &object)
{
  return DEG_get_original_id(&object.id)->session_uid;
}

static std::optional<xpbd::SkinSettings> skin_settings(const TetrahedralSoftbodyModifierData &data)
{
  if (!data.use_skin) {
    return std::nullopt;
  }
  return xpbd::SkinSettings{
      data.skin_stretch_compliance, data.skin_bending_compliance, data.skin_shear};
}

/** Only flesh has a skin. */
static std::optional<xpbd::SkinSettings> skin_settings(const ModifierData &md)
{
  if (md.type != eModifierType_TetrahedralSoftbody) {
    return std::nullopt;
  }
  return skin_settings(reinterpret_cast<const TetrahedralSoftbodyModifierData &>(md));
}

/* Blender's default cloth stiffness (15 for tension, 0.5 for bending) gives the default cloth
 * compliances of a Tetrahedral Soft Body. */
constexpr double cloth_stretch_scale = 0.015;
constexpr double cloth_bending_scale = 50000.0;

/** What every physics body modifier has, read the same way whatever its type. */
struct ModifierSettings {
  collision::CollisionSettings collision;
  int collision_quality = 2;
  double distance_min = 0.0;
  double impulse_clamp = 0.0;
  double self_distance_min = 0.0;
  double self_friction = 0.0;
  double static_friction = 0.0;
  contact::Filter filter;
  double self_impulse_clamp = 0.0;
  int substeps = 8;
  /** A copy of this body deformed by its rig. Pins follow it instead of the body's mesh. */
  Object *driver_object = nullptr;
  const ListBaseT<PhysicsPinGroup> *pin_groups = nullptr;
  /** Pins whose strength is each vertex's weight, as Blender's cloth pins: a 1-based vertex group
   * index, or zero for none. */
  int weighted_pin_group = 0;
  const ListBaseT<PhysicsAttachment> *attachments = nullptr;
  PointCache *point_cache = nullptr;
};

template<typename Modifier>
static double sticking_threshold(const Modifier &data, const double sliding)
{
  return data.use_custom_static_friction ? std::max(double(data.static_friction), sliding) :
                                           1.25 * sliding;
}

template<typename Modifier>
static contact::Filter body_filter(const Modifier &data)
{
  return {0,
          data.collision_layers,
          data.collision_exclusion_group,
          data.collision_pair_object ? original_uid(*data.collision_pair_object) : 0,
          data.collision_pair_enabled != 0};
}

static ModifierSettings modifier_settings(const ModifierData &md)
{
  ModifierSettings result;
  if (md.type == eModifierType_TetrahedralSoftbody) {
    const auto &data = reinterpret_cast<const TetrahedralSoftbodyModifierData &>(md);
    result.collision.use_collision = data.use_collision != 0;
    result.collision.use_self_collision = data.use_self_collision != 0;
    result.collision.object_collision_group = data.vertex_group_object_collisions;
    result.collision.self_collision_group = data.vertex_group_self_collisions;
    result.collision.collection = data.collision_collection;
    result.collision_quality = data.collision_quality;
    result.distance_min = data.distance_min;
    result.impulse_clamp = data.impulse_clamp;
    result.self_distance_min = data.self_distance_min;
    result.self_friction = data.self_friction;
    result.filter = body_filter(data);
    result.static_friction = sticking_threshold(data, result.self_friction);
    result.self_impulse_clamp = data.self_impulse_clamp;
    result.substeps = data.substeps;
    result.driver_object = data.driver_object;
    result.pin_groups = &data.pin_groups;
    result.attachments = &data.attachments;
    result.point_cache = data.point_cache;
  }
  else if (md.type == eModifierType_Liquid) {
    const auto &data = reinterpret_cast<const LiquidModifierData &>(md);
    result.collision.use_collision = data.use_collision;
    result.filter = body_filter(data);
  }
  else if (md.type == eModifierType_Strand) {
    const auto &data = reinterpret_cast<const StrandModifierData &>(md);
    result.collision.use_collision = data.use_collision != 0;
    result.collision.use_self_collision = data.use_self_collision != 0;
    result.collision.object_collision_group = data.vertex_group_object_collisions;
    result.collision.self_collision_group = data.vertex_group_self_collisions;
    result.collision.collection = data.collision_collection;
    result.collision_quality = data.collision_quality;
    result.distance_min = data.distance_min;
    result.impulse_clamp = data.impulse_clamp;
    result.self_distance_min = data.self_distance_min;
    result.self_friction = data.self_friction;
    result.filter = body_filter(data);
    result.static_friction = sticking_threshold(data, result.self_friction);
    result.self_impulse_clamp = data.self_impulse_clamp;
    result.substeps = data.substeps;
    result.pin_groups = &data.pin_groups;
    result.attachments = &data.attachments;
    result.point_cache = data.point_cache;
  }
  else if (md.type == eModifierType_Cloth) {
    const auto &cloth = reinterpret_cast<const ClothModifierData &>(md);
    const ClothCollSettings &collision = *cloth.coll_parms;
    result.collision.use_collision = collision.flags & CLOTH_COLLSETTINGS_FLAG_ENABLED;
    result.collision.use_self_collision = collision.flags & CLOTH_COLLSETTINGS_FLAG_SELF;
    result.collision.collection = collision.group;
    result.collision_quality = collision.loop_count;
    result.distance_min = collision.epsilon;
    result.impulse_clamp = collision.clamp;
    result.self_distance_min = collision.selfepsilon;
    result.self_friction = collision.self_friction;
    result.filter = body_filter(cloth);
    result.filter.fabric_layer = cloth.sim_parms->fabric_layer;
    result.static_friction = sticking_threshold(cloth, result.self_friction);
    result.self_impulse_clamp = collision.self_clamp;
    result.substeps = cloth.sim_parms->stepsPerFrame;
    result.weighted_pin_group = cloth.sim_parms->vgroup_mass;
    result.attachments = &cloth.attachments;
    result.point_cache = cloth.point_cache;
  }
  return result;
}

/** The name of a 1-based vertex group index, as Blender's cloth stores its groups. */
static std::string vertex_group_name(const Mesh &mesh, const int index)
{
  const ListBaseT<bDeformGroup> *groups = BKE_id_defgroup_list_get(&mesh.id);
  const bDeformGroup *group = index > 0 && groups ?
                                  static_cast<const bDeformGroup *>(BLI_findlink(groups,
                                                                                 index - 1)) :
                                  nullptr;
  return group ? group->name : "";
}

/**
 * The material of a flesh body: its settings and tetrahedra. Faces and edges outside the
 * tetrahedra belong to the Cloth and Strand modifiers of other objects.
 */
static const char *read_flesh(const Mesh &mesh,
                              const TetrahedralSoftbodyModifierData &data,
                              const double meters_per_unit,
                              BodySource &r_body)
{
  r_body.settings = xpbd::BodySettings{
      material_property(mesh, data.vertex_group_density, data.density, data.density_max),
      material_property(
          mesh, data.vertex_group_shear, data.edge_compliance, data.shear_compliance_max),
      material_property(
          mesh, data.vertex_group_volume, data.volume_compliance, data.volume_compliance_max),
      material_property(mesh, data.vertex_group_damping, data.damping, data.damping_max),
      data.floor_height * meters_per_unit,
      data.floor_friction,
      data.use_floor != 0,
      std::clamp(data.iterations, 1, 32),
      /* Flesh has no cloth or strands. */
      {0.2, 0.001, 100000.0},
      {0.01, 0.0001, 1000.0, 0.0},
  };
  r_body.settings.plasticity = material_property(
      mesh, data.vertex_group_plasticity, data.plastic_rate, data.plastic_rate_max);
  r_body.settings.yield_strain = data.yield_strain;
  r_body.settings.recovery_rate = data.recovery_rate;
  r_body.settings.fiber_modulus = data.fiber_modulus;
  r_body.settings.fiber_direction = double3(float3(data.fiber_direction));
  r_body.inputs.contraction = data.fiber_contraction;
  if (data.use_activation) {
    r_body.inputs.contraction *= std::clamp(data.activation, 0.0f, 1.0f);
    r_body.settings.rise_time = data.activation_rise;
    r_body.settings.release_time = data.activation_release;
  }
  auto cells = read_cells(mesh);
  if (!cells) {
    return "Invalid tetrahedral connectivity";
  }
  r_body.key.cells = std::move(*cells);
  if (r_body.key.cells.is_empty()) {
    return mesh.faces_num > 0 ? "Expected tetrahedra: place Tetrahedralize above this modifier, "
                                "or use the Cloth modifier for a sheet" :
                                "Expected tetrahedra: place Tetrahedralize above this modifier, "
                                "or use the Strand modifier for strands";
  }
  if (data.use_activation) {
    if (const auto axes = mesh.attributes().lookup<float3>("muscle_fiber_axis", bke::AttrDomain::Point)) {
      const auto &cells = r_body.key.cells;
      r_body.settings.fiber_axes.reinitialize(cells.size());
      for (const int i : cells.index_range()) {
        double3 sum(0);
        for (const int v : cells[i]) {
          const double3 axis = math::normalize(double3(axes.varray[v]));
          if (std::isfinite(math::length_squared(axis))) {
            sum += math::dot(axis, sum) < 0 ? -axis : axis;
          }
        }
        /* An empty cell inherits the modifier direction, including animated changes. */
        r_body.settings.fiber_axes[i] = math::normalize(sum);
      }
    }
  }
  if (data.use_activation && !data.activation_regions.is_empty()) {
    /* Normalize only excess coverage, before averaging the four rest corners.
     * Retain weights on the body and only small scalar drives in frame history. */
    Array<double> coverage(mesh.verts_num, 0.0);
    Vector<Array<float>> weights;
    for (const MuscleRegion &region : data.activation_regions) {
      auto paint = material_property(mesh, region.vertex_group, 0, 0);
      for (const int v : paint.weights.index_range()) {
        coverage[v] += paint.weights[v];
      }
      weights.append(std::move(paint.weights));
      r_body.inputs.region_activation.append(std::clamp(double(region.activation), 0.0, 1.0));
    }
    const auto &cells = r_body.key.cells;
    for (const Array<float> &paint : weights) {
      Array<float> influence(cells.size(), 0.0f);
      if (!paint.is_empty()) {
        for (const int i : cells.index_range()) {
          for (const int v : cells[i]) {
            influence[i] += float(0.25 * paint[v] / std::max(1.0, coverage[v]));
          }
        }
      }
      r_body.settings.region_weights.append(std::move(influence));
    }
  }
  r_body.key.triangles = mesh_triangles(mesh);
  /* The mesh's faces are the boundary of its cells. Interior cell edges are loose edges. */
  Set<int3> cell_faces;
  Array<bool> in_cell(mesh.verts_num, false);
  for (const tetrahedralize::Cell &cell : r_body.key.cells) {
    for (const int vertex : cell) {
      in_cell[vertex] = true;
    }
    for (const int skip : IndexRange(4)) {
      std::array<int, 3> face;
      int count = 0;
      for (const int i : IndexRange(4)) {
        if (i != skip) {
          face[count++] = cell[i];
        }
      }
      std::sort(face.begin(), face.end());
      cell_faces.add(int3(face[0], face[1], face[2]));
    }
  }
  for (const int3 &triangle : r_body.key.triangles) {
    std::array<int, 3> face = {triangle.x, triangle.y, triangle.z};
    std::sort(face.begin(), face.end());
    if (!cell_faces.contains(int3(face[0], face[1], face[2]))) {
      return "Faces outside the tetrahedra are cloth: give them their own object with the Cloth "
             "modifier";
    }
  }
  const Span<int2> edges = mesh.edges();
  bool has_strands = false;
  mesh.loose_edges().foreach_index([&](const int edge) {
    has_strands |= !in_cell[edges[edge].x] && !in_cell[edges[edge].y];
  });
  if (has_strands) {
    return "Edges outside the tetrahedra are strands: give them their own object with the Strand "
           "modifier";
  }
  r_body.skin = skin_settings(data);
  return nullptr;
}


static void read_cloth_fit(const Mesh &mesh, const ClothSimSettings &settings, BodySource &body)
{
  const bool directional = settings.fit_mode == CLOTH_FIT_UV;
  body.inputs.cloth_fit = 0.01 * (directional ? double2(settings.fit_u, settings.fit_v) :
                                                double2(settings.fit_amount));
  const bool needs_uv = directional || settings.use_directional_fabric;
  if (!needs_uv && !settings.vgroup_shrink && !settings.vgroup_struct &&
      !settings.vgroup_shear && !settings.vgroup_bend)
  {
    return;
  }
  const Span<MDeformVert> weights = mesh.deform_verts();
  const StringRef uv_name = settings.fit_uv_map[0] ? StringRef(settings.fit_uv_map) :
                                                     StringRef(mesh.active_uv_map_name());
  const bke::AttributeReader<float2> uv = needs_uv && !uv_name.is_empty() ?
                                              mesh.attributes().lookup<float2>(uv_name) :
                                              bke::AttributeReader<float2>{};
  const bool has_uv = uv && uv.domain == bke::AttrDomain::Corner;
  if (needs_uv && !has_uv) {
    body.key.fit_warning = "Select a fabric UV map in Cloth > Shape > Fit";
  }
  const Span<int3> corners = mesh.corner_tris();
  body.key.cloth_fit.reinitialize(corners.size());
  for (const int i : corners.index_range()) {
    xpbd::ClothFitTriangle &fit = body.key.cloth_fit[i];
    const auto weight = [&](const int group) {
      if (!group || weights.is_empty()) {
        return 0.0;
      }
      double sum = 0.0;
      for (const int corner : IndexRange(3)) {
        const int vertex = body.key.triangles[i][corner];
        sum += BKE_defvert_find_weight(&weights[vertex], group - 1);
      }
      return std::clamp(sum / 3.0, 0.0, 1.0);
    };
    if (settings.vgroup_shrink) {
      fit.weight = weight(settings.vgroup_shrink);
    }
    const auto scale = [](const double w, const double low, const double high) {
      return std::max(std::lerp(low, high, w), 1e-6) / std::max(low, 1e-6);
    };
    const double structural = weight(settings.vgroup_struct);
    fit.weights = double4(structural, structural, weight(settings.vgroup_shear),
                          weight(settings.vgroup_bend));
    fit.stiffness = double4(
        scale(structural, settings.tension, settings.max_tension),
        scale(structural, settings.compression, settings.max_compression),
        scale(weight(settings.vgroup_shear), settings.shear, settings.max_shear),
        scale(weight(settings.vgroup_bend), settings.bending, settings.max_bend));
    if (!needs_uv) {
      continue;
    }
    if (!has_uv) {
      if (directional) {
        fit.weight = 0.0;
      }
      continue;
    }
    const int3 &tri = corners[i];
    const double2 a(uv.varray[tri.x]);
    const double2 ab = double2(uv.varray[tri.y]) - a, ac = double2(uv.varray[tri.z]) - a;
    const double diagonal = ab.x * ac.y, off_diagonal = ac.x * ab.y;
    const double det = diagonal - off_diagonal;
    /* A separate scale or reflection on either UV axis does not change fabric directions. */
    if (!(std::abs(det) > 1e-8 * (std::abs(diagonal) + std::abs(off_diagonal)))) {
      if (directional) {
        fit.weight = 0.0;
      }
      body.key.fit_warning = "Cloth skipped fabric directions on triangles with degenerate UVs";
      continue;
    }
    /* D^-1 diag(1, 0) D maps each rest edge to its U component in the edge basis.
     * Corner UVs keep both sides of a seam independent. */
    fit.u_projection = double4(diagonal, -ab.y * ab.x, ac.y * ac.x, -off_diagonal) / det;
    if (settings.use_directional_fabric) {
      /* Three independent strain projections per triangle need more passes to
       * converge on stiff or strongly damped fabrics. Keep the ordinary solve
       * when the mesh has no usable grain directions. */
      body.settings.iterations = 24;
    }
  }
}

/** Map Blender's cloth stiffness scale to the unified solver's shell compliances. */
static const char *read_cloth(const Mesh &mesh,
                              const ClothModifierData &cloth,
                              const Set<std::string> &animated,
                              const double meters_per_unit,
                              BodySource &r_body)
{
  const ClothSimSettings &sim = *cloth.sim_parms;
  r_body.key.triangles = mesh_triangles(mesh);
  if (r_body.key.triangles.is_empty()) {
    return "Cloth needs faces";
  }
  const double density = std::max(double(sim.surface_density), 1e-6);
  r_body.settings = xpbd::BodySettings{
      {1000.0, {}},
      {0.0, {}},
      {0.0, {}},
      /* Air viscosity damps the cloth's motion, per second. */
      {std::max(double(sim.Cvi), 0.0), {}},
      cloth.floor_height * meters_per_unit,
      cloth.floor_friction,
      cloth.use_floor != 0,
      8,
      {density,
       cloth_stretch_scale / std::max(double(sim.tension), 1e-6),
       cloth_bending_scale / std::max(double(sim.bending), 1e-6),
       0.001 * sim.bending_damping,
       sim.use_directional_fabric != 0,
       cloth_stretch_scale / std::max(double(sim.weft_stiffness), 1e-6),
       cloth_stretch_scale / std::max(double(sim.shear), 1e-6),
       cloth_stretch_scale / std::max(double(sim.compression), 1e-6),
       cloth_bending_scale / std::max(double(sim.weft_bending), 1e-6),
       0.001 * sim.tension_damp,
       0.001 * sim.compression_damp,
       0.001 * sim.shear_damp},
      {0.01, 0.0001, 1000.0, 0.0},
  };
  if ((sim.flags & CLOTH_SIMSETTINGS_FLAG_SEW) || animated.contains("settings.use_sewing_springs")) {
    const Span<int2> edges = mesh.edges();
    mesh.loose_edges().foreach_index(
        [&](const int i) { r_body.settings.stitches.append(edges[i]); });
    r_body.settings.sewing_force = sim.max_sewing;
    r_body.inputs.tightness = sim.sewing_tightness;
  }
  if ((sim.flags & CLOTH_SIMSETTINGS_FLAG_PRESSURE) || animated.contains("settings.use_pressure")) {
    Set<int2> directed;
    for (const int3 &face : r_body.key.triangles) {
      for (const int i : IndexRange(3)) {
        const int2 edge(face[i], face[(i + 1) % 3]);
        if (!directed.add(edge)) {
          return "Cloth pressure requires consistent face winding and manifold edges";
        }
      }
    }
    for (const int2 &edge : directed) {
      if (!directed.contains(int2(edge.y, edge.x))) {
        return "Cloth pressure requires a closed surface";
      }
    }
    r_body.settings.pressure_scale = sim.pressure_factor * 1000.0;
    if (sim.flags & CLOTH_SIMSETTINGS_FLAG_PRESSURE_VOL) {
      r_body.settings.target_volume = sim.target_volume * meters_per_unit * meters_per_unit *
                                      meters_per_unit;
    }
    r_body.inputs.pressure = sim.uniform_pressure_force;
  }
  return nullptr;
}

/** A vertex group of the body's mesh, or -1. Curves have none. */
static int group_index(const BodyGeometry &geometry, const char *name)
{
  return geometry.mesh && name[0] ? BKE_id_defgroup_name_index(&geometry.mesh->id, name) : -1;
}

/**
 * Strings and cords from the edges of a mesh, or hair from curves. The first two points of each
 * hair curve follow the incoming curves, which holds the hair at its root and in its direction
 * there.
 */
static const char *read_strand(const BodyGeometry &geometry,
                               const StrandModifierData &data,
                               const double meters_per_unit,
                               BodySource &r_body)
{
  r_body.settings = xpbd::BodySettings{
      {1000.0, {}},
      {0.0, {}},
      {0.0, {}},
      {std::max(double(data.damping), 0.0), {}},
      data.floor_height * meters_per_unit,
      data.floor_friction,
      data.use_floor != 0,
      std::clamp(data.iterations, 1, 32),
      {0.2, 0.001, 100000.0},
      {data.density, data.stretch_compliance, data.bending_compliance,
       data.radius * meters_per_unit,
       data.use_rods != 0,
       data.tip_radius_ratio,
       data.root_stiffness,
       data.cross_stiffness,
       data.twist_compliance,
       data.clump_strength,
       std::max(data.clump_size, 2)},
  };
  r_body.inputs.root_roll = data.root_roll;
  r_body.inputs.rest_twist = data.rest_twist;
  if (geometry.mesh) {
    const Mesh &mesh = *geometry.mesh;
    if (mesh.faces_num > 0) {
      return "Strands are edges without faces. Use Cloth for faces";
    }
    r_body.key.strands.extend(mesh.edges());
    return nullptr;
  }
  const OffsetIndices<int> points_by_curve = geometry.curves->points_by_curve();
  if (const auto angles = geometry.curves->attributes().lookup<float>(
          ".groom_twist", bke::AttrDomain::Point)) {
    r_body.settings.groom_angles.reinitialize(geometry.points_num());
    angles.varray.materialize(r_body.settings.groom_angles);
  }
  /* Existing hair setups simulate open guides. Include the closing edge when threading
   * cyclic curves through an eyelet, without changing strands in older files. */
  bool thread_loops = false;
  for (const PhysicsAttachment &attachment : data.attachments) {
    thread_loops |= attachment.mode == PHYSICS_ATTACHMENT_SLIDING_EYELET;
  }
  const VArray<bool> cyclic = geometry.curves->cyclic();
  for (const int curve : points_by_curve.index_range()) {
    const IndexRange points = points_by_curve[curve];
    for (const int point : points.drop_back(1)) {
      r_body.key.strands.append({point, point + 1});
    }
    if (thread_loops && cyclic[curve] && points.size() > 2) {
      r_body.key.strands.append({int(points.last()), int(points.first())});
    }
    for (const int point : points.take_front(2)) {
      r_body.held.append(point);
    }
  }
  return nullptr;
}

/**
 * Read a body from its mesh and the positions the mesh has at this point of the modifier
 * stack. Returns an error message for a mesh the solver can't use.
 */
static const char *read_body(const Depsgraph &depsgraph,
                             const Object &object,
                             const BodyGeometry &geometry,
                             const Span<float3> positions,
                             const ModifierData &md,
                             const double meters_per_unit,
                             BodySource &r_body,
                             const float4x4 *baked_transform = nullptr)
{
  ModifierSettings settings = modifier_settings(md);
  const Set<std::string> animated = animated_controls(object, md);
  r_body.object = &object;
  r_body.key.object = original_uid(object);
  settings.filter.object = r_body.key.object;
  r_body.has_driver = settings.driver_object != nullptr;
  const double4x4 local_to_world(baked_transform ? *baked_transform : object.object_to_world());
  r_body.input.reinitialize(positions.size());
  for (const int i : positions.index_range()) {
    r_body.input[i] = math::transform_point(local_to_world, double3(positions[i])) *
                      meters_per_unit;
  }
  const char *error = nullptr;
  if (md.type == eModifierType_Strand) {
    const auto &strand = reinterpret_cast<const StrandModifierData &>(md);
    error = read_strand(geometry, strand, meters_per_unit, r_body);
    if (geometry.curves && strand.use_liquid_wetness) {
      const auto paint = geometry.curves->attributes().lookup<float>(".groom_wetness");
      if (paint && paint.domain == bke::AttrDomain::Point) {
        const auto *prop = IDP_GetPropertyFromGroup_null(object.id.properties, "Groom Wetness");
        const float amount = prop ? IDP_coerce_to_float_or_zero(prop) : 1.0f;
        r_body.inputs.painted_wetness.reinitialize(positions.size());
        for (const int i : positions.index_range()) {
          r_body.inputs.painted_wetness[i] = std::clamp(paint.varray[i] * amount, 0.0f, 1.0f);
        }
        r_body.inputs.wet_clumping = strand.liquid_adhesion;
      }
    }
  }
  else if (!geometry.mesh) {
    error = "Only the Strand modifier simulates curves";
  }
  else if (md.type == eModifierType_TetrahedralSoftbody) {
    r_body.has_animated_input = true;
    error = read_flesh(*geometry.mesh,
                       reinterpret_cast<const TetrahedralSoftbodyModifierData &>(md),
                       meters_per_unit,
                       r_body);
    if (!r_body.settings.fiber_axes.is_empty()) {
      r_body.rest_transform = double3x3(local_to_world);
    }
    if (r_body.settings.fiber_modulus > 0.0) {
      r_body.rest_fiber = math::normalize(
          math::transform_direction(local_to_world, r_body.settings.fiber_direction));
      if (math::is_zero(r_body.rest_fiber)) {
        return "Choose a nonzero fiber direction";
      }
    }
  }
  else if (md.type == eModifierType_Cloth) {
    const auto &cloth = reinterpret_cast<const ClothModifierData &>(md);
    error = read_cloth(*geometry.mesh, cloth, animated, meters_per_unit, r_body);
    if (!error && !baked_transform) {
      read_cloth_fit(*geometry.mesh, *cloth.sim_parms, r_body);
    }
    settings.collision.object_collision_group = vertex_group_name(
        *geometry.mesh, cloth.coll_parms->vgroup_objcol);
    settings.collision.self_collision_group = vertex_group_name(
        *geometry.mesh, cloth.coll_parms->vgroup_selfcol);
  }
  else {
    error = "Unsupported physics modifier";
  }
  if (error) {
    return error;
  }

  if (!baked_transform && ELEM(md.type, eModifierType_Strand, eModifierType_Cloth)) {
    const bool cloth = md.type == eModifierType_Cloth;
    const bool material = std::any_of(animated.begin(), animated.end(), [&](const std::string &name) {
      return cloth ? name.starts_with("settings.") :
                     STR_ELEM(name.c_str(), "density", "stretch_compliance", "bending_compliance",
                              "damping", "radius", "tip_radius_ratio", "root_stiffness",
                              "cross_stiffness", "twist_compliance", "clump_strength");
    });
    if (material) {
      auto &s = r_body.settings;
      xpbd::FabricControls controls{s.shell, s.strand, s.damping.base, s.sewing_force,
                                    s.pressure_scale, s.target_volume, false, false, double4(1)};
      if (cloth) {
        const auto &sim = *reinterpret_cast<const ClothModifierData &>(md).sim_parms;
        controls.sewing = sim.flags & CLOTH_SIMSETTINGS_FLAG_SEW;
        controls.pressure = sim.flags & CLOTH_SIMSETTINGS_FLAG_PRESSURE;
        const auto ratio = [](float hi, float lo) {
          return std::max(double(hi), 1e-6) / std::max(double(lo), 1e-6);
        };
        controls.maxima = double4(ratio(sim.max_tension, sim.tension),
                                  ratio(sim.max_compression, sim.compression),
                                  ratio(sim.max_shear, sim.shear), ratio(sim.max_bend, sim.bending));
        for (auto &fit : r_body.key.cloth_fit) {
          fit.stiffness = double4(1);
        }
        if (animated.contains("settings.pressure_factor") && s.pressure_scale == 0 &&
            (controls.pressure || animated.contains("settings.use_pressure"))) {
          s.pressure_scale = 1;
        }
      }
      r_body.inputs.fabric = controls;
    }
  }
  if (!baked_transform && md.type == eModifierType_TetrahedralSoftbody) {
    const auto &data = reinterpret_cast<const TetrahedralSoftbodyModifierData &>(md);
    if (animated.contains("use_skin") || animated.contains("skin_stretch_compliance") ||
        animated.contains("skin_bending_compliance") || animated.contains("skin_shear"))
    {
      r_body.inputs.animate_skin = true;
      r_body.inputs.skin = r_body.skin;
    }
    for (const char *name : {"density", "young_modulus", "poisson_ratio", "edge_compliance",
                             "volume_compliance", "damping", "fiber_modulus", "fiber_direction",
                             "density_max", "shear_compliance_max", "volume_compliance_max",
                             "damping_max", "plastic_rate", "plastic_rate_max",
                             "yield_strain", "recovery_rate"})
    {
      if (animated.contains(name)) {
        r_body.rest_transform = double3x3(local_to_world);
        r_body.inputs.tissue = xpbd::TissueControls{
            {data.density, data.density_max},
            {data.edge_compliance, data.shear_compliance_max},
            {data.volume_compliance, data.volume_compliance_max},
            {data.damping, data.damping_max},
            {data.plastic_rate, data.plastic_rate_max},
            data.yield_strain, data.recovery_rate,
            data.fiber_modulus, r_body.settings.fiber_direction};
        break;
      }
    }
  }
  if (!baked_transform && (animated.contains("floor_height") || animated.contains("use_floor") ||
                           animated.contains("floor_friction")))
  {
    r_body.inputs.floor = xpbd::FloorControls{
        r_body.settings.floor_height, r_body.settings.floor_friction, r_body.settings.use_floor};
  }

  Vector<int> &pins = r_body.key.pins;
  if (baked_transform) {
    /* A recorded body participates only as a moving contact and attachment target. */
    r_body.has_animated_input = true;
    r_body.settings.use_floor = false;
    r_body.skin.reset();
    for (const int index : positions.index_range()) {
      pins.append(index);
    }
    r_body.inputs.pins = r_body.input;
    r_body.inputs.pin_strengths = Array<double>(pins.size(), 1.0);
    settings.collision.use_collision = true;
    settings.collision.use_self_collision = false;
    r_body.key.surface = collision::surface_from_mesh(geometry.mesh, settings.collision,
                                                     r_body.key.strands);
    r_body.inputs.collision = {std::clamp(settings.collision_quality, 1, 32),
                               settings.distance_min * meters_per_unit,
                               settings.impulse_clamp,
                               0,
                               settings.self_friction * 0.01,
                               0,
                               settings.static_friction * 0.01,
                               settings.filter};
    return nullptr;
  }
  Array<double> &strengths = r_body.strengths;
  strengths = Array<double>(positions.size(), -1.0);
  const Span<MDeformVert> weights = geometry.mesh ? geometry.mesh->deform_verts() :
                                                    Span<MDeformVert>();
  static const ListBaseT<PhysicsPinGroup> no_pin_groups = {nullptr, nullptr};
  const ListBaseT<PhysicsPinGroup> &pin_groups = settings.pin_groups ? *settings.pin_groups :
                                                                       no_pin_groups;
  /* Damping ratio per vertex, allocated once a group damps. */
  Array<double> damping;
  for (const PhysicsPinGroup &pin : pin_groups) {
    const int group = group_index(geometry, pin.vertex_group);
    if (group < 0) {
      continue;
    }
    r_body.has_animated_input = true;
    const double strength = std::clamp(pin.strength, 0.0f, 1.0f);
    const double ratio = std::clamp(pin.damping, 0.0f, 1.0f);
    if (ratio > 0.0 && damping.is_empty()) {
      damping = Array<double>(positions.size(), 0.0);
    }
    for (const int i : weights.index_range()) {
      const float weight = BKE_defvert_find_weight(&weights[i], group);
      if (weight > 0.0f) {
        /* Each point holds as firmly as its painted weight: weight 0.5 at Strength 1 pins
         * like Strength 0.5, so a painted gradient fades from held to free. Interpolated
         * weights, such as a live Tetrahedralize gives its new surface points, can land a
         * rounding step below one, and those still pin exactly. */
        const double held = weight > 1.0f - 1e-6f ? 1.0 : double(weight);
        strengths[i] = std::max(strengths[i], strength * held);
        if (ratio > 0.0) {
          /* The ratio is relative to the pin's spring, so a lighter weight, which weakens the
           * spring, weakens the damper with it. */
          damping[i] = std::max(damping[i], ratio);
        }
      }
    }
  }
  if (settings.weighted_pin_group > 0) {
    const int group = settings.weighted_pin_group - 1;
    r_body.has_animated_input = true;
    for (const int i : weights.index_range()) {
      const float weight = BKE_defvert_find_weight(&weights[i], group);
      if (weight > 0.0f) {
        strengths[i] = std::max(strengths[i], double(std::min(weight, 1.0f)));
      }
    }
  }
  for (const int point : r_body.held) {
    strengths[point] = 1.0;
    r_body.has_animated_input = true;
  }
  for (const int i : strengths.index_range()) {
    if (strengths[i] >= 0.0) {
      /* Retain candidates even at zero strength: release and reattachment must not reset
       * the rest state or erase the body's velocity. Overlapping groups use the maximum. */
      pins.append(i);
    }
  }
  Array<double> pin_strengths(pins.size());
  for (const int i : pins.index_range()) {
    pin_strengths[i] = strengths[pins[i]];
  }
  if (!damping.is_empty() || std::any_of(animated.begin(), animated.end(), [](const auto &name) {
        return name.starts_with("pin_groups[") && name.ends_with(".damping");
      }))
  {
    r_body.inputs.pin_damping = Array<double>(pins.size(), 0.0);
    if (!damping.is_empty()) {
      for (const int i : pins.index_range()) {
        r_body.inputs.pin_damping[i] = damping[pins[i]];
      }
    }
  }
  /* With a driver, the pins follow its evaluated mesh, for example as its rig deforms it.
   * Otherwise they hold on to this body's own positions at this time. */
  Array<double3> targets;
  if (settings.driver_object) {
    const Object *driver = DEG_get_evaluated(&depsgraph,
                                             DEG_get_original(settings.driver_object));
    const Mesh *driver_mesh = driver ? BKE_object_get_evaluated_mesh(driver) : nullptr;
    if (!driver_mesh || driver_mesh->verts_num != positions.size()) {
      return "The driver needs the same vertices as this body";
    }
    const double4x4 driver_to_world(driver->object_to_world());
    const Span<float3> driver_positions = driver_mesh->vert_positions();
    targets.reinitialize(pins.size());
    for (const int i : pins.index_range()) {
      targets[i] = math::transform_point(driver_to_world, double3(driver_positions[pins[i]])) *
                   meters_per_unit;
    }
  }
  else {
    targets = gather_pins(r_body.input, pins);
  }
  /* A pin group with an armature follows one of its bones, as if fully weighted to it. */
  for (const PhysicsPinGroup &pin : pin_groups) {
    const int group = group_index(geometry, pin.vertex_group);
    if (group < 0 || !pin.object || !pin.bone[0]) {
      continue;
    }
    const Object *armature = DEG_get_evaluated(&depsgraph, DEG_get_original(pin.object));
    const bPoseChannel *channel = armature && armature->pose ?
                                      BKE_pose_channel_find_name(armature->pose, pin.bone) :
                                      nullptr;
    const Bone *bone = channel ? channel->bone_get(*armature) : nullptr;
    if (!bone) {
      return "A pin group's bone was not found";
    }
    const float4x4 bone_deform = armature->object_to_world() *
                                 float4x4(channel->pose_mat) *
                                 math::invert(float4x4(bone->arm_mat)) *
                                 armature->world_to_object();
    const double4x4 deform(bone_deform);
    for (const int i : pins.index_range()) {
      if (BKE_defvert_find_weight(&weights[pins[i]], group) > 0.0f) {
        targets[i] = math::transform_point(deform, r_body.input[pins[i]] / meters_per_unit) *
                     meters_per_unit;
      }
    }
    r_body.has_driver = true;
  }
  if (settings.attachments) {
    for (const auto [index, attachment] : settings.attachments->enumerate()) {
      AttachmentSpec spec;
      spec.name = attachment.name;
      spec.patch = patch_settings(attachment);
      spec.attachment_index = index;
      if (md.type == eModifierType_Strand && attachment.mode == PHYSICS_ATTACHMENT_SLIDING_EYELET) {
        spec.guide = int(r_body.inputs.guides.size());
        spec.routed = geometry.mesh && attachment.use_eyelet_bend;
        spec.eyelet_smoothness = attachment.eyelet_smoothness;
        spec.unrestricted = attachment.vertex_group[0] == '\0';
        const Object *guide = attachment.target ?
            DEG_get_evaluated(&depsgraph, DEG_get_original(attachment.target)) : nullptr;
        double3 tie(-1, 0, 0);
        if (geometry.curves && guide && STRPREFIX(attachment.vertex_group, ".groom_pin_tie")) {
          const auto control = [&](const char *name) {
            const IDProperty *p = IDP_GetPropertyFromGroup_null(guide->id.properties, name);
            return p ? IDP_coerce_to_double_or_zero(p) : 0.0;
          };
          tie = double3(std::max(0.0, control("Radius")) * meters_per_unit,
                        std::clamp(control("Grip"), 0.0, 1.0),
                        std::clamp(control("Friction"), 0.0, 1.0));
        }
        r_body.inputs.ties.append(tie);
        r_body.inputs.guides.append(guide ? double3(guide->object_to_world().location()) *
                                                meters_per_unit : double3(0));
      }
      if (geometry.curves && !spec.unrestricted) {
        const bke::AttributeAccessor attributes = geometry.curves->attributes();
        if (attachment.vertex_group[0] == '\0') {
          for (const int i : geometry.curves->points_range()) {
            spec.points.append(i);
          }
        }
        else {
          const auto selection = attributes.lookup<float>(attachment.vertex_group);
          if (selection && selection.domain == bke::AttrDomain::Point) {
            for (const int i : geometry.curves->points_range()) {
              if (selection.varray[i] > 0.0f) {
                spec.points.append(i);
              }
            }
          }
        }
      }
      else if (!spec.unrestricted) {
        const int group = group_index(geometry, attachment.vertex_group);
        if (group < 0 && spec.guide < 0) {
          continue;
        }
        for (const int i : weights.index_range()) {
          if (group >= 0 && BKE_defvert_find_weight(&weights[i], group) > 0.0f) {
            spec.points.append(i);
          }
        }
      }
      spec.target = attachment.target ? original_uid(*attachment.target) : r_body.key.object;
      if (attachment.mode == PHYSICS_ATTACHMENT_SURFACE_SLIDE) {
        spec.surface_slide = true;
        spec.spring_strength = std::max(0.01f, attachment.spring_strength);
        if (attachment.use_smooth_crossings) {
          spec.surface_smoothing = attachment.surface_smoothing * meters_per_unit;
        }
        const auto paint = [&](const char *name, const int channel) {
          if (!name[0]) {
            return;
          }
          if (geometry.curves) {
            const auto attr = geometry.curves->attributes().lookup<float>(name);
            for (const int i : spec.points.index_range()) {
              const float value = attr && attr.domain == bke::AttrDomain::Point ?
                                      attr.varray[spec.points[i]] : 0.0f;
              spec.slide_weights[i][channel] = std::clamp(value, 0.0f, 1.0f);
            }
          }
          else {
            const int group = group_index(geometry, name);
            for (const int i : spec.points.index_range()) {
              spec.slide_weights[i][channel] = BKE_defvert_find_weight(&weights[spec.points[i]],
                                                                      group);
            }
          }
        };
        spec.slide_weights.resize(spec.points.size(), float2(1, 0));
        paint(attachment.slide_group, 0);
        paint(attachment.settle_group, 1);
      }
      if (attachment.mode == PHYSICS_ATTACHMENT_WELD) {
        spec.pivot = true;
        spec.bend_weights.resize(spec.points.size(), float2(1, 0));
      }
      else if (md.type == eModifierType_TetrahedralSoftbody &&
               attachment.mode == PHYSICS_ATTACHMENT_PIVOT)
      {
        spec.pivot = true;
        spec.bend = double2(attachment.bend_stiffness, attachment.bend_damping);
        const int stiffness_group = group_index(geometry, attachment.bend_stiffness_group);
        const int damping_group = group_index(geometry, attachment.bend_damping_group);
        for (const int point : spec.points) {
          const auto weight = [&](const char *name, const int group) {
            return !name[0]  ? 1.0f :
                   group < 0 ? 0.0f :
                               BKE_defvert_find_weight(&weights[point], group);
          };
          spec.bend_weights.append(
              {weight(attachment.bend_stiffness_group, stiffness_group),
               weight(attachment.bend_damping_group, damping_group)});
        }
      }
      spec.strength = std::clamp(attachment.strength, 0.0f, 1.0f);
      spec.max_distance = attachment.max_distance * meters_per_unit;
      if (spec.guide >= 0 && r_body.inputs.ties[spec.guide].x >= 0) {
        /* One membership mask and controller, one sliding constraint per selected curve. */
        const auto curves = geometry.curves->points_by_curve();
        const Vector<int> members = std::move(spec.points);
        spec.points.clear();
        int cursor = 0;
        for (const int c : geometry.curves->curves_range()) {
          while (cursor < members.size() && members[cursor] < curves[c].one_after_last()) {
            spec.points.append(members[cursor++]);
          }
          if (!spec.points.is_empty()) {
            r_body.key.attachments.append(spec);
            spec.points.clear();
          }
        }
        continue;
      }
      r_body.key.attachments.append(std::move(spec));
    }
  }
  if (animated.contains("use_collision") || animated.contains("collision_settings.use_collision")) {
    r_body.inputs.object_contacts = settings.collision.use_collision;
    settings.collision.use_collision = true;
  }
  if (animated.contains("use_self_collision") ||
      animated.contains("collision_settings.use_self_collision"))
  {
    r_body.inputs.self_contacts = settings.collision.use_self_collision;
    settings.collision.use_self_collision = true;
  }
  r_body.key.surface = collision::surface_from_mesh(
      geometry.mesh, settings.collision, r_body.key.strands);
  /* Strands keep their radius on top of the body's contact distances. */
  const double radius = r_body.key.strands.is_empty() ? 0.0 : r_body.settings.strand.radius;
  r_body.inputs.pins = std::move(targets);
  r_body.inputs.pin_strengths = std::move(pin_strengths);
  r_body.inputs.collision = {std::clamp(settings.collision_quality, 1, 32),
                             settings.distance_min * meters_per_unit + radius,
                             settings.impulse_clamp,
                             settings.self_distance_min * meters_per_unit + radius,
                             settings.self_friction * 0.01,
                             settings.self_impulse_clamp,
                             settings.static_friction * 0.01,
                             settings.filter};
  return nullptr;
}

bool is_body_modifier(const ModifierData &md)
{
  return ELEM(md.type, eModifierType_TetrahedralSoftbody, eModifierType_Cloth, eModifierType_Strand, eModifierType_Liquid);
}

const ModifierData *find_body_modifier(const Object &object)
{
  for (const ModifierData &md : object.modifiers) {
    if (is_body_modifier(md)) {
      return &md;
    }
  }
  return nullptr;
}

/** The modifier mode that \a depsgraph evaluates: the viewport's or the render's. */
static int modifier_mode(const Depsgraph *depsgraph)
{
  return DEG_get_mode(depsgraph) == DAG_EVAL_RENDER ? eModifierMode_Render :
                                                      eModifierMode_Realtime;
}

/** Whether \a object has a body modifier that is turned on for \a mode. */
static bool body_is_enabled(const Object &object, const Scene *scene, const int mode)
{
  const ModifierData *md = find_body_modifier(object);
  return md && BKE_modifier_is_enabled(scene, const_cast<ModifierData *>(md), mode);
}

/** A stable order of objects, the same for the depsgraph relations and the evaluation. */
static bool by_name(const Object *a, const Object *b)
{
  const int order = std::strcmp(a->id.name, b->id.name);
  if (order != 0) {
    return order < 0;
  }
  return original_uid(*a) < original_uid(*b);
}

/** A Rigid Body that can share a world with deformable bodies. */
static bool is_rigid_candidate(const Object &object, const Scene *scene)
{
  return scene && scene->rigidbody_world && !find_body_modifier(object) &&
         object.type == OB_MESH && object.rigidbody_object;
}

/** A rig whose jiggle bones simulate in worlds of deformable bodies. */
static bool is_jiggle_candidate(const Object &object)
{
  return object.type == OB_ARMATURE && BKE_pose_jiggle_uses_world(object);
}

static bool animated_path(const Object &object, const StringRef prefix)
{
  bool found = false;
  BKE_fcurves_id_cb(DEG_get_original_id(const_cast<ID *>(&object.id)), [&](ID *, FCurve *curve) {
    found |= !(curve->flag & FCURVE_MUTED) && curve->rna_path().startswith(prefix) &&
             std::string_view(curve->rna_path()).find(".attachments[") == std::string_view::npos;
  });
  return found;
}

static bool collides(const Object &body)
{
  if (const ModifierData *md = find_body_modifier(body)) {
    if (modifier_settings(*md).collision.use_collision) {
      return true;
    }
    const auto paths = animated_controls(body, *md);
    return paths.contains("use_collision") || paths.contains("collision_settings.use_collision");
  }
  if (body.type == OB_ARMATURE) {
    return true;
  }
  return !(body.rigidbody_object->flag & RBO_FLAG_NO_COLLISION) ||
         animated_path(body, "rigid_body.use_collision");
}

/**
 * The bodies of the world that \a object simulates in, its host first, out of all the physics
 * bodies of the view layer. Every body whose collision checkbox is on shares one world, and an
 * attachment or a rigid body constraint brings a body into the world of its target. The host is
 * the first deformable body by name, so that the depsgraph relations and the evaluation agree on
 * it without anyone choosing it. A world without a deformable body is empty: the Rigid Body
 * World simulates it. A body whose modifier is turned off for \a mode takes no part, so it can't
 * host a world that it never simulates.
 */
static Vector<Object *> legacy_world_of(const Span<Object *> bodies,
                                 const Scene *scene,
                                 Object &object,
                                 const int mode)
{
  Vector<Object *> sorted;
  for (Object *body : bodies) {
    if (body == &object) {
      continue;
    }
    const bool candidate = find_body_modifier(*body) ? body_is_enabled(*body, scene, mode) :
                                                       is_rigid_candidate(*body, scene) ||
                                                           is_jiggle_candidate(*body);
    if (candidate) {
      sorted.append(body);
    }
  }
  sorted.append(&object);
  std::sort(sorted.begin(), sorted.end(), by_name);
  Array<int> parent(sorted.size());
  std::iota(parent.begin(), parent.end(), 0);
  const auto find = [&](int i) {
    while (parent[i] != i) {
      parent[i] = parent[parent[i]];
      i = parent[i];
    }
    return i;
  };
  const auto unite = [&](const int a, const int b) {
    const int root_a = find(a);
    const int root_b = find(b);
    parent[std::max(root_a, root_b)] = std::min(root_a, root_b);
  };
  const auto index_of = [&](const Object *target) -> int {
    if (!target) {
      return -1;
    }
    const unsigned int uid = original_uid(*target);
    for (const int j : sorted.index_range()) {
      if (original_uid(*sorted[j]) == uid) {
        return j;
      }
    }
    return -1;
  };
  int first_colliding = -1;
  for (const int i : sorted.index_range()) {
    if (collides(*sorted[i])) {
      if (first_colliding == -1) {
        first_colliding = i;
      }
      else {
        unite(i, first_colliding);
      }
    }
    const ModifierData *md = find_body_modifier(*sorted[i]);
    if (!md) {
      if (!sorted[i]->rigidbody_object) {
        continue;
      }
      for (const PhysicsAttachment &attachment : sorted[i]->rigidbody_object->attachments) {
        const int target = index_of(attachment.target);
        if (target != -1) {
          unite(i, target);
        }
      }
      continue;
    }
    const ModifierSettings settings = modifier_settings(*md);
    if (!settings.attachments) {
      continue;
    }
    for (const PhysicsAttachment &attachment : *settings.attachments) {
      if (!attachment.target || attachment.mode == PHYSICS_ATTACHMENT_SLIDING_EYELET) {
        continue;
      }
      const unsigned int target = original_uid(*attachment.target);
      for (const int j : sorted.index_range()) {
        if (original_uid(*sorted[j]) == target) {
          unite(i, j);
        }
      }
    }
  }
  if (scene && scene->rigidbody_world && scene->rigidbody_world->constraints) {
    FOREACH_COLLECTION_OBJECT_RECURSIVE_BEGIN (scene->rigidbody_world->constraints, joint) {
      if (const RigidBodyCon *rbc = joint->rigidbody_constraint) {
        const int a = index_of(rbc->ob1);
        const int b = index_of(rbc->ob2);
        if (a != -1 && b != -1) {
          unite(a, b);
        }
      }
    }
    FOREACH_COLLECTION_OBJECT_RECURSIVE_END;
  }
  const int root = find(int(sorted.first_index_of(&object)));
  int host = -1;
  for (const int i : sorted.index_range()) {
    if (find(i) == root && find_body_modifier(*sorted[i])) {
      host = i;
      break;
    }
  }
  Vector<Object *> result;
  if (host == -1) {
    return result;
  }
  result.append(sorted[host]);
  for (const int i : sorted.index_range()) {
    if (i != host && find(i) == root) {
      result.append(sorted[i]);
    }
  }
  return result;
}

static Vector<Object *> world_of(const Span<Object *> bodies,
                                 const Scene *scene,
                                 Object &object,
                                 const int mode)
{
  if (!scene || !scene->physics_groups.first()) {
    return legacy_world_of(bodies, scene, object, mode);
  }
  const PhysicsGroup *group = BKE_scene_physics_group_for_object(*scene, object);
  Vector<Object *> result;
  for (Object *other : bodies) {
    if (other != &object && BKE_scene_physics_group_for_object(*scene, *other) == group &&
        (body_is_enabled(*other, scene, mode) || is_rigid_candidate(*other, scene) ||
         is_jiggle_candidate(*other))) {
      result.append(other);
    }
  }
  result.append(&object);
  std::sort(result.begin(), result.end(), [](Object *a, Object *b) {
    const bool a_body = find_body_modifier(*a) != nullptr;
    const bool b_body = find_body_modifier(*b) != nullptr;
    return a_body != b_body ? a_body : original_uid(*a) < original_uid(*b);
  });
  if (!find_body_modifier(*result.first()) &&
      std::none_of(
          result.begin(),
          result.end(),
          [](const Object *member) { return BKE_modifier_owns_rigid_attachments(*member); }))
  {
    return {};
  }
  return result;
}

/** The world collides with the Collision objects that its first colliding body is set to. */
static collision::CollisionSettings world_collision(const Span<Object *> world,
                                                    const Scene *scene = nullptr)
{
  for (const Object *body : world) {
    const ModifierData *md = find_body_modifier(*body);
    if (!md) {
      continue;
    }
    const ModifierSettings settings = modifier_settings(*md);
    if (collides(*body)) {
      collision::CollisionSettings collision = settings.collision;
      collision.use_collision = true;
      if (scene) {
        if (const PhysicsGroup *group = BKE_scene_physics_group_for_object(*scene, *body)) {
          collision.collection = group->overrides & PHYS_GROUP_COLLIDERS ?
                                     group->colliders : scene->physics_settings.colliders;
        }
      }
      return collision;
    }
  }
  return {};
}

/** Borrow the graph's immutable input without evaluating another object's modifiers. */
static BodyGeometry physics_input(Depsgraph &graph, const Object &object)
{
  const auto *stage = DEG_physics_input(graph, object);
  if (!stage || !stage->geometry) {
    return {};
  }
  if (object.type == OB_CURVES) {
    const Curves *curves = stage->geometry->get_curves();
    return {nullptr, curves ? &curves->geometry.wrap() : nullptr};
  }
  return {stage->geometry->get_mesh(), nullptr};
}

LiquidStats liquid_stats(const Object &object)
{
  const Depsgraph *graph = DEG_get_depsgraph_by_id(object.id);
  if (!graph) {
    return {};
  }
  const auto *world = group_runtime(*DEG_get_evaluated_scene(graph), object);
  return world && world->output_time && world->liquid_owner == original_uid(object) ?
             world->stats :
             LiquidStats{};
}

Mesh *liquid_mesh(const ModifierEvalContext &ctx, const Mesh &mesh, LiquidModifierData &data)
{
  const Scene &scene = *DEG_get_evaluated_scene(ctx.depsgraph);
  const auto *world = group_runtime(scene, *ctx.object);
  if (!world || !world->output_time || world->liquid_owner != original_uid(*ctx.object)) {
    const PhysicsGroup *group = BKE_scene_physics_group_for_object(scene, *ctx.object);
    if (data.surface_detail && group && BKE_scene_physics_group_is_enabled(scene, *group)) {
      Mesh *empty = BKE_mesh_new_nomain(0, 0, 0, 0);
      BKE_mesh_copy_parameters_for_eval(empty, &mesh);
      return empty;
    }
    return nullptr;
  }
  const bool secondary = data.surface_detail == 5;
  const double unit = BKE_unit_value_scale(scene.unit, B_UNIT_LENGTH, 1.0);
  xpbd::liquid::Output output;
  bool gpu = false;
  std::optional<xpbd::liquid::Profile> profile;
  if (data.surface_detail >= 2 && data.surface_detail <= 5) {
    profile.emplace(xpbd::liquid::Profile::Mesh);
    if (!world->liquid_output.is_empty() &&
        (world->liquid_device || scene.physics_settings.device == PHYS_DEVICE_CUDA))
    {
      std::string error;
      if (!world->liquid_device && !world->replay_device) {
        world->replay_device = xpbd::create_cuda_solver(error);
      }
      auto *device = world->liquid_device ? world->liquid_device.get() : world->replay_device.get();
      gpu = device && device->liquid_output(
                          world->liquid_output, data.spacing, data.surface_detail, unit, output, error);
      if (!gpu) {
        BKE_modifier_set_warning(ctx.object, &data.modifier, "CPU liquid output: %s", error.c_str());
      }
    }
    if (!secondary) {
      if (Mesh *surface = liquid_surface(ctx, mesh, data, world->liquid_output, gpu ? &output : nullptr)) {
        return surface;
      }
    }
  }
  auto &points = output.points;
  if (secondary && !gpu) {
    points = xpbd::liquid::whitewater(world->liquid_output, data.spacing, unit);
  }
  const int count = secondary ? points.size() : world->liquid_output.size() / 2;
  Mesh *result = BKE_mesh_new_nomain(count, 0, 0, 0);
  BKE_mesh_copy_parameters_for_eval(result, &mesh);
  auto attributes = result->attributes_for_write();
  auto ids = attributes.lookup_or_add_for_write_only_span<int>("id", bke::AttrDomain::Point);
  auto velocities = attributes.lookup_or_add_for_write_only_span<float3>("velocity",
                                                                         bke::AttrDomain::Point);
  MutableSpan<float3> positions = result->vert_positions_for_write();
  const float4x4 local = ctx.object->world_to_object();
  for (const int i : positions.index_range()) {
    const int parent = secondary ? points[i].parent : i;
    const float3 offset = secondary ? points[i].offset : float3(0);
    positions[i] = math::transform_point(local, world->liquid_output[2 * parent] + offset);
    velocities.span[i] = math::transform_direction(local, world->liquid_output[2 * parent + 1]);
    ids.span[i] = world->liquid_ids.is_empty() ? parent : world->liquid_ids[parent];
  }
  ids.finish();
  velocities.finish();
  if (secondary && count) {
    auto types = attributes.lookup_or_add_for_write_only_span<int>("whitewater_type",
                                                                   bke::AttrDomain::Point);
    auto radii = attributes.lookup_or_add_for_write_only_span<float>("radius", bke::AttrDomain::Point);
    for (const int i : positions.index_range()) {
      types.span[i] = int(points[i].type);
      radii.span[i] = points[i].radius;
    }
    types.finish();
    radii.finish();
  }
  return result;
}

static xpbd::liquid::Receiver liquid_receiver(const ModifierData &md)
{
  const auto duration = [](const auto &data) {
    if (!data.use_liquid_wetness) {
      return xpbd::liquid::Receiver{};
    }
    return xpbd::liquid::Receiver{std::max(0.01f, data.liquid_drying_time),
                                  data.liquid_capacity,
                                  data.liquid_evaporation_time,
                                  data.liquid_adhesion};
  };
  switch (md.type) {
    case eModifierType_Cloth:
      return duration(reinterpret_cast<const ClothModifierData &>(md));
    case eModifierType_Strand:
      return duration(reinterpret_cast<const StrandModifierData &>(md));
    case eModifierType_TetrahedralSoftbody:
      return duration(reinterpret_cast<const TetrahedralSoftbodyModifierData &>(md));
    default:
      return {};
  }
}

/* Publish the group's result at this modifier's position in the stack. */
static void deform_member(ModifierData *md,
                          const ModifierEvalContext *ctx,
                          MutableSpan<float3> positions,
                          bke::MutableAttributeAccessor attributes)
{
  const auto *world = group_runtime(*DEG_get_evaluated_scene(ctx->depsgraph), *ctx->object);
  if (!world || !world->output_time) {
    /* Before the world's start frame, or before it has been simulated. */
    return;
  }
  const int64_t body = world->output_objects.first_index_of_try(original_uid(*ctx->object));
  if (body == -1) {
    return;
  }
  const IndexRange points = world->output_ranges[body];
  if (points.size() != positions.size()) {
    BKE_modifier_set_error(
        ctx->object, md, "The physics group evaluated a different number of points for this object");
    return;
  }
  if (body < world->keys.size() && world->keys[body].fit_warning) {
    BKE_modifier_set_warning(ctx->object, md, "%s", world->keys[body].fit_warning);
  }
  positions.copy_from(world->output.as_span().slice(points));
  const auto material = liquid_receiver(*md);
  const auto paint = attributes.lookup<float>(".groom_wetness");
  const bool painted = md->type == eModifierType_Strand && paint &&
                       paint.domain == bke::AttrDomain::Point;
  const auto *prop = IDP_GetPropertyFromGroup_null(ctx->object->id.properties, "Groom Wetness");
  const float amount = prop ? IDP_coerce_to_float_or_zero(prop) : 1.0f;
  if (!material.drying || (world->wet_output.is_empty() && !painted)) {
    return;
  }
  const auto write_attribute = [&](const char *name, const int component) {
    if (attributes.contains(name)) {
      BKE_modifier_set_warning(ctx->object, md, "Existing %s attribute preserved", name);
      return;
    }
    auto attr = attributes.lookup_or_add_for_write_only_span<float>(name, bke::AttrDomain::Point);
    if (attr) {
      for (int i : positions.index_range()) {
        float value = world->wet_output.is_empty() ? 0.0f : world->wet_output[points[i]][component];
        if (component == 0 && painted) {
          value += (1.0f - value) * std::clamp(paint.varray[i] * amount, 0.0f, 1.0f);
        }
        attr.span[i] = component == 0 ? std::clamp(value, 0.0f, 1.0f) : value;
      }
      attr.finish();
    }
  };
  write_attribute("liquid_wetness", 0);
  if (material.capacity) {
    write_attribute("liquid_retained_mass", 1);
  }
}

/** Collect passive attachment targets separately from the contact collection. */
static Vector<Object *> attachment_colliders(const Span<Object *> members)
{
  Vector<Object *> targets;
  const auto collect = [&](const ListBaseT<PhysicsAttachment> &attachments) {
    for (const PhysicsAttachment &attachment : attachments) {
      Object *target = attachment.target;
      if (attachment.mode != PHYSICS_ATTACHMENT_SLIDING_EYELET && target &&
          target->type == OB_MESH && !find_body_modifier(*target) &&
          !target->rigidbody_object && BKE_modifier_is_physics_attachment_target(*target))
      {
        targets.append_non_duplicates(target);
      }
    }
  };
  for (Object *member : members) {
    if (const ModifierData *body = find_body_modifier(*member)) {
      if (const auto *attachments = modifier_settings(*body).attachments) {
        collect(*attachments);
      }
    }
    else if (member->rigidbody_object) {
      collect(member->rigidbody_object->attachments);
    }
    else if (is_jiggle_candidate(*member)) {
      for (const JiggleBone &bone : BKE_pose_jiggle_bones(*member)) {
        if (bone.settings->flag & JIGGLE_USE_WORLD) {
          collect(bone.settings->attachments);
        }
      }
    }
  }
  std::sort(targets.begin(), targets.end(), by_name);
  return targets;
}

/** The mesh that the Rigid Body World makes a member's shape from. */
static const Mesh *rigid_shape_mesh(const Object &object)
{
  switch (object.rigidbody_object->mesh_source) {
    case RBO_MESH_DEFORM:
      return BKE_object_get_mesh_deform_eval(&object);
    case RBO_MESH_FINAL:
      return BKE_object_get_evaluated_mesh(&object);
    default:
      return reinterpret_cast<const Mesh *>(object.runtime->data_orig);
  }
}

static RigidKey rigid_key(const Object &object)
{
  RigidKey key;
  key.object = original_uid(object);
  key.settings = *object.rigidbody_object;
  key.settings.shared = nullptr;
  zero_v3(key.settings.pos);
  zero_v4(key.settings.orn);
  key.settings.flag &= ~(RBO_FLAG_NEEDS_VALIDATE | RBO_FLAG_NEEDS_RESHAPE);
  key.settings.attachments = {nullptr, nullptr};
  if (const Mesh *mesh = rigid_shape_mesh(object)) {
    key.positions = mesh->vert_positions();
    if (key.settings.shape == RB_SHAPE_TRIMESH) {
      key.triangles = mesh_triangles(*mesh);
    }
  }
  const Mesh *data = reinterpret_cast<const Mesh *>(object.runtime->data_orig);
  for (const PhysicsAttachment &attachment : object.rigidbody_object->attachments) {
    AttachmentSpec spec;
    spec.name = attachment.name;
    spec.patch = patch_settings(attachment);
    const int group = data ? BKE_id_defgroup_name_index(&data->id, attachment.vertex_group) : -1;
    if (group >= 0) {
      const Span<MDeformVert> weights = data->deform_verts();
      for (const int i : weights.index_range()) {
        if (BKE_defvert_find_weight(&weights[i], group) > 0.0f) {
          spec.points.append(i);
        }
      }
    }
    spec.target = attachment.target ? original_uid(*attachment.target) : key.object;
    spec.surface_slide = attachment.mode == PHYSICS_ATTACHMENT_SURFACE_SLIDE;
    spec.strength = std::clamp(attachment.strength, 0.0f, 1.0f);
    spec.max_distance = attachment.max_distance;
    key.attachments.append(std::move(spec));
  }
  const std::optional<Bounds<float3>> bounds = BKE_object_boundbox_get(&object);
  key.bounds_min = bounds ? bounds->min : float3(0);
  key.bounds_max = bounds ? bounds->max : float3(0);
  key.scale = math::to_scale(object.object_to_world());
  return key;
}

/** A rigid member's pose from its transform before the rigid body simulation, in meters. */
static xpbd::RigidInputs rigid_pose(const Object &object, const double meters_per_unit)
{
  float loc[3], quat[4];
  mat4_to_loc_quat(loc, quat, object.object_to_world().ptr());
  return {double3(float3(loc)) * meters_per_unit, double4(quat[0], quat[1], quat[2], quat[3])};
}

/** Each rigid member's world transform without scale, in scene units. */
static Vector<float4x4> rigid_transforms(const xpbd::World &world, const double meters_per_unit)
{
  Vector<float4x4> result;
  if (!world.rigid) {
    return result;
  }
  for (const int i : world.rigid->members.index_range()) {
    const xpbd::rigid::Body &state = world.rigid->body(i).state;
    const double3x3 rotation = xpbd::rigid::to_matrix(state.rotation);
    float4x4 transform = float4x4::identity();
    transform.x_axis() = float3(rotation.x);
    transform.y_axis() = float3(rotation.y);
    transform.z_axis() = float3(rotation.z);
    transform.location() = float3(state.position / meters_per_unit);
    result.append(transform);
  }
  /* A jiggle bone's transform is its head and its bone's axes. */
  const xpbd::rigid::Rotation to_bone = xpbd::rigid::conjugate(xpbd::jiggle_body_to_bone());
  for (const xpbd::JiggleLink &link : world.rigid->jiggle) {
    const xpbd::rigid::Body &state = world.rigid->body(link.member).state;
    const xpbd::rigid::Rotation bone = state.rotation * to_bone;
    const double3x3 rotation = xpbd::rigid::to_matrix(bone);
    const double3 head = state.position -
                         xpbd::rigid::rotate(bone, double3(0.0, 0.5 * link.length, 0.0));
    float4x4 &transform = result[link.member];
    transform.x_axis() = float3(rotation.x);
    transform.y_axis() = float3(rotation.y);
    transform.z_axis() = float3(rotation.z);
    transform.location() = float3(head / meters_per_unit);
  }
  return result;
}

/** A transform from the three points that the point cache stores for it. */
static float4x4 transform_from_points(const float3 &origin, const float3 &x, const float3 &y)
{
  const float3 x_axis = math::normalize(x - origin);
  const float3 y_axis = math::normalize((y - origin) - x_axis * math::dot(x_axis, y - origin));
  float4x4 transform = float4x4::identity();
  transform.x_axis() = x_axis;
  transform.y_axis() = y_axis;
  transform.z_axis() = math::cross(x_axis, y_axis);
  transform.location() = origin;
  return transform;
}

/** A receiver can stop earlier than its source. Sample the stored frame at that time
 * without moving the source's published pose or changing its point-cache bookkeeping. */
static bool sample_baked_input(Scene &scene, PhysicsGroup &group, const double time,
                               const TetSoftbodyCache &published, TetSoftbodyCache &result)
{
  PointCache snapshot = *group.cache->active;
  if (time < snapshot.startframe || time > snapshot.endframe) {
    return false;
  }
  int64_t total = 0;
  for (const PhysicsCacheMember &member : snapshot.physics_members) {
    if (member.point_count < 0 || total + member.point_count > INT_MAX) {
      return false;
    }
    total += member.point_count;
  }
  const bool legacy_solo = snapshot.physics_members.is_empty() && published.output_objects.size() == 1;
  if (legacy_solo) {
    total = published.output.size();
  }
  result.output.reinitialize(total);
  PhysicsBodyCacheFrame frame{result.output.as_mutable_span()};
  PTCacheID pid;
  BKE_ptcache_id_from_physics_group(&pid, scene, group, &frame);
  pid.cache = &snapshot;
  if (!BKE_ptcache_read(&pid, time, false) || frame.error || !frame.has_positions) {
    return false;
  }
  result.output_time = time;
  if (legacy_solo) {
    result.output_objects = published.output_objects;
    result.output_ranges = published.output_ranges;
    result.output_transforms = published.output_transforms;
    return true;
  }
  int64_t offset = 0;
  for (const PhysicsCacheMember &member : snapshot.physics_members) {
    const IndexRange range(offset, member.point_count);
    offset += range.size();
    if (!member.object) {
      continue;
    }
    const unsigned int uid = original_uid(*member.object);
    const int deformable = published.output_objects.first_index_of_try(uid);
    if (deformable >= 0 && !member.bone[0]) {
      result.output_objects.append(uid);
      result.output_ranges.append(range);
      result.output_transforms.append(published.output_transforms[deformable]);
    }
    else if (deformable >= 0 && range.size() == 4 && STREQ(member.bone, "@object_to_world")) {
      const int index = result.output_objects.first_index_of_try(uid);
      if (index < 0) {
        return false;
      }
      for (const int col : IndexRange(4)) {
        result.output_transforms[index][col] = float4(result.output[range[col]], col == 3);
      }
    }
    else if (range.size() == 3 && published.output_rigid_objects.contains(uid)) {
      result.output_rigid_objects.append(uid);
      result.output_rigid_bones.append(member.bone);
      result.output_rigid.append(transform_from_points(result.output[range[0]],
                                 result.output[range[1]], result.output[range[2]]));
    }
  }
  return true;
}

static void simulate(const ModifierEvalContext *ctx,
                     const Vector<Object *> &world,
                     const bool preview,
                     std::shared_ptr<TetSoftbodyCache> &runtime)
{
  Scene &scene = *DEG_get_evaluated_scene(ctx->depsgraph);
  PhysicsGroup &group = *BKE_scene_physics_group_for_object(scene, *ctx->object);
  ModifierData *md = const_cast<ModifierData *>(find_body_modifier(*ctx->object));
  PointCache &point_cache = *group.cache->active;
  const bool partial = point_cache.physics_rebake != PHYS_REBAKE_NONE;
  Object *liquid_object = nullptr;
  /* A group of only rigid bodies or bones reports through its point cache. */
  const auto report = [&](bool warning, const char *format, auto... args) {
    if (!warning && liquid_object && !partial && (point_cache.flag & PTCACHE_BAKING)) {
      point_cache.physics_rebake = PHYS_REBAKE_MISMATCH;
    }
    if (md) {
      (warning ? BKE_modifier_set_warning :
                 BKE_modifier_set_error)(ctx->object, md, format, args...);
    }
    else {
      SNPRINTF(group.cache->active->info, format, args...);
    }
  };
  TetSoftbodyCache *cache = runtime.get();
  if (cache) {
    cache->output_time.reset();
    cache->solve_ms = 0;
  }
  /* Deformable members share the points, rigid members join as rigid bodies, and the jiggle
   * bones of rigs as capsules. */
  const LiquidModifierData *liquid_data = nullptr;
  Vector<Object *> deformable_members, rigid_members, rigs;
  for (Object *body : world) {
    if (auto *liquid = BKE_modifiers_findby_type(body, eModifierType_Liquid);
        liquid && BKE_modifier_is_enabled(&scene, liquid, modifier_mode(ctx->depsgraph)))
    {
      if (liquid_object) {
        report(false, "Only one Liquid volume is supported per simulation group");
        return;
      }
      liquid_object = body;
      for (const ModifierData &other : body->modifiers) {
        if (&other != liquid && (is_body_modifier(other) || other.type == eModifierType_Fluid)) {
          report(false, "%s: Use a separate object for Liquid", body->id.name + 2);
          return;
        }
      }
      if (body->rigidbody_object) {
        report(false, "%s: A Liquid source cannot also be a rigid body", body->id.name + 2);
        return;
      }
      liquid_data = reinterpret_cast<const LiquidModifierData *>(liquid);
    }
    else if (find_body_modifier(*body)) {
      deformable_members.append(body);
    }
    else if (body->type == OB_ARMATURE) {
      rigs.append(body);
    }
    else {
      rigid_members.append(body);
    }
  }
  const Span<Object *> members = deformable_members;
  Vector<unsigned int> rigid_objects;
  for (const Object *member : rigid_members) {
    rigid_objects.append(original_uid(*member));
  }
  /* Every rigid body of the world: its object and, for a jiggle bone, the bone. */
  Vector<unsigned int> member_objects = rigid_objects;
  Vector<std::string> member_bones(rigid_objects.size());
  Vector<Vector<JiggleBone>> rig_bones;
  for (Object *rig : rigs) {
    rig_bones.append(BKE_pose_jiggle_bones(*rig));
    for (const JiggleBone &bone : rig_bones.last()) {
      member_objects.append(original_uid(*rig));
      member_bones.append(bone.pchan->name);
    }
  }
  Vector<BodyGeometry> member_geometries;
  for (Object *member : members) {
    const BodyGeometry input = physics_input(*ctx->depsgraph, *member);
    if (!input.mesh && !input.curves) {
      report(false, "%s: Missing physics input geometry", member->id.name + 2);
      return;
    }
    member_geometries.append(input);
  }
  const int substeps = group.overrides & PHYS_GROUP_SUBSTEPS ? group.substeps :
                                                              scene.physics_settings.substeps;
  Vector<unsigned int> layout_objects;
  Vector<IndexRange> layout_ranges;
  int64_t rigid_start = 0;
  for (const int m : members.index_range()) {
    layout_objects.append(original_uid(*members[m]));
    const int count = member_geometries[m].points_num();
    layout_ranges.append(IndexRange(rigid_start, count));
    rigid_start += count;
  }
  const int64_t transform_start = rigid_start + 3 * member_objects.size();
  /* The first group-cache format stored only local points. Its playback still uses the
   * object's animated transform. New bakes record the complete affine transform per frame. */
  constexpr const char *transform_key = "@object_to_world";
  bool record_transforms = !(point_cache.flag & PTCACHE_BAKED);
  for (const PhysicsCacheMember &member : point_cache.physics_members) {
    if (member.point_count == 4 && STREQ(member.bone, transform_key)) {
      record_transforms = true;
      break;
    }
  }
  const int64_t route_start = transform_start + (record_transforms ? 4 * layout_objects.size() : 0);
  Vector<int2> route_members; /* Body and guide indices, in attachment order. */
  for (const int m : members.index_range()) {
    const ModifierData *md = find_body_modifier(*members[m]);
    if (md && members[m]->type == OB_MESH && md->type == eModifierType_Strand &&
        !BKE_modifier_is_only_deform(md)) {
      int guide = 0;
      for (const PhysicsAttachment &a : reinterpret_cast<const StrandModifierData *>(md)->attachments) {
        if (a.mode == PHYSICS_ATTACHMENT_SLIDING_EYELET) {
          if (a.use_eyelet_bend) {
            route_members.append({m, guide});
          }
          ++guide;
        }
      }
    }
  }
  const double meters_per_unit = BKE_unit_value_scale(scene.unit, B_UNIT_LENGTH, 1.0);
  const float scene_time = DEG_get_ctime(ctx->depsgraph);
  const int64_t liquid_start = route_start + 2 * route_members.size();
  std::shared_ptr<LiquidSource> fill;
  xpbd::liquid::Boundaries boundaries;
  /* Frozen fills have immutable IDs. Record i is particle i, so local
   * modifier order and object names never participate in the lookup.
   * Each record stores world position and velocity in scene units. */
  std::vector<xpbd::liquid::Receiver> receivers;
  bool wet = false, absorbing = false;
  if (liquid_object) {
    for (const Object *member : members) {
      receivers.push_back(liquid_receiver(*find_body_modifier(*member)));
      wet |= receivers.back().drying > 0;
      absorbing |= receivers.back().capacity > 0;
    }
  }
  const bool variable = liquid_data && (liquid_data->use_inflow || liquid_data->use_drain || absorbing);
  /* Absorbing takes append one extra float3 for retained, evaporated and released counts. */
  const int overhead = absorbing ? 3 : 2;
  const char *liquid_key = absorbing ? "@liquid_v3" : variable ? "@liquid_v2" : "@liquid_v1";
  int64_t liquid_size = 0;
  const bool locked_liquid = liquid_object && !partial && (point_cache.flag & PTCACHE_BAKED);
  if (locked_liquid) {
    for (const PhysicsCacheMember &member : point_cache.physics_members) {
      if (member.object == DEG_get_original(liquid_object) && STREQ(member.bone, liquid_key)) {
        const int n = member.point_count;
        const bool valid = variable ? n >= 3 + overhead && n <= 3000000 + overhead && (n - overhead) % 3 == 0 :
                                      n > 0 && n <= 2000000 && n % 2 == 0;
        if (liquid_size || !valid)
        {
          report(false, "Invalid liquid cache layout. Rebake the group");
          return;
        }
        liquid_size = member.point_count;
      }
    }
    if (!liquid_size || point_cache.physics_version != PHYSICS_CACHE_VERSION) {
      report(false, "Missing or incompatible liquid records. Rebake the group");
      return;
    }
  }
  else if (liquid_object) {
    boundaries.filter = body_filter(*liquid_data);
    boundaries.filter.object = original_uid(*liquid_object);
    boundaries.collide = liquid_data->use_collision;
    boundaries.floor = liquid_data->use_floor;
    boundaries.height = liquid_data->floor_height * meters_per_unit;
    boundaries.friction = liquid_data->floor_friction;
    const auto id = original_uid(*liquid_object);
    const double spacing = liquid_data->spacing * meters_per_unit;
    if (cache && cache->slot == &point_cache && cache->liquid_source &&
        cache->liquid_source->object == id && cache->liquid_source->spacing == spacing &&
        cache->liquid_source->density == liquid_data->density &&
        cache->liquid_source->viscosity == liquid_data->viscosity &&
        cache->liquid_source->surface_tension == liquid_data->surface_tension &&
        cache->liquid_source->iterations == liquid_data->iterations)
    {
      fill = cache->liquid_source;
    }
    if (!fill || scene_time <= cache->settings.start_frame) {
      const Mesh *mesh = physics_input(*ctx->depsgraph, *liquid_object).mesh;
      if (!mesh || math::determinant(liquid_object->object_to_world()) == 0) {
        report(false, "%s: Invalid Liquid input", liquid_object->id.name + 2);
        return;
      }
      Array<double3> vertices(mesh->verts_num);
      const double4x4 transform(liquid_object->object_to_world());
      for (const int i : vertices.index_range()) {
        vertices[i] = math::transform_point(transform, double3(mesh->vert_positions()[i])) *
                      meters_per_unit;
      }
      Array<int3> triangles = mesh_triangles(*mesh);
      if (!fill || fill->vertices.as_span() != vertices.as_span() ||
          fill->triangles.as_span() != triangles.as_span())
      {
        fill = std::make_shared<LiquidSource>();
        fill->object = id;
        fill->local = math::invert(transform);
        fill->spacing = spacing;
        fill->density = liquid_data->density;
        fill->viscosity = liquid_data->viscosity;
        fill->surface_tension = liquid_data->surface_tension;
        fill->iterations = liquid_data->iterations;
        fill->vertices = std::move(vertices);
        fill->triangles = std::move(triangles);
        if (const char *error = sample_liquid(*fill, *mesh)) {
          report(false, "%s: %s", liquid_object->id.name + 2, error);
          runtime.reset();
          return;
        }
      }
    }
  }
  if (fill) {
    const int capacity = liquid_data->use_inflow ? liquid_data->particle_limit : int(fill->fill.size());
    liquid_size = variable ? overhead + 3 * capacity : 2 * fill->fill.size();
  }
  const int64_t wet_start = liquid_start + liquid_size;
  const int64_t wet_size = wet ? rigid_start : 0;
  const int64_t frame_size = wet_start + wet_size;
  Vector<PhysicsCacheMember> frame_members;
  const auto add_frame_member = [&](Object &object, int point_count, const char *bone = "") {
    PhysicsCacheMember member;
    member.object = DEG_get_original(&object);
    member.point_count = point_count;
    STRNCPY(member.bone, bone);
    frame_members.append(member);
  };
  for (const int m : members.index_range()) {
    add_frame_member(*members[m], layout_ranges[m].size());
  }
  for (Object *object : rigid_members) {
    add_frame_member(*object, 3);
  }
  for (const int r : rigs.index_range()) {
    for (const JiggleBone &bone : rig_bones[r]) {
      add_frame_member(*rigs[r], 3, bone.pchan->name);
    }
  }
  if (record_transforms) {
    for (const int index : layout_objects.index_range()) {
      add_frame_member(*members[index], 4, transform_key);
    }
  }
  for (const int r : route_members.index_range()) {
    const int m = route_members[r].x;
    const bool first = r == 0 || route_members[r - 1].x != m;
    const std::string name = first ? "@eyelet_path" :
                                     "@eyelet_path_" + std::to_string(route_members[r].y);
    add_frame_member(*members[m], 2, name.c_str());
  }
  if (liquid_object) {
    add_frame_member(*liquid_object, liquid_size, liquid_key);
    if (wet) {
      for (int m : members.index_range()) {
        add_frame_member(*members[m], layout_ranges[m].size(), "@wet_v1");
      }
    }
  }
  /* Each optional pair range belongs to a deformable object (which has no bone entries).
   * Old caches have no such ranges. The regular point cache interpolates their endpoints. */
  const auto preview_member_name = [](int index) { return "@links_" + std::to_string(index); };
  using PreviewKey = std::pair<unsigned int, int>;
  Vector<std::pair<PreviewKey, IndexRange>> preview_ranges;
  const auto publish_links = [&](const Span<float3> positions) {
    cache->attachment_links.clear();
    for (const auto &[key, range] : preview_ranges) {
      auto &lines = cache->attachment_links.lookup_or_add_default(key);
      for (int64_t i = range.start(); i < range.one_after_last(); i += 2) {
        lines.append({positions[i], positions[i + 1]});
      }
    }
  };
  const auto valid_flow = [&](const Span<float3> records) {
    if (absorbing) {
      const float3 totals = records.last();
      for (const float value : {totals.x, totals.y, totals.z}) {
        if (!(value >= 0 && value <= 16777216 && value == std::floor(value))) {
          return false;
        }
      }
      if (double(records[0].x) + records[0].z + totals.x + totals.y + totals.z != records[0].y) {
        return false;
      }
    }
    const float count = records[0].x;
    if (!(count >= 0 && count <= (records.size() - overhead) / 3 && count == std::floor(count))) {
      return false;
    }
    for (const float value : {records[0].y, records[0].z}) {
      if (!(value >= 0 && value <= 16777216 && value == std::floor(value))) {
        return false;
      }
    }
    float last = -1;
    for (int i = 0; i < int(count); i++) {
      const float id = records[2 + 3 * i].x;
      if (!(id > last && id < 16777216 && id == std::floor(id))) {
        return false;
      }
      last = id;
    }
    return true;
  };
  const auto publish = [&](const Span<float3> frame_positions, const double frame_time) {
    cache->routed_paths.clear();
    for (const int r : route_members.index_range()) {
      const int64_t k = route_start + 2 * r;
      if (k + 1 < frame_positions.size() && frame_positions[k].x >= 0) {
        cache->routed_paths.lookup_or_add_default(layout_objects[route_members[r].x])
            .append({frame_positions[k], frame_positions[k + 1]});
      }
    }
    cache->liquid_owner = liquid_object ? original_uid(*liquid_object) : 0;
    std::optional<xpbd::liquid::Profile> transfer;
    if (liquid_object) {
      transfer.emplace(xpbd::liquid::Profile::Transfer);
    }
    const Span<float3> records = frame_positions.slice(liquid_start, liquid_size);
    if (variable) {
      if (!valid_flow(records)) {
        report(false, "%s", "Invalid liquid particle records. Rebake the group");
        return;
      }
      if (records[1].y != 0) {
        report(true, "%s", "Inflow limited. Increase Particle Limit or reduce the rate");
      }
      const int count = int(records[0].x);
      cache->stats = {count, liquid_data->use_inflow ? int(records[0].y) : 0, int(records[0].z)};
      if (absorbing) {
        const float3 totals = records.last();
        cache->stats.retained = int(totals.x);
        cache->stats.evaporated = int(totals.y);
        cache->stats.released = int(totals.z);
        if (liquid_data->use_inflow) {
          cache->stats.emitted -= cache->stats.released;
        }
      }
      cache->liquid_output.reinitialize(2 * count);
      cache->liquid_ids.reinitialize(count);
      for (int i = 0; i < count; i++) {
        cache->liquid_ids[i] = int(records[2 + 3 * i].x);
        cache->liquid_output[2 * i] = records[3 + 3 * i];
        cache->liquid_output[2 * i + 1] = records[4 + 3 * i];
      }
    }
    else {
      cache->stats = {int(records.size() / 2)};
      cache->liquid_ids = {};
      cache->liquid_output = records;
    }
    cache->wet_output = frame_positions.slice(wet_start, wet_size);
    transfer.reset();
    cache->output_objects = layout_objects;
    cache->output_transforms.clear();
    for (const int index : layout_objects.index_range()) {
      float4x4 transform = members[index]->object_to_world();
      if (record_transforms) {
        const int64_t offset = transform_start + 4 * index;
        for (const int column : IndexRange(4)) {
          transform[column] = float4(frame_positions[offset + column], column == 3 ? 1.0f : 0.0f);
        }
      }
      cache->output_transforms.append(transform);
    }
    cache->output_ranges = layout_ranges;
    cache->output = frame_positions.take_front(std::min(rigid_start, frame_positions.size()));
    cache->output_rigid_objects.clear();
    cache->output_rigid_bones.clear();
    cache->output_rigid.clear();
    if (frame_positions.size() >= frame_size) {
      cache->output_rigid_objects = member_objects;
      cache->output_rigid_bones = member_bones;
      for (const int r : member_objects.index_range()) {
        const int64_t i = rigid_start + 3 * r;
        cache->output_rigid.append(transform_from_points(
            frame_positions[i], frame_positions[i + 1], frame_positions[i + 2]));
      }
    }
    cache->output_time = frame_time;
  };

  /* A shared world caches every body's points, this object's first. */
  Array<float3> world_frame(frame_size);
  PhysicsBodyCacheFrame frame{MutableSpan<float3>(world_frame)};
  PTCacheID pid;
  BKE_ptcache_id_from_physics_group(&pid, scene, group, &frame);
  int start, end;
  BKE_ptcache_id_time(&pid, &scene, scene_time, &start, &end, nullptr);
  if (scene_time < start || end < start) {
    return;
  }
  const double time = std::min(scene_time, float(end));
  const int whole_frame = int(std::floor(time));
  /* Zero is an explicit group-only draft setting. At ordinary animation rates advance once
   * per timeline frame, including fractional frame rates. Bound long timesteps in low-fps
   * scenes. Keep the original 60 Hz clock for every positive setting and scene default. */
  const bool draft = (group.overrides & PHYS_GROUP_SUBSTEPS) && substeps == 0;
  const int quality_steps = BKE_scene_physics_substeps(scene, std::clamp(substeps, 1, 32), preview);
  const double frame_seconds = double(scene.r.frs_sec_base) / scene.r.frs_sec;
  /* Allow a 23.976 fps take to use one step. Slower rates get whole subdivisions so
   * draft playback never needs an extra fractional solve to display a saved frame. */
  const double draft_steps = std::max(1.0, std::ceil(frame_seconds * 24.0 / 1.001 - 1e-6));
  const double steps_per_second = draft ? draft_steps * quality_steps / frame_seconds :
                                          60.0 * quality_steps;
  const double steps_per_frame = draft ? draft_steps * quality_steps :
                                         steps_per_second * double(scene.r.frs_sec_base) /
                                             scene.r.frs_sec;
  const bool timing_changed = cache && cache->steps_per_frame != steps_per_frame;
  const bool empty_bake = (point_cache.flag & PTCACHE_BAKED) &&
                          !BKE_ptcache_id_exist(&pid, start);
  if (locked_liquid && (empty_bake || !BKE_ptcache_id_exist(&pid, whole_frame) ||
                        (time != whole_frame && !BKE_ptcache_id_exist(&pid, whole_frame + 1))))
  {
    report(false, "Missing liquid cache frame %d. Rebake the group", whole_frame);
    return;
  }
  const bool baked = !partial && (point_cache.flag & PTCACHE_BAKED) && !empty_bake;
  if (baked && point_cache.physics_version > PHYSICS_CACHE_VERSION) {
    report(false, "%s", "Unsupported physics cache version. Rebuild the bake");
    return;
  }
  const auto cache_read = [&](const float sample_time) {
    std::optional<xpbd::liquid::Profile> profile;
    if (liquid_object) {
      profile.emplace(xpbd::liquid::Profile::Read);
    }
    return BKE_ptcache_read(&pid, sample_time, false);
  };
  if (baked) {
    /* Replay the final evaluated local positions, including animated pins. No solver state,
     * rest mesh or collider sampling is needed, even on the first evaluation after loading. */
    Vector<IndexRange> ranges;
    IndexRange flow_range;
    Vector<IndexRange> retention_ranges;
    int64_t stored_size = 0;
    if (point_cache.physics_members.first()) {
      Map<std::pair<Object *, std::string>, IndexRange> stored;
      for (const PhysicsCacheMember &member : point_cache.physics_members) {
        if (member.point_count < 0 || stored_size + member.point_count > INT_MAX) {
          report(false, "Invalid physics cache layout");
          return;
        }
        stored.add_overwrite({member.object, member.bone}, IndexRange(stored_size, member.point_count));
        stored_size += member.point_count;
      }
      for (Object *object : members) {
        const ModifierData *md = find_body_modifier(*object);
        if (md->type != eModifierType_TetrahedralSoftbody) {
          continue;
        }
        const auto &body = reinterpret_cast<const TetrahedralSoftbodyModifierData &>(*md);
        for (const int index : IndexRange(body.attachments.count())) {
          const IndexRange *range = stored.lookup_ptr({DEG_get_original(object), preview_member_name(index)});
          if (range && range->size() % 2 == 0) {
            preview_ranges.append({{original_uid(*object), index}, *range});
          }
        }
      }
      for (const PhysicsCacheMember &member : frame_members) {
        const IndexRange *range = stored.lookup_ptr({member.object, member.bone});
        if (!range || range->size() != member.point_count) {
          report(false, "Physics group membership or topology changed; rebake the group");
          return;
        }
        if (variable && STREQ(member.bone, liquid_key)) {
          flow_range = *range;
        }
        if (absorbing && STREQ(member.bone, "@wet_v1")) {
          retention_ranges.append(*range);
        }
        ranges.append(*range);
      }
    }
    Array<float3> cached(ranges.is_empty() ? frame.positions.size() : stored_size);
    frame.positions = cached;
    const int status = cache_read(time);
    if (locked_liquid &&
        (status != (time == whole_frame ? PTCACHE_READ_EXACT : PTCACHE_READ_INTERPOLATED) ||
         frame.error || !frame.has_positions))
    {
      report(false, "Incomplete liquid cache at frame %d. Rebake the group", whole_frame);
      return;
    }
    if (variable && time != whole_frame) {
      /* The regular cache interpolates by slot. Compact liquid records instead follow
       * persistent IDs. Hold deaths until the next sample and show births at that sample. */
      Array<float3> endpoint(stored_size);
      frame.positions = endpoint;
      const auto read_endpoint = [&](int f) {
        frame.has_positions = false;
        return cache_read(f) == PTCACHE_READ_EXACT &&
               frame.has_positions && !frame.error && valid_flow(endpoint.as_span().slice(flow_range));
      };
      if (!read_endpoint(whole_frame)) {
        report(false, "%s", "Invalid earlier inflow sample. Rebake the group");
        return;
      }
      /* Wetness interpolates. Retained water changes on the same frame as the free count. */
      for (const IndexRange range : retention_ranges) {
        for (const int v : range) {
          cached[v].y = endpoint[v].y;
        }
      }
      auto left = cached.as_mutable_span().slice(flow_range);
      left.copy_from(endpoint.as_span().slice(flow_range));
      if (!read_endpoint(whole_frame + 1)) {
        report(false, "%s", "Invalid later inflow sample. Rebake the group");
        return;
      }
      const auto right = endpoint.as_span().slice(flow_range);
      int j = 0;
      for (int i = 0; i < int(left[0].x); i++) {
        const int k = 2 + i * 3;
        while (j < int(right[0].x) && right[2 + 3 * j].x < left[k].x) {
          j++;
        }
        if (j < int(right[0].x) && right[2 + 3 * j].x == left[k].x) {
          for (int field : {1, 2}) {
            left[k + field] = math::interpolate(
                left[k + field], right[2 + 3 * j + field], float(time - whole_frame));
          }
        }
      }
      frame.positions = cached;
    }
    const bool any_read = status && frame.has_positions;
    const bool read = any_read && !frame.error;
    if (read) {
      if (!cache || !cache->history.empty()) {
        runtime = std::make_shared<TetSoftbodyCache>();
        cache = runtime.get();
      }
      publish_links(cached);
      Array<float3> reordered;
      if (!ranges.is_empty()) {
        reordered.reinitialize(frame_size);
        int64_t offset = 0;
        for (IndexRange range : ranges) {
          reordered.as_mutable_span().slice(offset, range.size()).copy_from(cached.as_span().slice(range));
          offset += range.size();
        }
        cached = std::move(reordered);
      }
      cache->slot = &point_cache;
      cache->steps_per_frame = steps_per_frame;
      /* Position caches do not contain live diagnostic samples. */
      cache->diagnostic_stats = {};
      cache->lines.clear();
      publish(cached, time);
      return;
    }
    if (!any_read || !frame.error) {
      report(false, "%s", frame.error ? frame.error : "Cannot read the cached physics group");
      return;
    }
    /* A disabled member can change which body is first. Simulate the visible subset
     * from its own inputs and preserve the stored take for the original membership. */
    preview_ranges.clear();
    frame = PhysicsBodyCacheFrame{MutableSpan<float3>(world_frame)};
  }
  if (cache && (cache->slot != &point_cache ||
                ((point_cache.flag & PTCACHE_BAKING) && time == start))) {
    runtime.reset();
    cache = nullptr;
  }
  const auto reject_volume = [&](const char *message) {
    report(false, "%s", message);
    if (!partial && (point_cache.flag & PTCACHE_BAKING)) {
      /* A full bake also needs a failure signal. A partial bake already checks each write. */
      point_cache.physics_rebake = PHYS_REBAKE_MISMATCH;
    }
  };
  if (cache && cache->rejected_volume_frame && time > *cache->rejected_volume_frame) {
    reject_volume("Strict volume solve failed earlier. Revisit the rejected frame or restart");
    return;
  }
  const double3 gravity = (scene.physics_settings.flag & PHYS_GLOBAL_GRAVITY) ?
                              double3(scene.physics_settings.gravity) :
                              double3(0);
  const xpbd::WorldSettings world_settings{
      1.0 / steps_per_second, gravity * meters_per_unit, start,
      static_cast<xpbd::Device>(scene.physics_settings.device), preview};

  Vector<BodySource> sources(members.size());
  for (const int i : members.index_range()) {
    const Object &member = *members[i];
    const BodyGeometry member_input = member_geometries[i];
    if (const char *error = read_body(*ctx->depsgraph,
                                      member,
                                      member_input,
                                      member_input.positions(),
                                      *find_body_modifier(member),
                                      meters_per_unit,
                                      sources[i]))
    {
      report(false, "%s: %s", member.id.name + 2, error);
      runtime.reset();
      return;
    }
  }

  Vector<unsigned int> attachment_targets = layout_objects;
  Vector<unsigned int> rigid_targets = member_objects;
  Vector<RecordedRigid> recorded_rigid;
  Vector<xpbd::RigidInputs> recorded_poses;
  PhysicsGroup *source = BKE_scene_physics_group_find(scene, group.source_identifier);
  const int input_identifier = source && !BKE_scene_physics_group_is_enabled(scene, *source) ?
                                   0 : group.source_identifier;
  if (input_identifier) {
    const auto *slot = scene.runtime->physics_groups.lookup_ptr(group.source_identifier);
    const auto *sample = slot ? slot->get() : nullptr;
    if (!source || !(source->cache->active->flag & PTCACHE_BAKED) ||
        (source->cache->active->flag & PTCACHE_SOURCE_CHANGED) || !sample || !sample->output_time)
    {
      report(false, "The selected input needs a valid bake");
      runtime.reset();
      return;
    }
    if (sample->liquid_owner) {
      report(false, "Baked Liquid groups cannot be used as motion inputs");
      runtime.reset();
      return;
    }
    std::optional<TetSoftbodyCache> retimed;
    if (*sample->output_time != time) {
      retimed.emplace();
      if (!sample_baked_input(scene, *source, time, *sample, *retimed)) {
        report(false, "Input bake does not cover the simulation time");
        runtime.reset();
        return;
      }
      sample = &*retimed;
    }
    uint count = 0;
    Object **objects = BKE_collision_objects_create(ctx->depsgraph, nullptr, nullptr, &count,
                                                    eModifierType_TetrahedralSoftbody);
    Vector<Object *> targets;
    for (Object *object : Span(objects, count)) {
      if (sample->output_objects.contains(original_uid(*object))) {
        targets.append(object);
      }
    }
    BKE_collision_objects_free(objects);
    std::sort(targets.begin(), targets.end(), [](Object *a, Object *b) {
      return original_uid(*a) < original_uid(*b);
    });
    for (Object *target : targets) {
      const BodyGeometry geometry = physics_input(*ctx->depsgraph, *target);
      const int index = sample->output_objects.first_index_of(original_uid(*target));
      const Span<float3> recorded = sample->output.as_span().slice(sample->output_ranges[index]);
      if ((!geometry.mesh && !geometry.curves) || recorded.size() != geometry.points_num()) {
        report(false, "Baked input topology changed");
        runtime.reset();
        return;
      }
      BodySource input{};
      if (const char *error = read_body(*ctx->depsgraph, *target, geometry, recorded,
                                        *find_body_modifier(*target), meters_per_unit, input,
                                        &sample->output_transforms[index])) {
        report(false, "%s", error);
        runtime.reset();
        return;
      }
      sources.append(std::move(input));
      attachment_targets.append(original_uid(*target));
    }
    /* A recorded prop or bone is kinematic inside the receiving solver. Its shape and
     * attachment constraints are local to the receiver, just like recorded deformables. */
    for (const int index : sample->output_rigid_objects.index_range()) {
      const unsigned int uid = sample->output_rigid_objects[index];
      const std::string &bone = sample->output_rigid_bones[index];
      Object *original = nullptr;
      for (const PhysicsCacheMember &entry : source->cache->active->physics_members) {
        if (entry.object && original_uid(*entry.object) == uid && bone == entry.bone) {
          original = entry.object;
          break;
        }
      }
      if (!original) {
        continue;
      }
      Object *target = DEG_get_evaluated(ctx->depsgraph, original);
      RecordedRigid shape{original, bone, 0, 0};
      const float4x4 &matrix = sample->output_rigid[index];
      float loc[3], quat[4];
      mat4_to_loc_quat(loc, quat, matrix.ptr());
      xpbd::RigidInputs pose{double3(float3(loc)) * meters_per_unit,
                             double4(quat[0], quat[1], quat[2], quat[3])};
      if (!bone.empty()) {
        for (const JiggleBone &joint : BKE_pose_jiggle_bones(*target)) {
          if (bone == joint.pchan->name) {
            const Bone *rest = joint.pchan->bone_get(*target);
            const float3 axes = math::to_scale(target->object_to_world());
            const double scale = (axes.x + axes.y + axes.z) / 3.0 * meters_per_unit;
            shape.radius = std::max(joint.settings->radius * scale, 1e-6);
            shape.length = std::max((rest ? rest->length : 0.0) * scale, 1e-6);
            break;
          }
        }
        if (shape.length == 0) {
          continue;
        }
        const xpbd::rigid::Rotation rotation{quat[0], quat[1], quat[2], quat[3]};
        pose.location += xpbd::rigid::rotate(rotation, double3(0, 0.5 * shape.length, 0));
        const xpbd::rigid::Rotation capsule = rotation * xpbd::jiggle_body_to_bone();
        pose.rotation = double4(capsule.w, capsule.x, capsule.y, capsule.z);
      }
      else if (!target->rigidbody_object) {
        continue;
      }
      rigid_targets.append(uid);
      recorded_rigid.append(std::move(shape));
      recorded_poses.append(pose);
    }
  }

  Set<unsigned int> invalid_colliders;
  if (cache && time != start) {
    invalid_colliders = cache->invalid_collider_targets;
  }
  for (Object *object : attachment_colliders(world)) {
    Object *target = DEG_get_evaluated(ctx->depsgraph, object);
    ModifierData *collision = BKE_modifiers_findby_type(target, eModifierType_Collision);
    if (!collision || !BKE_modifier_is_enabled(&scene, collision, modifier_mode(ctx->depsgraph))) {
      continue;
    }
    const BodyGeometry geometry = physics_input(*ctx->depsgraph, *target);
    if (!geometry.mesh) {
      report(false, "%s: Missing collision input mesh", target->id.name + 2);
      return;
    }
    const Mesh &mesh = *geometry.mesh;
    BodySource input{};
    input.object = target;
    input.key.object = original_uid(*target);
    input.key.triangles = mesh_triangles(mesh);
    if (cache && time != start) {
      for (const int b : cache->keys.index_range()) {
        const BodyKey &previous = cache->keys[b];
        if (previous.object == input.key.object &&
            (cache->bodies[b].points.size() != mesh.verts_num ||
             previous.triangles.as_span() != input.key.triangles.as_span()))
        {
          invalid_colliders.add(input.key.object);
        }
      }
    }
    if (invalid_colliders.contains(input.key.object)) {
      report(true,
             "%s: Attachment surface topology changed. Restart to bind again",
             target->id.name + 2);
      input.key.triangles = {};
    }
    input.has_animated_input = true;
    input.kinematic_surface = true;
    input.settings.iterations = 1;
    const double4x4 to_world(target->object_to_world());
    input.input.reinitialize(mesh.verts_num);
    for (const int i : input.input.index_range()) {
      input.input[i] = math::transform_point(to_world, double3(mesh.vert_positions()[i])) *
                       meters_per_unit;
      input.key.pins.append(i);
    }
    input.inputs.pins = input.input;
    input.inputs.pin_strengths = Array<double>(mesh.verts_num, 1.0);
    attachment_targets.append(input.key.object);
    sources.append(std::move(input));
  }

  /* Rigid members, made by the Rigid Body World's own rules, and the joints between them. */
  RigidBodyWorld *rbw = scene.rigidbody_world;
  Vector<RigidKey> rigid_keys;
  Vector<xpbd::RigidInputs> rigid_inputs;
  for (const Object *member : rigid_members) {
    rigid_keys.append(rigid_key(*member));
    rigid_inputs.append(rigid_pose(*member, meters_per_unit));
    if (animated_path(*member, "rigid_body.")) {
      auto &s = rigid_keys.last().settings;
      rigid_inputs.last().controls = xpbd::RigidControls{
          s.mass, s.friction, s.rolling_resistance, s.restitution, s.lin_damping, s.ang_damping,
          s.lin_sleep_thresh, s.ang_sleep_thresh,
          s.type == RBO_TYPE_PASSIVE || (s.flag & (RBO_FLAG_KINEMATIC | RBO_FLAG_DISABLED)),
          !(s.flag & RBO_FLAG_NO_COLLISION), bool(s.flag & RBO_FLAG_USE_DEACTIVATION),
          BKE_rigidbody_collision_groups(member->rigidbody_object)};
      s.mass = s.friction = s.rolling_resistance = s.restitution = 0;
      s.lin_damping = s.ang_damping = s.lin_sleep_thresh = s.ang_sleep_thresh = 0;
      s.col_groups = 0;
      s.flag &= ~(RBO_FLAG_KINEMATIC | RBO_FLAG_DISABLED | RBO_FLAG_USE_DEACTIVATION |
                  RBO_FLAG_NO_COLLISION);
    }
  }
  /* A jiggle bone's input is its animated head and rotation, before the rig's jiggle solver. */
  Vector<JiggleKey> jiggle_keys;
  for (const int a : rigs.index_range()) {
    Object &rig = *rigs[a];
    JiggleKey key;
    key.object = original_uid(rig);
    BKE_fcurves_id_cb(DEG_get_original_id(&rig.id), [&](ID *, FCurve *curve) {
      const std::string_view path(curve->rna_path());
      key.animated |= !(curve->flag & FCURVE_MUTED) && path.starts_with("pose.bones[") &&
                      path.find(".constraints[") != std::string_view::npos;
    });
    const float4x4 &rig_to_world = rig.object_to_world();
    key.scale = (math::length(rig_to_world.x_axis()) + math::length(rig_to_world.y_axis()) +
                 math::length(rig_to_world.z_axis())) /
                3.0f;
    for (const JiggleBone &bone : rig_bones[a]) {
      key.bones.append(bone.pchan->name);
      key.parents.append(bone.parent);
      key.settings.append(*bone.settings);
      key.settings.last().attachments = {nullptr, nullptr};
      Vector<AttachmentSpec> specs;
      if (bone.settings->flag & JIGGLE_USE_WORLD) {
        for (const PhysicsAttachment &attachment : bone.settings->attachments) {
          AttachmentSpec spec;
          spec.name = attachment.name;
          spec.patch = patch_settings(attachment);
          spec.target = attachment.target ? original_uid(*attachment.target) : key.object;
          spec.strength = attachment.strength;
          spec.max_distance = attachment.max_distance;
          spec.bone_position = attachment.bone_position;
          spec.surface_slide = attachment.mode == PHYSICS_ATTACHMENT_SURFACE_SLIDE;
          specs.append(std::move(spec));
        }
      }
      key.attachments.append(std::move(specs));
      const blender::Bone *rest = bone.pchan->bone_get(rig);
      key.lengths.append(rest ? rest->length : 0.0f);
      float loc[3], quat[4];
      mat4_to_loc_quat(loc, quat, (rig_to_world * float4x4(bone.pchan->pose_mat)).ptr());
      rigid_inputs.append({double3(float3(loc)) * meters_per_unit,
                           double4(quat[0], quat[1], quat[2], quat[3])});
      if (key.animated) {
        const auto &s = *bone.settings;
        rigid_inputs.last().jiggle = xpbd::JiggleControls{
            s.use_frequency ? xpbd::rigid::swing_strength(s.frequency) : s.stiffness,
            s.use_frequency ? xpbd::rigid::swing_damping(s.frequency, s.damping_ratio) : s.damping,
            s.gravity, s.mass, std::max(1e-6, s.radius * key.scale * meters_per_unit),
            s.max_angle, s.max_twist, bool(s.use_frequency), s.joint == JIGGLE_JOINT_HINGE,
            bool(s.flag & JIGGLE_USE_COLLISION)};
      }
    }
    jiggle_keys.append(std::move(key));
  }
  rigid_inputs.extend(recorded_poses);
  for (const RecordedRigid &record : recorded_rigid) {
    if (record.bone.empty()) {
      rigid_keys.append(rigid_key(*DEG_get_evaluated(ctx->depsgraph, record.original)));
    }
  }
  Vector<JointKey> joint_keys;
  Vector<Object *> joint_objects;
  if (rbw && rbw->constraints && !rigid_members.is_empty()) {
    FOREACH_COLLECTION_OBJECT_RECURSIVE_BEGIN (rbw->constraints, joint) {
      const RigidBodyCon *rbc = joint->rigidbody_constraint;
      if (!rbc || !rbc->ob1 || !rbc->ob2) {
        continue;
      }
      const unsigned int first = original_uid(*rbc->ob1);
      const unsigned int second = original_uid(*rbc->ob2);
      if (!rigid_objects.contains(first) || !rigid_objects.contains(second)) {
        continue;
      }
      JointKey key;
      key.object = original_uid(*joint);
      key.settings = *rbc;
      key.settings.ob1 = nullptr;
      key.settings.ob2 = nullptr;
      key.settings.physics_constraint = nullptr;
      key.settings.flag &= ~RBC_FLAG_NEEDS_VALIDATE;
      key.first = first;
      key.second = second;
      key.transform = joint->object_to_world();
      joint_keys.append(key);
      joint_objects.append(joint);
    }
    FOREACH_COLLECTION_OBJECT_RECURSIVE_END;
  }

  const xpbd::FrameInputs empty{};
  /* Baked playback publishes positions without creating a live solver or recording inputs. */
  const bool has_history = cache && !cache->history.empty();
  const xpbd::FrameInputs &known = has_history && whole_frame >= cache->settings.start_frame ?
                                       cache->inputs_at(whole_frame) :
                                       empty;
  bool unsupported_fields = false;
  xpbd::FrameInputs inputs{
      {},
      collision::sample_colliders(
          *ctx, world_collision(world, &scene), meters_per_unit, known.colliders, world),
      force_fields::sample(*ctx, known.fields, unsupported_fields)};
  for (const BodySource &source : sources) {
    inputs.bodies.append(source.inputs);
  }
  if (variable) {
    inputs.flow.transform = double4x4(liquid_object->object_to_world()) * fill->local;
    for (int j = 0; j < 4; j++) {
      inputs.flow.transform[j] *= meters_per_unit;
    }
    inputs.flow.rate = liquid_data->inflow_rate;
    inputs.flow.inherit = liquid_data->inherited_velocity;
    inputs.flow.height = liquid_data->drain_height * meters_per_unit;
  }
  inputs.rigid = rigid_inputs;
  for (const int j : joint_objects.index_range()) {
    if (!animated_path(*joint_objects[j], "rigid_body_constraint.")) {
      inputs.joints.append(std::nullopt);
      continue;
    }
    auto &s = joint_keys[j].settings;
    xpbd::JointControls control{};
    control.axes[0] = {s.limit_lin_x_lower, s.limit_lin_x_upper,
                       s.spring_stiffness_x, s.spring_damping_x,
                       bool(s.flag & RBC_FLAG_USE_LIMIT_LIN_X),
                       bool(s.flag & RBC_FLAG_USE_SPRING_X)};
    control.axes[1] = {s.limit_lin_y_lower, s.limit_lin_y_upper,
                       s.spring_stiffness_y, s.spring_damping_y,
                       bool(s.flag & RBC_FLAG_USE_LIMIT_LIN_Y),
                       bool(s.flag & RBC_FLAG_USE_SPRING_Y)};
    control.axes[2] = {s.limit_lin_z_lower, s.limit_lin_z_upper,
                       s.spring_stiffness_z, s.spring_damping_z,
                       bool(s.flag & RBC_FLAG_USE_LIMIT_LIN_Z),
                       bool(s.flag & RBC_FLAG_USE_SPRING_Z)};
    control.axes[3] = {s.limit_ang_x_lower, s.limit_ang_x_upper,
                       s.spring_stiffness_ang_x, s.spring_damping_ang_x,
                       bool(s.flag & RBC_FLAG_USE_LIMIT_ANG_X),
                       bool(s.flag & RBC_FLAG_USE_SPRING_ANG_X)};
    control.axes[4] = {s.limit_ang_y_lower, s.limit_ang_y_upper,
                       s.spring_stiffness_ang_y, s.spring_damping_ang_y,
                       bool(s.flag & RBC_FLAG_USE_LIMIT_ANG_Y),
                       bool(s.flag & RBC_FLAG_USE_SPRING_ANG_Y)};
    control.axes[5] = {s.limit_ang_z_lower, s.limit_ang_z_upper,
                       s.spring_stiffness_ang_z, s.spring_damping_ang_z,
                       bool(s.flag & RBC_FLAG_USE_LIMIT_ANG_Z),
                       bool(s.flag & RBC_FLAG_USE_SPRING_ANG_Z)};
    control.threshold = s.breaking_threshold;
    control.force = s.breaking_force;
    control.torque = s.breaking_torque;
    control.linear_speed = s.motor_lin_target_velocity;
    control.angular_speed = s.motor_ang_target_velocity;
    control.linear_force = s.motor_lin_max_impulse;
    control.angular_force = s.motor_ang_max_impulse;
    control.enabled = s.flag & RBC_FLAG_ENABLED;
    control.breaking = s.flag & RBC_FLAG_USE_BREAKING;
    control.no_contact = s.flag & RBC_FLAG_DISABLE_COLLISIONS;
    control.linear_motor = s.flag & RBC_FLAG_USE_MOTOR_LIN;
    control.angular_motor = s.flag & RBC_FLAG_USE_MOTOR_ANG;
    inputs.joints.append(control);
    RigidBodyCon layout{};
    layout.type = s.type;
    layout.spring_type = s.spring_type;
    layout.num_solver_iterations = s.num_solver_iterations;
    s = layout;
  }
  /* Bind animated attachments even if they start released. Keep an explicit constraint
   * instead of permanently embedding a point that starts at full strength. */
  const auto collect_links = [&](const Object &owner, Vector<AttachmentSpec> &specs) {
    if (specs.is_empty()) {
      return;
    }
    Set<std::string> paths;
    BKE_fcurves_id_cb(DEG_get_original_id(const_cast<ID *>(&owner.id)), [&](ID *, FCurve *curve) {
      if (!(curve->flag & FCURVE_MUTED)) {
        paths.add(std::string(curve->rna_path()));
      }
    });
    for (AttachmentSpec &spec : specs) {
      const std::string part = ".attachments[\"" + BLI_str_escape(spec.name) + "\"].";
      if (std::none_of(paths.begin(), paths.end(), [&](const std::string &path) {
            return path.find(part) != std::string::npos;
          }))
      {
        for (float2 &weight : spec.bend_weights) {
          weight *= float2(spec.bend);
        }
        continue;
      }
      spec.control = inputs.links.size();
      inputs.links.append({spec.patch, spec.strength, spec.spring_strength,
                           spec.surface_smoothing, spec.eyelet_smoothness, spec.bend});
      spec.patch = {1, 0, 0, 0};
      spec.strength = 1;
      spec.spring_strength = 1;
      spec.surface_smoothing = spec.surface_slide ? 1 : 0;
      spec.eyelet_smoothness = 0;
      spec.bend = double2(1);
    }
  };
  for (BodySource &source : sources) {
    collect_links(*source.object, source.key.attachments);
  }
  for (const int r : rigid_members.index_range()) {
    collect_links(*rigid_members[r], rigid_keys[r].attachments);
  }
  for (const int a : rigs.index_range()) {
    for (auto &specs : jiggle_keys[a].attachments) {
      collect_links(*rigs[a], specs);
    }
  }
  if (unsupported_fields) {
    report(true,
           "Surface, Every Point, Texture, Fluid Flow and particle force fields "
           "are ignored");
  }
  /* An upstream modifier can animate even a completely free soft body. Capture its rest pose
   * at the start of the run and allow editing that pose at the start frame. */
  const auto rebuild_reason = [&]() -> const char * {
    if (!has_history) {
      return "";
    }
    if (cache->liquid && cache->liquid->boundaries != boundaries) {
      return "Liquid boundaries changed";
    }
    if (cache->liquid && cache->liquid->receivers != receivers) {
      return "Liquid interaction changed";
    }
    if (cache->liquid &&
        (!liquid_data || cache->liquid->capacity != (variable ? (liquid_size - overhead) / 3 : 0) ||
         cache->liquid->drain != bool(liquid_data->use_drain) ||
         !cache->liquid->emitter.empty() != bool(liquid_data->use_inflow)))
    {
      return "Liquid flow changed";
    }
    if (cache->liquid_source != fill) {
      return "Liquid source changed";
    }
    if (cache->baked_input_identifier != input_identifier) {
      return "Baked input changed";
    }
    if (!(cache->settings == world_settings)) {
      return "World settings changed";
    }
    if (cache->bodies.size() != sources.size()) {
      return "Group membership changed";
    }
    if (cache->rigid_keys != rigid_keys || cache->joint_keys != joint_keys ||
        cache->jiggle_keys != jiggle_keys || cache->recorded_rigid != recorded_rigid)
    {
      return "Rigid bodies, joints or jiggle bones changed";
    }
    for (const int b : sources.index_range()) {
      const BodySource &source = sources[b];
      const BodyKey &key = cache->keys[b];
      const xpbd::Body &body = cache->bodies[b];
      if (key.object != source.key.object) {
        return "Group membership changed";
      }
      const xpbd::BodyInputs &previous = cache->history.begin()->second.bodies[b];
      if (previous.floor.has_value() != source.inputs.floor.has_value()) {
        return "Floor animation changed";
      }
      xpbd::BodySettings fixed;
      if (previous.pin_damping.size() != source.inputs.pin_damping.size()) {
        return "Pin damping layout changed";
      }
      if (previous.animate_skin != source.inputs.animate_skin) {
        return "Skin animation changed";
      }
      if (previous.tissue.has_value() != source.inputs.tissue.has_value()) {
        return "Tissue animation changed";
      }
      if (previous.fabric.has_value() != source.inputs.fabric.has_value()) {
        return "Fabric animation changed";
      }
      const bool dynamic = source.inputs.floor || source.inputs.tissue || source.inputs.fabric;
      if (dynamic || !body.settings.pin_damping.is_empty()) {
        fixed = source.settings;
        fixed.pin_damping = body.settings.pin_damping;
      }
      if (source.inputs.fabric) {
        if (fixed.strand.oriented != body.settings.strand.oriented ||
            fixed.strand.clump_size != body.settings.strand.clump_size ||
            fixed.shell.directional != body.settings.shell.directional) {
          return "Fabric layout changed";
        }
        fixed.strand = body.settings.strand;
        fixed.shell = body.settings.shell;
        fixed.damping = body.settings.damping;
        fixed.pressure_scale = body.settings.pressure_scale;
        fixed.target_volume = body.settings.target_volume;
        fixed.sewing_force = body.settings.sewing_force;
      }
      if (source.inputs.tissue) {
        for (auto property : {&xpbd::BodySettings::density, &xpbd::BodySettings::shear_compliance,
                              &xpbd::BodySettings::volume_compliance, &xpbd::BodySettings::damping,
                              &xpbd::BodySettings::plasticity})
        {
          if ((fixed.*property).weights != (body.settings.*property).weights) {
            return "Painted weights changed";
          }
          fixed.*property = body.settings.*property;
        }
        fixed.yield_strain = body.settings.yield_strain;
        fixed.recovery_rate = body.settings.recovery_rate;
        fixed.fiber_modulus = body.settings.fiber_modulus;
        fixed.fiber_direction = body.settings.fiber_direction;
      }
      if (source.inputs.floor) {
        fixed.floor_height = body.settings.floor_height;
        fixed.floor_friction = body.settings.floor_friction;
        fixed.use_floor = body.settings.use_floor;
      }
      if (!(body.settings == ((dynamic || !body.settings.pin_damping.is_empty()) ? fixed : source.settings))) {
        return "Material or solver settings changed";
      }
      if (body.points.size() != source.input.size() || !(key.surface == source.key.surface) ||
          key.pins.as_span() != source.key.pins.as_span() ||
          key.triangles.as_span() != source.key.triangles.as_span() ||
          key.cloth_fit != source.key.cloth_fit || key.fit_warning != source.key.fit_warning ||
          key.cells.as_span() != source.key.cells.as_span() ||
          key.attachments.as_span() != source.key.attachments.as_span() ||
          key.strands.as_span() != source.key.strands.as_span() ||
          (time == world_settings.start_frame && known.bodies[b].guides != source.inputs.guides))
      {
        return "Topology, pins or attachments changed";
      }
      if ((!source.has_animated_input || time == world_settings.start_frame) &&
          cache->particles.rest.as_span().slice(body.points) != source.input.as_span())
      {
        return "Rest geometry changed";
      }
    }
    return nullptr;
  };
  const bool checking_prefix = point_cache.physics_rebake == PHYS_REBAKE_VERIFY;
  const bool can_write = !preview && DEG_is_active(ctx->depsgraph) &&
                         (partial ? point_cache.physics_rebake == PHYS_REBAKE_WRITE :
                                    !(point_cache.flag & PTCACHE_BAKED));
  bool solver_changed = false;
  if (const char *reason = rebuild_reason()) {
    if (can_write && !partial && (cache || time == start || (point_cache.flag & PTCACHE_OUTDATED))) {
      BKE_ptcache_id_clear(&pid, PTCACHE_CLEAR_ALL, 0);
    }
    runtime.reset();
    runtime = std::make_shared<TetSoftbodyCache>();
    cache = runtime.get();
    solver_changed = true;
    cache->slot = &point_cache;
    cache->invalidation_reason = reason;
    cache->settings = world_settings;
    cache->liquid_source = fill;
    if (fill) {
      auto &tank = *(cache->liquid = std::make_unique<xpbd::liquid::Tank>());
      tank.bounded = false;
      tank.boundaries = boundaries;
      tank.live_bodies = members.size();
      tank.receivers = receivers;
      if (absorbing) {
        tank.initial.retained.resize(wet_size);
        tank.owners.resize(wet_size);
        for (int i : members.index_range()) {
          for (int v : layout_ranges[i]) {
            tank.owners[v] = i;
          }
        }
      }
      tank.initial.wetness.resize(wet_size);
      for (int i = members.size(); i < sources.size(); i++) {
        if (!sources[i].kinematic_surface && !sources[i].key.surface.object_faces.is_empty()) {
          tank.recorded_surfaces.push_back(i);
        }
      }
      tank.lower = double3(0);
      tank.spacing = fill->spacing;
      tank.density = fill->density;
      tank.viscosity = fill->viscosity;
      tank.surface_tension = fill->surface_tension;
      tank.iterations = fill->iterations;
      if (variable) {
        tank.capacity = (liquid_size - overhead) / 3;
        tank.drain = liquid_data->use_drain;
      }
      if (liquid_data->use_inflow) {
        tank.emitter = fill->fill;
        for (double3 &p : tank.emitter) {
          p /= meters_per_unit;
        }
      }
      else {
        tank.initial.positions = fill->fill;
        tank.initial.velocities.resize(fill->fill.size(), double3(0));
        if (variable) {
          tank.initial.ids.resize(fill->fill.size());
          std::iota(tank.initial.ids.begin(), tank.initial.ids.end(), 0);
          tank.initial.next_id = int(fill->fill.size());
        }
      }
    }
    cache->baked_input_identifier = input_identifier;
    cache->invalid_collider_targets = std::move(invalid_colliders);
    /* Rigid-only groups have no particle buffers to upload. */
    const bool automatic = world_settings.device == xpbd::Device::Auto &&
                           rigid_targets.is_empty() && prefer_cuda(sources);
    /* Coupled and variable-count groups synchronize with host bodies each tick. Keep
     * those opt-in until they also beat CPU on full shots. */
    const bool auto_liquid = fill && world_settings.device == xpbd::Device::Auto &&
                             !variable && fill->fill.size() >= 4096 && sources.is_empty() &&
                             rigid_targets.is_empty() && inputs.colliders.empty();
    if (fill && (world_settings.device == xpbd::Device::CUDA || auto_liquid)) {
      const auto &tank = *cache->liquid;
      const int capacity = tank.capacity ? tank.capacity : int(tank.initial.positions.size());
      cache->liquid_device = xpbd::create_cuda_solver(cache->device_error);
      if (cache->liquid_device &&
          !cache->liquid_device->reserve_liquid(capacity, cache->device_error))
      {
        cache->liquid_device.reset();
      }
      if (!cache->liquid_device && auto_liquid) {
        cache->device_error.clear();
      }
      else if (!cache->liquid_device) {
        report(false, "CUDA liquid: %s", cache->device_error.c_str());
        runtime.reset();
        return;
      }
    }
    const bool painted = std::any_of(sources.begin(), sources.end(), [](const BodySource &s) {
      return !s.inputs.painted_wetness.is_empty();
    });
    if (painted && !fill && world_settings.device == xpbd::Device::CUDA) {
      report(true, "Painted wet guides use the CPU solver");
    }
    if (!fill && !painted && (world_settings.device == xpbd::Device::CUDA || automatic) && !sources.is_empty()) {
      cache->device_solver = xpbd::create_cuda_solver(cache->device_error);
      if (!cache->device_solver && automatic) {
        cache->device_error.clear();
      }
      else if (!cache->device_solver) {
        report(false, "CUDA physics: %s", cache->device_error.c_str());
        runtime.reset();
        return;
      }
    }
    cache->steps_per_frame = steps_per_frame;
    for (BodySource &source : sources) {
      const std::optional<int> added = xpbd::add_deformable_body(*cache,
                                                                 source.settings,
                                                                 source.input,
                                                                 source.key.cells,
                                                                 source.key.triangles,
                                                                 source.key.strands,
                                                                 source.key.pins,
                                                                 source.key.surface,
                                                                 source.kinematic_surface,
                                                                 source.key.cloth_fit);
      if (!added) {
        const char *error = source.key.cells.is_empty() && source.key.triangles.is_empty() ?
                                "Expected tetrahedra from Tetrahedralize, or faces for cloth" :
                                "Every vertex needs a tetrahedron, face or strand edge";
        if (source.object == ctx->object) {
          report(false, "%s", error);
        }
        else {
          report(false, "%s: %s", source.object->id.name + 2, error);
        }
        runtime.reset();
        return;
      }
      cache->bodies[*added].rest_transform = source.rest_transform;
      cache->bodies[*added].sliding_volume = source.has_sliding_volume();
      if (source.settings.fiber_modulus > 0.0 && cache->bodies[*added].volume) {
        /* Use the same initial world transform as the tetrahedral rest positions. */
        auto &cells = cache->bodies[*added].volume->cells;
        for (const int i : cells.index_range()) {
          xpbd::Tetrahedron &tet = cells[i];
          const auto &axes = source.settings.fiber_axes;
          const double3 direction = axes.is_empty() || math::is_zero(axes[i]) ?
                                        source.rest_fiber :
                                        math::normalize(source.rest_transform * axes[i]);
          tet.fiber = tet.rest_inverse * direction;
          tet.fiber_compliance = 6.0 * std::abs(tet.inverse_rest_determinant) /
                                 source.settings.fiber_modulus;
        }
      }
      if (!source.kinematic_surface) {
        xpbd::set_skin(*cache, cache->bodies[*added], source.skin, source.has_sliding_volume());
      }
      cache->keys.append(source.key);
    }
    /* Bind attachments once every body of the world is in place. Those to rigid bodies wait for
     * the rigid bodies. */
    const auto preview_for = [&](const int b, const AttachmentSpec &spec)
        -> AttachmentPreview * {
      const BodySource &source = sources[b];
      const ModifierData *modifier = find_body_modifier(*source.object);
      if (!modifier || modifier->type != eModifierType_TetrahedralSoftbody) {
        return nullptr;
      }
      return &cache->preview_anchors.lookup_or_add_default(
          {source.key.object, spec.attachment_index});
    };
    cache->animated_links.resize(inputs.links.size());
    const auto link_counts = [&](int b) {
      const auto *set = b >= 0 ? cache->bodies[b].attachments : nullptr;
      return std::array<int64_t, 6>{set ? set->attachments.size() : 0, cache->pivots.size(),
                                    cache->sliders.size(), cache->eyelets.size(),
                                    cache->rigid ? cache->rigid->attachments.size() : 0,
                                    cache->rigid ? cache->rigid->body_attachments.size() : 0};
    };
    const auto record_links = [&](int b, const AttachmentSpec &spec, const auto &before) {
      if (spec.control < 0) {
        return;
      }
      const auto after = link_counts(b);
      auto &range = cache->animated_links[spec.control];
      range.body = b;
      int i = 0;
      for (IndexRange *part : {&range.links, &range.pivots, &range.sliders, &range.eyelets,
                               &range.rigid, &range.pairs})
      {
        *part = IndexRange(before[i], after[i] - before[i]);
        i++;
      }
      for (const int j : range.pivots) {
        range.bend_weights.append({cache->pivots[j].stiffness, cache->pivots[j].damping});
      }
      for (const int j : range.sliders) {
        range.frequency_scale.append(cache->sliders[j].frequency);
      }
    };
    Vector<std::pair<int, const AttachmentSpec *>> rigid_specs;
    for (const int b : sources.index_range()) {
      for (const AttachmentSpec &spec : sources[b].key.attachments) {
        const auto before = link_counts(b);
        if (spec.guide >= 0) {
          const char *error = spec.target == sources[b].key.object ? "Choose an eyelet guide object" :
              cache->bind_eyelet(b, spec.guide, sources[b].inputs.guides[spec.guide],
                                 spec.points, spec.unrestricted, spec.max_distance, spec.eyelet_smoothness, spec.routed);
          if (error) {
            report(true, "%s: %s", sources[b].object->id.name + 2, error);
          }
          record_links(b, spec, before);
          continue;
        }
        const int64_t target = attachment_targets.first_index_of_try(spec.target);
        if (target == -1 && rigid_targets.contains(spec.target)) {
          if (spec.surface_slide || spec.pivot) {
            report(true,
                   "%s: This attachment mode requires a target with mesh faces",
                   sources[b].object->id.name + 2);
            continue;
          }
          rigid_specs.append({b, &spec});
          continue;
        }
        if (target == -1) {
          report(true,
                 "%s: An attachment's target does not simulate in this world",
                 sources[b].object->id.name + 2);
          continue;
        }
        const int64_t offset = cache->bodies[b].points.start();
        Array<int> points(spec.points.size());
        for (const int i : points.index_range()) {
          points[i] = int(spec.points[i] + offset);
        }
        const xpbd::Body &target_body = cache->bodies[target];
        if ((spec.surface_slide || spec.pivot) && target_body.boundary_faces.is_empty() &&
            target_body.shell_faces.is_empty())
        {
          report(true,
                 "%s: This attachment mode requires a target with mesh faces",
                 sources[b].object->id.name + 2);
          continue;
        }
        const xpbd::SlideSettings slide{
            spec.spring_strength, spec.surface_smoothing, spec.slide_weights};
        auto *lines = preview_for(b, spec);
        xpbd::add_attachments(*cache,
                              cache->bodies[b],
                              points,
                              target_body,
                              spec.max_distance,
                              spec.strength,
                              spec.surface_slide ? &slide : nullptr,
                              lines ? &lines->surface : nullptr,
                              spec.bend_weights,
                              spec.patch);
        record_links(b, spec, before);
      }
    }
    if (cache->device_solver) {
      for (const xpbd::Body &body : cache->bodies) {
        if (!body.settings.region_weights.is_empty() && body.volume &&
            (!body.volume->plastic.is_empty() || !body.volume->pressure.is_empty() ||
             (body.attachments && body.attachments->has_patch)))
        {
          report(true, "Plastic, pressure or patch-coupled muscle constraints use the CPU");
          break;
        }
      }
    }
    if (!rigid_targets.is_empty()) {
      cache->rigid = std::make_unique<xpbd::RigidContents>();
      xpbd::RigidContents &rigid = *cache->rigid;
      if (!fill && world_settings.device == xpbd::Device::CUDA && !cache->device_solver) {
        cache->rigid_device = xpbd::create_cuda_solver(cache->device_error);
        if (!cache->rigid_device) {
          report(false, "CUDA physics: %s", cache->device_error.c_str());
          runtime.reset();
          return;
        }
      }
      rigid.world.device = cache->device_solver ? cache->device_solver.get() :
                                                  cache->rigid_device.get();
      if (members.is_empty()) {
        rigid.attachment_iterations = rbw ? std::max(1, int(rbw->num_solver_iterations)) : 8;
      }
      Vector<rbRigidBody *> handles;
      for (const int r : rigid_members.index_range()) {
        Object &member = *rigid_members[r];
        const xpbd::RigidInputs &pose = rigid_inputs[r];
        const float loc[3] = {float(pose.location.x), float(pose.location.y), float(pose.location.z)};
        const float rot[4] = {float(pose.rotation.x),
                              float(pose.rotation.y),
                              float(pose.rotation.z),
                              float(pose.rotation.w)};
        rbCollisionShape *shape = BKE_rigidbody_shape_new(rbw, &member);
        rbRigidBody *body = BKE_rigidbody_body_new(&member, shape, loc, rot);
        xpbd::rigid::RigidBody &solver_body = RB_xpbd_body(body);
        solver_body.scale = double3(rigid_keys[r].scale) * meters_per_unit;
        solver_body.collision_groups = BKE_rigidbody_collision_groups(member.rigidbody_object);
        xpbd::RigidMember entry;
        entry.object = original_uid(member);
        entry.shape = shape;
        entry.body = body;
        entry.rest_position = solver_body.state.position;
        entry.rest_rotation = solver_body.state.rotation;
        entry.kinematic = solver_body.kinematic || !(solver_body.mass > 0.0);
        entry.use_collision = !(member.rigidbody_object->flag & RBO_FLAG_NO_COLLISION);
        rigid.members.append(entry);
        rigid.world.add_body(solver_body);
        handles.append(body);
      }
      for (const int j : joint_objects.index_range()) {
        Object &joint = *joint_objects[j];
        const RigidBodyCon &rbc = *joint.rigidbody_constraint;
        const int first = int(rigid_objects.first_index_of(joint_keys[j].first));
        const int second = int(rigid_objects.first_index_of(joint_keys[j].second));
        float loc[3], rot[4];
        mat4_to_loc_quat(loc, rot, joint.object_to_world().ptr());
        mul_v3_fl(loc, float(meters_per_unit));
        rbConstraint *con = BKE_rigidbody_constraint_new(
            &joint, handles[first], handles[second], loc, rot);
        if (!con) {
          continue;
        }
        rigid.joints.append(con);
        xpbd::rigid::RigidJoint &solver_joint = RB_xpbd_joint(con);
        solver_joint.disable_collisions = rbc.flag & RBC_FLAG_DISABLE_COLLISIONS;
        rigid.world.add_joint(solver_joint);
      }
      /* Each jiggle bone is a capsule from its head to its tail. */
      for (const int a : rigs.index_range()) {
        const JiggleKey &key = jiggle_keys[a];
        const int first_link = rigid.jiggle.size();
        const int first_member = rigid.members.size();
        for (const int b : key.bones.index_range()) {
          const bJiggleConstraint &settings = key.settings[b];
          const xpbd::RigidInputs &pose = rigid_inputs[rigid.members.size()];
          const double scale = key.scale * meters_per_unit;
          const double length = std::max(double(key.lengths[b]) * scale, 1e-6);
          const xpbd::rigid::Rotation bone = xpbd::rigid::normalize(
              {pose.rotation.x, pose.rotation.y, pose.rotation.z, pose.rotation.w});
          xpbd::RigidMember member = xpbd::make_capsule_member(
              std::max(double(settings.radius) * scale, 1e-6),
              length,
              settings.mass,
              pose.location + xpbd::rigid::rotate(bone, double3(0.0, 0.5 * length, 0.0)),
              bone * xpbd::jiggle_body_to_bone());
          xpbd::rigid::RigidBody &body = RB_xpbd_body(member.body);
          /* The link damps the bone's motion relative to its animation instead. */
          body.linear_damping = 0.0;
          body.angular_damping = 0.0;
          body.gravity_factor = settings.gravity;
          /* At full stiffness the bone follows its animation, placed by its link. */
          body.kinematic = !settings.use_frequency && settings.stiffness >= 1.0f;
          xpbd::JiggleLink link;
          link.member = rigid.members.size();
          link.parent = key.parents[b] >= 0 ? first_link + key.parents[b] : -1;
          link.length = length;
          link.stiffness = settings.stiffness;
          link.damping = settings.damping;
          link.use_frequency = settings.use_frequency;
          if (link.use_frequency) {
            link.stiffness = xpbd::rigid::swing_strength(settings.frequency);
            link.damping = xpbd::rigid::swing_damping(settings.frequency, settings.damping_ratio);
          }
          link.max_angle = settings.max_angle;
          link.max_twist = settings.max_twist;
          link.hinge = settings.joint == JIGGLE_JOINT_HINGE;
          rigid.members.append(member);
          rigid.world.add_body(body);
          rigid.jiggle.append(link);
        }
        /* The bones of one rig don't collide with each other. */
        for (const int i : IndexRange(first_member, rigid.members.size() - first_member)) {
          for (const int j : IndexRange(i + 1, rigid.members.size() - i - 1)) {
            rigid.world.ignore_pair(rigid.body(i), rigid.body(j));
          }
        }
      }
    }
    for (const int i : recorded_rigid.index_range()) {
      const RecordedRigid &record = recorded_rigid[i];
      Object *target = DEG_get_evaluated(ctx->depsgraph, record.original);
      const xpbd::RigidInputs &pose = recorded_poses[i];
      xpbd::RigidMember member;
      if (record.bone.empty()) {
        const float3 loc(pose.location);
        const float4 rot(pose.rotation);
        member.shape = BKE_rigidbody_shape_new(rbw, target);
        member.body = BKE_rigidbody_body_new(target, member.shape, loc, rot);
        RB_xpbd_body(member.body).scale = double3(math::to_scale(target->object_to_world())) *
                                         meters_per_unit;
      }
      else {
        member = xpbd::make_capsule_member(record.radius, record.length, 1.0, pose.location,
                    {pose.rotation.x, pose.rotation.y, pose.rotation.z, pose.rotation.w});
      }
      auto &body = RB_xpbd_body(member.body);
      member.rest_position = body.state.position;
      member.rest_rotation = body.state.rotation;
      member.kinematic = true;
      member.use_collision = true;
      body.kinematic = true;
      cache->rigid->members.append(member);
      cache->rigid->world.add_body(body);
    }
    cache->recorded_rigid = recorded_rigid;
    cache->jiggle_keys = jiggle_keys;
    /* A point near a rigid body's surface at rest is glued to the body where it is. */
    for (const auto &[b, spec] : rigid_specs) {
      const auto before = link_counts(b);
      Vector<int> candidates;
      for (const int m : rigid_targets.index_range()) {
        if (rigid_targets[m] == spec->target) {
          candidates.append(m);
          cache->rigid->body(m).update_geometry();
          /* A body doesn't touch what it is attached to. */
          if (spec->patch.capacity == 0) {
            cache->rigid->no_contact.append_non_duplicates(int2(m, b));
          }
        }
      }
      const int64_t offset = cache->bodies[b].points.start();
      auto *lines = preview_for(b, *spec);
      const int first = cache->rigid->attachments.size();
      for (const int point : spec->points) {
        const int index = int(point + offset);
        const double3 &position = cache->particles.rest[index];
        int nearest = -1;
        double best = spec->max_distance;
        double3 nearest_normal(0.0);
        for (const int m : candidates) {
          double side = 0.0;
          double3 normal;
          const double distance = xpbd::rigid::surface_distance(
              cache->rigid->body(m), position, side, normal);
          if (distance <= best) {
            best = distance;
            nearest = m;
            nearest_normal = normal;
          }
        }
        if (nearest == -1) {
          continue;
        }
        const xpbd::rigid::Body &state = cache->rigid->body(nearest).state;
        const double3 local = xpbd::rigid::rotate(xpbd::rigid::conjugate(state.rotation),
                                                  position - state.position);
        cache->rigid->attachments.append({nearest, int3(index), local, spec->strength});
        if (lines) {
          const double3 surface_local = xpbd::rigid::rotate(
              xpbd::rigid::conjugate(state.rotation), position - best * nearest_normal - state.position);
          lines->rigid.append({index, nearest, surface_local});
        }
      }
      record_links(b, *spec, before);
      if (spec->patch.enabled()) {
        auto links = cache->rigid->attachments.as_mutable_span().drop_front(first);
        Vector<int> matched;
        for (const auto &link : links) {
          matched.append(link.points.x);
        }
        const auto shares = xpbd::patch_shares(
            cache->particles, cache->bodies[b], matched, spec->patch.falloff);
        for (const int i : links.index_range()) {
          links[i].binding.assign(spec->patch, shares[i]);
        }
      }
    }
    const auto bind_rigid = [&](const int r,
                                const AttachmentSpec &spec,
                                const Span<double3> anchors,
                                const Object &owner,
                                const bool from_bone) {
      if (spec.surface_slide) {
        report(true, "%s: Surface Slide requires a deformable source", owner.id.name + 2);
        return;
      }
      if (anchors.is_empty() || spec.strength <= 0.0) {
        return;
      }
      xpbd::RigidContents &rigid = *cache->rigid;
      xpbd::rigid::RigidBody &body = rigid.body(r);
      const double max_distance = spec.max_distance * meters_per_unit;
      const int target = attachment_targets.first_index_of_try(spec.target);
      if (target < 0) {
        Vector<int> candidates;
        for (const int m : rigid_targets.index_range()) {
          if (m != r && rigid_targets[m] == spec.target) {
            rigid.body(m).update_geometry();
            candidates.append(m);
          }
        }
        if (candidates.is_empty()) {
          report(
              true, "%s: No other attachment target in this simulation group", owner.id.name + 2);
          return;
        }
        for (const double3 &point : anchors) {
          int nearest = -1;
          double best = max_distance;
          for (const int candidate : candidates) {
            double side = 0.0;
            double3 normal;
            const double distance = std::abs(
                xpbd::rigid::surface_distance(rigid.body(candidate), point, side, normal));
            if (distance <= best) {
              nearest = candidate;
              best = distance;
            }
          }
          if (nearest >= 0) {
            auto &other = rigid.body(nearest);
            const auto local_point = [&](const xpbd::rigid::Body &state) {
              return xpbd::rigid::rotate(xpbd::rigid::conjugate(state.rotation),
                                         point - state.position);
            };
            rigid.body_attachments.append(
                {r, nearest, local_point(body.state), local_point(other.state), spec.strength});
          }
        }
        return;
      }
      if (from_bone || sources[target].kinematic_surface) {
        xpbd::add_rigid_surface_attachments(
            *cache, r, anchors, cache->bodies[target], max_distance, spec.strength);
        if (spec.patch.capacity == 0) {
          rigid.no_contact.append_non_duplicates(int2(r, target));
        }
        return;
      }
      /* Preserve existing rigid vertex-group bindings to individual deformable points. */
      const IndexRange points = cache->bodies[target].points;
      Set<int> held;
      if (spec.patch.capacity == 0) {
        if (spec.patch.capacity == 0) {
          rigid.no_contact.append_non_duplicates(int2(r, target));
        }
      }
      for (const double3 &position : anchors) {
        int nearest = -1;
        double best = max_distance;
        for (const int point : points) {
          const double distance = math::distance(cache->particles.rest[point], position);
          if (distance <= best) {
            best = distance;
            nearest = point;
          }
        }
        if (nearest == -1 || held.contains(nearest)) {
          continue;
        }
        /* The target's point is glued to the rigid body where it is at rest. */
        held.add(nearest);
        const double3 local = xpbd::rigid::rotate(xpbd::rigid::conjugate(body.state.rotation),
                                                  cache->particles.rest[nearest] -
                                                      body.state.position);
        cache->rigid->attachments.append({r, int3(nearest), local, spec.strength});
      }
    };
    const auto bind_patch = [&](const int r,
                                const AttachmentSpec &spec,
                                const Span<double3> anchors,
                                const Object &owner,
                                const bool from_bone) {
      auto &rigid = *cache->rigid;
      const int first = rigid.attachments.size();
      const int first_pair = rigid.body_attachments.size();
      const auto before = link_counts(-1);
      bind_rigid(r, spec, anchors, owner, from_bone);
      record_links(-1, spec, before);
      if (!spec.patch.enabled()) {
        return;
      }
      const auto distribute = [&](auto links, auto local) {
        if (links.is_empty()) {
          return;
        }
        double3 center(0);
        for (const auto &link : links) {
          center += local(link);
        }
        center /= double(links.size());
        double radius = 1e-12;
        for (const auto &link : links) {
          radius = std::max(radius, math::distance(center, local(link)));
        }
        const auto share = [&](const auto &link) {
          const double u = math::distance(center, local(link)) / radius;
          return std::max(0.001, 1.0 - spec.patch.falloff * u * u);
        };
        double total = 0;
        for (const auto &link : links) {
          total += share(link);
        }
        for (auto &link : links) {
          link.binding.assign(spec.patch, share(link) / total);
        }
      };
      distribute(rigid.attachments.as_mutable_span().drop_front(first),
                 [](const auto &link) { return link.local; });
      distribute(rigid.body_attachments.as_mutable_span().drop_front(first_pair),
                 [](const auto &link) { return link.local_a; });
    };
    for (const int r : rigid_members.index_range()) {
      const Object &member = *rigid_members[r];
      const Mesh *mesh = reinterpret_cast<const Mesh *>(member.runtime->data_orig);
      if (!mesh) {
        continue;
      }
      const double4x4 to_world(member.object_to_world());
      for (const AttachmentSpec &spec : rigid_keys[r].attachments) {
        Vector<double3> anchors;
        for (const int vertex : spec.points) {
          anchors.append(math::transform_point(to_world, double3(mesh->vert_positions()[vertex])) *
                         meters_per_unit);
        }
        bind_patch(r, spec, anchors, member, false);
      }
    }
    int bone_index = rigid_members.size();
    for (const int a : rigs.index_range()) {
      const JiggleKey &key = jiggle_keys[a];
      for (const int b : key.bones.index_range()) {
        const xpbd::RigidInputs &pose = rigid_inputs[bone_index];
        const xpbd::rigid::Rotation rotation{
            pose.rotation.x, pose.rotation.y, pose.rotation.z, pose.rotation.w};
        for (const AttachmentSpec &spec : key.attachments[b]) {
          const double length = key.lengths[b] * key.scale * meters_per_unit;
          const double3 anchor = pose.location +
                                 xpbd::rigid::rotate(rotation,
                                                     double3(0, length * spec.bone_position, 0));
          bind_patch(bone_index, spec, {&anchor, 1}, *rigs[a], true);
        }
        bone_index++;
      }
    }
    cache->rigid_keys = rigid_keys;
    cache->joint_keys = joint_keys;
    cache->reset();
    cache->history_end = cache->frame;
    cache->history.emplace(cache->frame, inputs);
  }
  else if (timing_changed ||
           std::any_of(sources.index_range().begin(), sources.index_range().end(), [&](int b) {
             return !sources[b].inputs.animate_skin && cache->bodies[b].skin != sources[b].skin;
           }))
  {
    solver_changed = true;
    cache->invalidation_reason = timing_changed ? "Frame rate changed" : "Skin settings changed";
    /* Keep the original rest mesh and replay the recorded pin, collider and field
     * trajectories. */
    for (const int b : sources.index_range()) {
      if (!sources[b].inputs.animate_skin && cache->bodies[b].skin != sources[b].skin) {
        xpbd::set_skin(*cache, cache->bodies[b], sources[b].skin, sources[b].has_sliding_volume());
      }
    }
    cache->steps_per_frame = steps_per_frame;
    cache->reset();
    if (can_write && !partial) {
      BKE_ptcache_id_clear(&pid, PTCACHE_CLEAR_ALL, 0);
    }
  }
  {
    int64_t offset = frame_size;
    for (const auto item : cache->preview_anchors.items()) {
      if (item.value.size() == 0) {
        continue;
      }
      const int m = layout_objects.first_index_of(item.key.first);
      const int count = int(2 * item.value.size());
      add_frame_member(*members[m], count, preview_member_name(item.key.second).c_str());
      preview_ranges.append({item.key, IndexRange(offset, count)});
      offset += count;
    }
    if (offset != frame_size) {
      world_frame.reinitialize(offset);
      frame.positions = world_frame.as_mutable_span();
    }
  }
  if (!partial && !solver_changed && time == whole_frame && whole_frame <= cache->history_end) {
    const xpbd::FrameInputs &saved = cache->inputs_at(whole_frame);
    if (saved == inputs) {
      if (!preview && !baked && !(point_cache.flag & PTCACHE_REDO_NEEDED) &&
          BKE_ptcache_id_exist(&pid, whole_frame) &&
          cache_read(time) == PTCACHE_READ_EXACT && frame.has_positions &&
          !frame.error)
      {
        publish_links(world_frame);
        cache->diagnostic_stats = {};
        cache->lines.clear();
        publish(world_frame, time);
        return;
      }
    }
    else if (can_write) {
      const bool body_edit = !std::equal(
          saved.bodies.begin(),
          saved.bodies.end(),
          inputs.bodies.begin(),
          inputs.bodies.end(),
          [](const xpbd::BodyInputs &a, const xpbd::BodyInputs &b) {
            return a.collision == b.collision && a.pin_strengths == b.pin_strengths &&
                   a.cloth_fit == b.cloth_fit && a.contraction == b.contraction &&
                   a.region_activation == b.region_activation &&
                   a.tightness == b.tightness && a.pressure == b.pressure &&
                   a.root_roll == b.root_roll && a.rest_twist == b.rest_twist;
          });
      if (body_edit || saved.colliders != inputs.colliders || saved.fields != inputs.fields) {
        cache->invalidation_reason = body_edit ? "Body controls changed" :
                                     saved.colliders != inputs.colliders ? "Colliders changed" :
                                                                          "Force fields changed";
        BKE_ptcache_id_clear(&pid, PTCACHE_CLEAR_ALL, 0);
      }
      else {
        cache->invalidation_reason = "Animated inputs changed";
        BKE_ptcache_id_clear(&pid, PTCACHE_CLEAR_AFTER, whole_frame - 1);
        point_cache.last_exact = std::min(point_cache.last_exact, whole_frame - 1);
      }
    }
  }

  /* The depsgraph and scene are only valid during this evaluation. */
  cache->fields = [depsgraph = ctx->depsgraph, scene = &scene, meters_per_unit](
                      const xpbd::Fields &fields) -> std::unique_ptr<xpbd::FieldEvaluator> {
    return std::make_unique<force_fields::Evaluator>(fields, depsgraph, scene, meters_per_unit);
  };
  const double start_time = BLI_time_now_seconds();
  cache->diagnostics = (group.overrides & PHYS_GROUP_DIAGNOSTICS) != 0;
  cache->diagnostic_owner = original_uid(*ctx->object);
  xpbd::advance_to_frame(*cache, time, inputs);
  cache->solve_ms = float((BLI_time_now_seconds() - start_time) * 1000.0);

  xpbd::Particles &particles = cache->particles;
  const double sample_step = cache->step_at_frame(time);
  Array<double3> sampled_positions;
  Vector<float4x4> rigid_output;
  const auto sample_links = [&]() {
    if (cache->liquid) {
      xpbd::liquid::Profile profile(xpbd::liquid::Profile::Transfer);
      const auto &state = cache->liquid->state;
      for (int64_t i = 0; i < wet_size; i++) {
        const xpbd::liquid::Retention water = absorbing ? state.retained[i] :
                                                          xpbd::liquid::Retention{};
        world_frame[wet_start + i] = float3(state.wetness[i],
                                             water.count * cache->liquid->particle_mass(),
                                             water.elapsed);
      }
      auto records = world_frame.as_mutable_span().slice(liquid_start, liquid_size);
      if (variable) {
        records.fill(float3(0));
        records[0] = float3(state.positions.size(), state.next_id, state.drained);
        records[1] = float3(state.remainder, state.limited, 0);
        if (absorbing) {
          records.last() = float3(state.stored, state.evaporated, state.released);
        }
      }
      for (int i = 0; i < int(state.positions.size()); i++) {
        const int k = variable ? 3 + 3 * i : 2 * i;
        if (variable) {
          records[k - 1].x = float(state.ids[i]);
        }
        records[k] = float3(state.positions[i] / meters_per_unit);
        records[k + 1] = float3(state.velocities[i] / meters_per_unit);
      }
    }
    sample_diagnostics(*cache, meters_per_unit);
    for (const int r : route_members.index_range()) {
      const int m = route_members[r].x;
      const int64_t k = route_start + 2 * r;
      world_frame[k] = float3(-1);
      world_frame[k + 1] = float3(0);
      for (const int i : cache->eyelets.index_range()) {
        const auto &eyelet = cache->eyelets[i];
        if (!eyelet.routed || eyelet.body != m || eyelet.guide != route_members[r].y) {
          continue;
        }
        const int base = cache->bodies[m].points.start();
        const auto &p = cache->eyelet_positions[i];
        world_frame[k] = float3(eyelet.chain[0] - base, eyelet.chain[1] - base, p.edge + p.fraction);
        world_frame[k + 1] = float3(math::transform_point(
            double4x4(members[m]->world_to_object()), sources[m].inputs.guides[eyelet.guide] / meters_per_unit));
      }
    }
    const auto &positions = particles.positions;
    for (const auto &[key, range] : preview_ranges) {
      const AttachmentPreview &anchors = cache->preview_anchors.lookup(key);
      int64_t i = range.start();
      for (const xpbd::AttachmentPreviewAnchor &anchor : anchors.surface) {
        int3 face = anchor.triangle;
        double3 w = anchor.weights;
        if (anchor.slider >= 0) {
          const auto &slider = cache->sliders[anchor.slider];
          const auto &current = cache->slide_states[anchor.slider].current;
          face = cache->slide_surfaces[slider.surface].faces[current.face];
          w = current.weights;
        }
        world_frame[i++] = float3(positions[anchor.point] / meters_per_unit);
        world_frame[i++] = float3((positions[face.x] * w.x + positions[face.y] * w.y +
                                   positions[face.z] * w.z) / meters_per_unit);
      }
      for (const RigidPreviewAnchor &anchor : anchors.rigid) {
        const auto &state = cache->rigid->body(anchor.rigid).state;
        world_frame[i++] = float3(positions[anchor.point] / meters_per_unit);
        world_frame[i++] = float3((state.position + xpbd::rigid::rotate(state.rotation, anchor.local)) /
                                  meters_per_unit);
      }
    }
  };
  if (sample_step > std::floor(cache->step_at_frame(cache->frame))) {
    /* Preserve path-dependent material and contact state. Keep the sampled
     * positions for output and restore the solver to its last completed tick. */
    auto saved = cache->snapshot();
    const double sample_start = BLI_time_now_seconds();
    xpbd::advance(*cache, time, inputs, true);
    cache->solve_ms += float((BLI_time_now_seconds() - sample_start) * 1000.0);
    sample_links();
    sampled_positions = std::move(particles.positions);
    rigid_output = rigid_transforms(*cache, meters_per_unit);
    cache->restore(std::move(saved));
  }
  else {
    sample_links();
    rigid_output = rigid_transforms(*cache, meters_per_unit);
  }
  if (cache->device_error.starts_with("Strict volume solve failed")) {
    /* The solver restored the start of the failed frame. Rebuilding the runtime from the
     * rejected pose would silently make it the rest mesh on the next evaluation. A short
     * output-only sample cannot invalidate a previously completed tick. */
    if (cache->frame < whole_frame) {
      cache->rejected_volume_frame = cache->frame + 1;
    }
    reject_volume(cache->device_error.c_str());
    cache->device_error.clear();
    return;
  }
  if (!cache->device_error.empty()) {
    report(false, "CUDA physics: %s", cache->device_error.c_str());
    runtime.reset();
    return;
  }
  if (cache->rejected_volume_frame && time == *cache->rejected_volume_frame) {
    cache->rejected_volume_frame.reset();
  }
  for (const float3 &value : world_frame.as_span().slice(liquid_start, liquid_size)) {
    if (!std::isfinite(value.x) || !std::isfinite(value.y) || !std::isfinite(value.z)) {
      report(false, "%s: Liquid diverged. Increase simulation substeps", liquid_object->id.name + 2);
      runtime.reset();
      return;
    }
  }
  for (const float4x4 &transform : rigid_output) {
    if (!std::all_of(transform.base_ptr(), transform.base_ptr() + 16, [](const float v) {
          return std::isfinite(v);
        }))
    {
      report(false, "The rigid body simulation diverged");
      runtime.reset();
      return;
    }
  }

  const Array<double3> &output = sampled_positions.is_empty() ? particles.positions :
                                                                sampled_positions;
  for (const double3 &position : output) {
    if (!std::isfinite(position.x) || !std::isfinite(position.y) || !std::isfinite(position.z)) {
      report(false, "The tetrahedral simulation diverged");
      runtime.reset();
      return;
    }
  }
  {
    for (const int m : members.index_range()) {
      const BodySource &source = sources[m];
      const IndexRange points = layout_ranges[m];
      const Span<float3> rest = member_geometries[m].positions();
      float4x4 member_to_object;
      if (!invert_m4_m4(member_to_object.ptr(), members[m]->object_to_world().ptr())) {
        report(false, "%s: The object transform must be invertible", members[m]->id.name + 2);
        runtime.reset();
        return;
      }
      const double4x4 member_local(member_to_object);
      for (const int i : points.index_range()) {
        world_frame[points[i]] = source.strengths[i] < 1.0 || source.has_driver ?
                                     float3(math::transform_point(
                                         member_local, output[points[i]] / meters_per_unit)) :
                                     rest[i];
      }
    }
    for (const int r : member_objects.index_range()) {
      const float4x4 &transform = rigid_output[r];
      const int64_t i = rigid_start + 3 * r;
      world_frame[i] = transform.location();
      world_frame[i + 1] = transform.location() + transform.x_axis();
      world_frame[i + 2] = transform.location() + transform.y_axis();
    }
    if (record_transforms) {
      for (const int index : layout_objects.index_range()) {
        const float4x4 &transform = members[index]->object_to_world();
        for (const int column : IndexRange(4)) {
          world_frame[transform_start + 4 * index + column] = float3(transform[column]);
        }
      }
    }
    publish_links(world_frame);
    publish(world_frame, time);
  }
  if ((checking_prefix || can_write) && time == whole_frame) {
    bool layout_changed = point_cache.physics_members.count() != frame_members.size();
    if (!layout_changed) {
      for (auto [index, saved] : point_cache.physics_members.enumerate()) {
        const PhysicsCacheMember &current = frame_members[index];
        if (saved.object != current.object || saved.point_count != current.point_count ||
            !STREQ(saved.bone, current.bone))
        {
          layout_changed = true;
          break;
        }
      }
    }
    if (partial && layout_changed) {
      point_cache.physics_rebake = PHYS_REBAKE_MISMATCH;
      return;
    }
    if (checking_prefix) {
      /* Reconstruct velocities and material state from animation. Verify the baked
       * output before replacing any later frames, including after a file reload. */
      Array<float3> saved(world_frame.size());
      frame.positions = saved;
      frame.has_positions = false;
      const bool match = cache_read(time) == PTCACHE_READ_EXACT &&
                         frame.has_positions && !frame.error &&
                         saved.as_span() == world_frame.as_span();
      point_cache.physics_rebake = match ? PHYS_REBAKE_DONE : PHYS_REBAKE_MISMATCH;
      return;
    }
    if (partial) {
      point_cache.flag &= ~PTCACHE_BAKED;
    }
    /* A fresh solver can replace an existing frame after a file load or Delete Bake.
     * Discard its old continuation before appending to the native point cache. */
    if ((point_cache.flag & PTCACHE_OUTDATED) || BKE_ptcache_id_exist(&pid, whole_frame)) {
      BKE_ptcache_id_clear(&pid, PTCACHE_CLEAR_AFTER, whole_frame - 1);
      point_cache.last_exact = std::min(point_cache.last_exact, whole_frame - 1);
      point_cache.flag &= ~PTCACHE_OUTDATED;
    }
    if (layout_changed) {
      BKE_ptcache_id_clear(&pid, PTCACHE_CLEAR_ALL, 0);
      point_cache.physics_members.free_no_destruct();
      for (const PhysicsCacheMember &member : frame_members) {
        BLI_addtail(&point_cache.physics_members, MEM_new<PhysicsCacheMember>(__func__, member));
      }
    }
    point_cache.physics_version = PHYSICS_CACHE_VERSION;
    BKE_ptcache_validate(&point_cache, whole_frame);
    std::optional<xpbd::liquid::Profile> profile;
    if (liquid_object) {
      profile.emplace(xpbd::liquid::Profile::Write);
    }
    const bool written = BKE_ptcache_write(&pid, whole_frame);
    profile.reset();
    if (written && partial) {
      point_cache.physics_rebake = PHYS_REBAKE_DONE;
    }
    else if (!written && liquid_object && (point_cache.flag & PTCACHE_BAKING)) {
      report(false, "Cannot write liquid cache frame %d", whole_frame);
    }
  }
}

/**
 * Whether a rigid body simulates in a world of deformable bodies, and its transform there. The
 * membership is read from the original objects, which no evaluation is changing.
 */
/** The world that \a original, a rigid body or rig, simulates in, empty when none. */
static Vector<Object *> world_of_member(Depsgraph *depsgraph, Object &original)
{
  const Scene *scene = DEG_get_input_scene(depsgraph);
  const int mode = modifier_mode(depsgraph);
  uint count = 0;
  Object **objects = BKE_collision_objects_create(
      depsgraph, nullptr, nullptr, &count, eModifierType_TetrahedralSoftbody);
  Vector<Object *> bodies;
  bool has_group_solver = false;
  for (const uint i : IndexRange(count)) {
    bodies.append(DEG_get_original(objects[i]));
    has_group_solver |= body_is_enabled(*bodies.last(), scene, mode) ||
                        BKE_modifier_owns_rigid_attachments(*bodies.last());
  }
  BKE_collision_objects_free(objects);
  if (!has_group_solver) {
    /* The Rigid Body World asks for every body on every frame. */
    return {};
  }
  return world_of(bodies, scene, original, mode);
}

/* A grooming clock is independent of animation FPS. The single, immutable input sample
 * covers every tick. In particular we never call advance_to_frame or write a point cache. */
struct StrandPreview final : bke::GroomPreview {
  xpbd::World world{};
  /* A second trajectory starts at the first brush hit, with identical frozen contacts,
   * gravity and velocities but no brush. Only the difference belongs to the style. */
  xpbd::World passive{};
  bool affected(int curve) const override
  {
    return touched[curve];
  }
  Set<int> pending_curves;
  Array<bool> touched;
  Array<double3> style_delta;
  bool tracking = false;

  void start_tracking()
  {
    passive.reset();
    passive.restore(world.snapshot());
    passive.frame = world.frame;
    if (const auto *rods = world.bodies.first().rod_set) {
      auto *other = passive.bodies.first().rod_set;
      for (const int i : rods->rods.index_range()) {
        other->rods[i].tangent = rods->rods[i].tangent;
        other->rods[i].normal = rods->rods[i].normal;
      }
    }
    tracking = true;
  }

  /* Retain the last brush-driven shape per lock. Elastic recoil while the user moves
   * to the panel, or waiting for Settle, must not erase the intended rest change. */
  void capture_style()
  {
    const OffsetIndices ranges(offsets.as_span());
    for (const int curve : pending_curves) {
      touched[curve] = true;
      for (const int i : ranges[curve]) {
        style_delta[i] = world.particles.positions[i] - passive.particles.positions[i];
      }
    }
    pending_curves.clear();
  }

  const char *style_positions(Depsgraph &graph,
                              const Object &original,
                              const bool surface_deform,
                              MutableSpan<float3> result) const override
  {
    if (!pending_curves.is_empty()) {
      return "Wait for the brush movement to finish before applying";
    }
    if (!tracking) {
      return "Comb a guide before applying a style";
    }
    const Object *object = DEG_get_evaluated(&graph, &original);
    if (!object) {
      return "Cannot evaluate the guide object";
    }
    const BodyGeometry input = physics_input(graph, *object);
    if (!input.curves || input.curves->offsets() != offsets.as_span()) {
      return "Strand input changed. Restart Physical Groom";
    }

    /* Deform Curves on Surface records rotations in surface space, not in the
     * potentially scaled basis of the hair object. Undo that change of basis. */
    Span<float3x3> rotations;
    bke::CurvesSurfaceTransforms transforms;
    if (surface_deform) {
      const auto &guides = *id_cast<const Curves *>(original.data);
      const Object *surface = DEG_get_evaluated(&graph, guides.surface);
      if (!surface) {
        return "Cannot verify the guide surface";
      }
      transforms = bke::CurvesSurfaceTransforms(*object, surface);
      /* Use edit hints at the Strand boundary. Downstream generated hair may have
       * different indices, positions or transforms. */
      const auto *stage = DEG_physics_input(graph, *object);
      const auto *hints = stage->geometry->get_curve_edit_hints();
      if (hints && hints->deform_mats && &hints->curves_id_orig == &guides &&
          hints->deform_mats->size() == source.size())
      {
        rotations = *hints->deform_mats;
      }
      if (rotations.is_empty()) {
        /* No rotation hint: even a straight lock cannot prove the roll about its own axis. */
        const Mesh *mesh = BKE_object_get_evaluated_mesh(surface);
        if (!mesh || mesh->vert_positions() !=
                         id_cast<const Mesh *>(guides.surface->data)->vert_positions())
        {
          return "Cannot verify the scalp rotation. Use an undeformed rest frame";
        }
      }
    }

    result.copy_from(source);
    const OffsetIndices ranges(offsets.as_span());
    bool changed = false;
    for (const int curve : ranges.index_range()) {
      const IndexRange points = ranges[curve];
      if (!touched[curve]) {
        continue;
      }
      const int root = points.first();
      double3x3 forward = double3x3(float3x3(object->object_to_world()));
      if (!rotations.is_empty()) {
        forward = double3x3(float3x3(transforms.surface_to_world)) * double3x3(rotations[root]) *
                  double3x3(float3x3(transforms.curves_to_surface));
      }
      bool valid;
      const double3x3 inverse = math::invert(forward, valid);
      if (!valid) {
        return "Cannot apply a style with a singular object or scalp transform";
      }
      const double3 origin = world.particles.rest[root] / meters_per_unit;
      for (const int i : points) {
        const double3 rest = world.particles.rest[i] / meters_per_unit;
        const double3 current = math::transform_point(double4x4(object->object_to_world()),
                                                      double3(input.positions()[i]));
        const double3 mapped = origin + forward * (double3(source[i]) - double3(source[root]));
        if (!std::isfinite(math::length_squared(mapped)) ||
            !std::isfinite(math::length_squared(current)) || math::distance(mapped, rest) > 1e-5 ||
            math::distance(current, rest) > 1e-5)
        {
          return "Cannot verify the inverse deformation at Strand input. Restart at the rest pose";
        }
        /* Preserve the bound root and tangent. Remove passive bending per segment,
         * then restore length in solver space before mapping into the original lock. */
        if (i < root + 2) {
          continue;
        }
        const double3 edge = world.particles.rest[i] - world.particles.rest[i - 1];
        const double3 direction = edge + (style_delta[i] - style_delta[i - 1]);
        if (math::length_squared(direction) < 1e-24 ||
            !std::isfinite(math::length_squared(direction)))
        {
          return "Cannot recover a stable guide direction from this pose";
        }
        const double3 styled = math::normalize(direction) * math::length(edge);
        result[i] = result[i - 1] + float3(inverse * (styled / meters_per_unit));
        if (!std::isfinite(math::length_squared(result[i]))) {
          return "Invalid guide position after inverse deformation";
        }
        changed |= math::distance(result[i], source[i]) > 1e-7f;
      }
    }
    return changed ? nullptr : "No style change remains. Comb the guides before applying";
  }

  double meters_per_unit;
  double remainder = 0.0;

  /* Brush pins live only in this world. Keep the evaluated root inputs untouched so
   * releasing a stroke restores the same pins, even if the source changes meanwhile. */
  struct CombTarget {
    double3 goal;
    double3 destination;
    double travel = 0;
    double strength = 0;
    int release_frame = -1;
  };
  Map<int, CombTarget> targets;
  xpbd::BodyInputs roots;
  xpbd::World::Checkpoint initial;
  struct RodFrame {
    double3 tangent, normal;
  };
  Vector<RodFrame> initial_frames;
  struct StrokeState {
    xpbd::World::Checkpoint pose;
    Vector<RodFrame> frames;
    Array<bool> touched;
    Array<double3> delta;
    bool tracking;
    Array<bool> pins;
  };
  Vector<StrokeState> undo_stack, redo_stack;
  bool in_stroke = false;

  StrokeState save_stroke()
  {
    StrokeState state{world.snapshot(), {}, touched, style_delta, tracking, pinned};
    if (const auto *rods = world.bodies.first().rod_set) {
      for (const auto &rod : rods->rods) {
        state.frames.append({rod.tangent, rod.normal});
      }
    }
    return state;
  }

  void finish_stroke() override
  {
    in_stroke = false;
    grabbing = false;
    release_comb();
  }

  bool history_step(const bool redo) override
  {
    auto &from = redo ? redo_stack : undo_stack;
    if (from.is_empty()) {
      return false;
    }
    (redo ? undo_stack : redo_stack).append(save_stroke());
    StrokeState saved = from.pop_last();
    reset_preview();
    world.restore(std::move(saved.pose));
    if (auto *rods = world.bodies.first().rod_set) {
      for (const int i : rods->rods.index_range()) {
        rods->rods[i].tangent = saved.frames[i].tangent;
        rods->rods[i].normal = saved.frames[i].normal;
      }
    }
    pinned = std::move(saved.pins);
    for (const int i : pinned.index_range()) {
      if (pinned[i]) {
        const double3 p = world.particles.positions[i];
        targets.add(i, CombTarget{p, p, 0, 0.95});
      }
    }
    touched = std::move(saved.touched);
    style_delta = std::move(saved.delta);
    hold();
    if (saved.tracking) {
      start_tracking();
    }
    publish();
    return true;
  }

  int settle_ticks = 0;
  int quiet_ticks = 0;

  void save_initial_pose()
  {
    initial = world.snapshot();
    if (const auto *rods = world.bodies.first().rod_set) {
      for (const auto &rod : rods->rods) {
        initial_frames.append({rod.tangent, rod.normal});
      }
    }
  }

  void reset_preview() override
  {
    in_stroke = false;
    tracking = false;
    pending_curves.clear();
    touched.fill(false);
    pinned.fill(false);
    grabbing = false;
    targets.clear();
    world.bodies.first().pins.resize(roots.pins.size());
    world.history.begin()->second.bodies.first() = roots;
    world.reset();
    world.restore(initial);
    /* Checkpoints include spin, but the transported rod frames also depend on the path. */
    if (auto *rods = world.bodies.first().rod_set) {
      for (const int i : rods->rods.index_range()) {
        rods->rods[i].tangent = initial_frames[i].tangent;
        rods->rods[i].normal = initial_frames[i].normal;
      }
    }
    remainder = 0;
    state = State::Held;
    publish();
  }

  void settle() override
  {
    release_comb();
    state = State::Settling;
    settle_ticks = quiet_ticks = 0;
    remainder = 0;
  }

  bool finished_settling()
  {
    /* Require sustained low speed to avoid stopping at a turning point. Solver units
     * are meters and seconds. Bound undamped or continuously sliding guides to 3 s. */
    constexpr double speed = 0.001;
    const bool quiet = targets.size() == pinned.as_span().count(true) &&
                       std::all_of(world.particles.velocities.begin(),
                                   world.particles.velocities.end(),
                                   [](const double3 &v) {
                                     return math::length_squared(v) < speed * speed;
                                   });
    quiet_ticks = quiet ? quiet_ticks + 1 : 0;
    return ++settle_ticks >= 180 || quiet_ticks >= 6;
  }

  void hold()
  {
    state = State::Held;
    remainder = 0;
    for (xpbd::World *trajectory : {&world, &passive}) {
      trajectory->particles.velocities.fill(double3(0));
      if (auto *rods = trajectory->bodies.first().rod_set) {
        for (double2 &spin : rods->spin) {
          spin.y = 0;
        }
      }
    }
  }

  void comb_point(const int point,
                  const float3 &delta,
                  const float weight,
                  const float radius) override
  {
    if (pinned[point] != (tool == bke::GroomTool::Release)) {
      return;
    }
    if (!in_stroke) {
      if (undo_stack.size() >= std::clamp<int64_t>(1000000 / positions.size(), 1, 32)) {
        undo_stack.remove(0);
      }
      undo_stack.append(save_stroke());
      redo_stack.clear();
      in_stroke = true;
    }
    if (tool == bke::GroomTool::Pin || tool == bke::GroomTool::Release) {
      state = State::Live;
      pinned[point] = tool == bke::GroomTool::Pin;
      const double3 p = world.particles.positions[point];
      targets.add_overwrite(point, CombTarget{p, p, 0, 0.95, pinned[point] ? -1 : world.frame});
      return;
    }
    if (!tracking) {
      start_tracking();
    }
    const int curve = std::upper_bound(offsets.begin(), offsets.end(), point) - offsets.begin() - 1;
    pending_curves.add(curve);
    state = State::Live;
    const double3 position = world.particles.positions[point];
    CombTarget &target = targets.lookup_or_add(point, CombTarget{position, position});
    target.release_frame = -1;
    /* Integrate travel, not the number of input events. A fast sweep must not pull a
     * blocked point farther than the brush radius or make it kinematic. */
    const double3 offset = target.destination - position +
                           double3(delta) * (meters_per_unit * weight);
    target.destination = position + offset * std::min(1.0,
                                                      meters_per_unit * radius /
                                                          std::max(math::length(offset), 1e-12));
    /* Average over distance within a tick. The last event alone can be at the
     * very edge of the footprint even when most of the drag was at full strength. */
    const double travel = math::length(delta);
    if (travel == 0) {
      return;
    }
    target.travel += travel;
    target.strength += (0.45 * weight - target.strength) * travel / target.travel;
  }

  void release_comb() override
  {
    for (auto item : targets.items()) {
      CombTarget &target = item.value;
      if (!pinned[item.key] && target.release_frame < 0) {
        target.release_frame = world.frame;
      }
    }
  }

  void update_comb_pins(const int remaining)
  {
    xpbd::Body &body = world.bodies.first();
    if (targets.is_empty() && body.pins.size() == roots.pins.size()) {
      return;
    }
    /* Leave a short tail behind the moving brush. Pen-up also releases the last
     * sample, even if the whole stroke arrived before the next simulation tick. */
    constexpr int fade_ticks = 6;
    targets.remove_if([&](const auto item) {
      return item.value.release_frame >= 0 && world.frame - item.value.release_frame >= fade_ticks;
    });
    xpbd::BodyInputs &inputs = world.history.begin()->second.bodies.first();
    const int count = roots.pins.size() + targets.size();
    if (body.pins.size() != count) {
      body.pins.resize(count);
      if (targets.is_empty()) {
        inputs = roots;
        return;
      }
      inputs.pins.reinitialize(count);
      inputs.pin_strengths.reinitialize(count);
      inputs.pin_damping = Array<double>(count, 0.0);
      inputs.pins.as_mutable_span().take_front(roots.pins.size()).copy_from(roots.pins);
      inputs.pin_strengths.as_mutable_span()
          .take_front(roots.pins.size())
          .copy_from(roots.pin_strengths);
    }
    int slot = roots.pins.size();
    for (const auto item : targets.items()) {
      CombTarget &target = item.value;
      /* Spread queued motion over the fixed steps after a delayed redraw. */
      target.travel = 0;
      target.goal += (target.destination - target.goal) / double(remaining);
      const double t = target.release_frame < 0 ?
                           0.0 :
                           double(world.frame - target.release_frame) / fade_ticks;
      body.pins[slot] = item.key;
      inputs.pins[slot] = target.goal;
      inputs.pin_strengths[slot] = target.strength * (1.0 - t * t * (3.0 - 2.0 * t));
      inputs.pin_damping[slot] = 0.7;
      slot++;
    }
  }

  void publish()
  {
    for (const int i : positions.index_range()) {
      positions[i] = float3(world.particles.positions[i] / meters_per_unit);
    }
  }

  int advance(const double seconds) override
  {
    if (state == State::Held || !std::isfinite(seconds) || seconds <= 0.0) {
      return 0;
    }
    /* Drop excess elapsed time after a stall. Retain only the fractional interval. */
    constexpr int max_intervals = 4;
    remainder += std::min(seconds * 60.0, double(max_intervals));
    const int intervals = int(remainder);
    remainder -= intervals;
    for (int i = 0; i < intervals; i++) {
      if (tracking) {
        xpbd::advance(passive, passive.frame + 1, passive.history.begin()->second);
        passive.frame++;
      }
      update_comb_pins(intervals - i);
      xpbd::advance(world, world.frame + 1, world.history.begin()->second);
      world.frame++;
      if (state == State::Settling && finished_settling()) {
        hold();
        publish();
        return i + 1;
      }
    }
    if (intervals) {
      capture_style();
      publish();
    }
    return intervals;
  }
};

/* Sample the member at the physics boundary. Downstream modifiers may generate or delete
 * points, so the final evaluated object is not a reliable source of simulated guide indices. */
static Span<float3> groom_sample(const TetSoftbodyCache *cache,
                                 const Object &object,
                                 const BodyGeometry &geometry)
{
  if (cache && cache->output_time) {
    const int i = cache->output_objects.first_index_of_try(original_uid(object));
    if (i >= 0 && cache->output_ranges[i].size() == geometry.points_num()) {
      return cache->output.as_span().slice(cache->output_ranges[i]);
    }
  }
  return geometry.positions();
}

static void groom_freeze_member(Depsgraph &graph,
                                const Object &object,
                                const TetSoftbodyCache *cache,
                                const double scale,
                                contact::Colliders &colliders)
{
  const ModifierData *md = find_body_modifier(object);
  BodyGeometry geometry;
  if (md && md->type != eModifierType_Liquid) {
    geometry = physics_input(graph, object);
  }
  else if (object.type == OB_MESH) {
    geometry.mesh = object.rigidbody_object ? rigid_shape_mesh(object) :
                                              BKE_object_get_evaluated_mesh(&object);
  }
  if ((!geometry.mesh && !geometry.curves) || !collides(object)) {
    return;
  }

  auto sample = std::make_shared<contact::Collider>();
  contact::Surface surface;
  if (md && md->type != eModifierType_Liquid) {
    /* The recorded-body path samples transformed geometry without binding attachments. */
    BodySource frozen{};
    const float4x4 transform = object.object_to_world();
    if (read_body(graph, object, geometry, groom_sample(cache, object, geometry), *md, scale,
                  frozen, &transform))
    {
      return;
    }
    sample->positions = std::move(frozen.input);
    surface = std::move(frozen.key.surface);
    sample->filter = frozen.inputs.collision.filter;
    sample->thickness = frozen.inputs.collision.distance;
    if (md->type == eModifierType_Strand) {
      sample->thickness += frozen.settings.strand.radius;
    }
    sample->friction = frozen.inputs.collision.self_friction;
  }
  else {
    collision::CollisionSettings settings;
    settings.use_collision = true;
    surface = collision::surface_from_mesh(geometry.mesh, settings, {});
    sample->positions.reinitialize(geometry.points_num());
    for (const int i : sample->positions.index_range()) {
      sample->positions[i] = double3(math::transform_point(object.object_to_world(),
                                                          geometry.positions()[i])) * scale;
    }
    if (md) {
      sample->filter = modifier_settings(*md).filter;
    }
    else if (object.rigidbody_object) {
      sample->filter.layers = object.rigidbody_object->col_groups;
    }
    sample->filter.object = original_uid(object);
    sample->thickness = 0.0;
    sample->friction = object.rigidbody_object ? object.rigidbody_object->friction : 0.0;
  }
  if (surface.object_faces.is_empty()) {
    return;
  }
  sample->faces = std::make_shared<Array<int3>>(surface.object_faces.as_span());
  sample->closed = contact::is_closed_surface(*sample->faces);
  if (sample->closed) {
    sample->outward = contact::orient_sample(sample->faces, sample->positions);
  }
  sample->axes = double3x3(object.object_to_world());
  sample->finish();
  colliders.emplace(original_uid(object), std::move(sample));
}

std::unique_ptr<bke::GroomPreview> create_groom_preview(Depsgraph &graph,
                                                        Object &original,
                                                        const char *&r_error)
{
  Object *object = DEG_get_evaluated(&graph, &original);
  const Scene &scene = *DEG_get_evaluated_scene(&graph);
  const auto &source = id_cast<const Curves *>(original.data)->geometry.wrap();
  const BodyGeometry geometry = physics_input(graph, *object);
  const ModifierData *md = BKE_modifiers_findby_type(object, eModifierType_Strand);
  if (!md || !geometry.curves || geometry.curves->offsets() != source.offsets()) {
    r_error = "Missing evaluated Strand input";
    return nullptr;
  }
  const double scale = BKE_unit_value_scale(scene.unit, B_UNIT_LENGTH, 1.0);
  BodySource body{};
  r_error = read_body(graph, *object, geometry, geometry.positions(), *md, scale, body);
  if (r_error) {
    return nullptr;
  }

  auto preview = std::make_unique<StrandPreview>();
  preview->object_uid = original.id.session_uid;
  preview->data_uid = original.data->session_uid;
  preview->object_to_world = original.object_to_world();
  preview->scene_frame = BKE_scene_frame_get(DEG_get_input_scene(&graph));
  preview->meters_per_unit = scale;
  preview->source = source.positions();
  preview->offsets = source.offsets();
  preview->positions.reinitialize(source.points_num());

  xpbd::World &world = preview->world;
  const PhysicsGroup *group = BKE_scene_physics_group_for_object(scene, *object);
  const int base = group && (group->overrides & PHYS_GROUP_SUBSTEPS) ?
                       group->substeps : scene.physics_settings.substeps;
  /* Bound the cost of the live and passive worlds together on dense brushes.
   * Keep the scene solver and its cache at the authored quality. */
  const bool dense = source.points_num() >= 1600;
  const int substeps = dense ? 1 :
      BKE_scene_physics_substeps(scene, std::clamp(base, 1, 32), true);
  if (dense) {
    body.settings.iterations = std::min(body.settings.iterations, 4);
  }
  const double3 gravity = scene.physics_settings.flag & PHYS_GLOBAL_GRAVITY ?
                              double3(scene.physics_settings.gravity) * scale : double3(0);
  world.settings = {1.0 / (60.0 * substeps), gravity, 0, xpbd::Device::CPU, true};
  world.steps_per_frame = substeps;
  preview->pinned = Array<bool>(source.points_num(), false);
  preview->grabbed = Array<float>(source.points_num(), 0.0f);
  preview->touched = Array<bool>(source.curves_num(), false);
  preview->style_delta = Array<double3>(source.points_num(), double3(0));
  xpbd::World &passive = preview->passive;
  passive.settings = world.settings;
  passive.steps_per_frame = substeps;
  if (!xpbd::add_deformable_body(passive,
                                 body.settings,
                                 body.input,
                                 {},
                                 {},
                                 body.key.strands,
                                 body.key.pins,
                                 body.key.surface) ||
      !xpbd::add_deformable_body(world,
                                 body.settings,
                                 body.input,
                                 {},
                                 {},
                                 body.key.strands,
                                 body.key.pins,
                                 std::move(body.key.surface)))
  {
    r_error = "Cannot build Strand constraints from these guides";
    return nullptr;
  }
  world.reset();
  world.history_end = 0;
  xpbd::FrameInputs &inputs = world.history[0];
  preview->roots = body.inputs;
  inputs.bodies.append(std::move(body.inputs));

  const TetSoftbodyCache *cache = group_runtime(scene, *object);
  /* Build rest frames from incoming curves, then start at the visible paused pose.
   * Keep the two root points pinned to the evaluated surface, even on a cached frame. */
  const Span<float3> pose = groom_sample(cache, *object, geometry);
  const double4x4 transform(object->object_to_world());
  for (const int i : pose.index_range()) {
    world.particles.positions[i] = math::transform_point(transform, double3(pose[i])) * scale;
  }
  for (const int i : body.held) {
    world.particles.positions[i] = body.input[i];
  }
  if (xpbd::StrandSet *rods = world.bodies.first().rod_set; rods && cache && cache->output_time) {
    const int i = cache->output_objects.first_index_of_try(preview->object_uid);
    if (i >= 0 && i < cache->bodies.size() && i < cache->keys.size() &&
        cache->keys[i].strands == body.key.strands)
    {
      /* A live world retains its transported reference frames and twist. Point-only
       * bakes use the newly constructed rest frames. Start with zero angular velocity. */
      const auto *paused = cache->bodies[i].rod_set;
      if (paused && paused->spin.size() == rods->spin.size() &&
          paused->rods.size() == rods->rods.size())
      {
        for (const int j : rods->rods.index_range()) {
          rods->rods[j].tangent = paused->rods[j].tangent;
          rods->rods[j].normal = paused->rods[j].normal;
        }
        for (const int j : rods->spin.index_range()) {
          rods->spin[j].x = paused->spin[j].x;
        }
      }
    }
  }

  if (modifier_settings(*md).collision.use_collision) {
    Vector<Object *> members;
    for (Object *member : world_of_member(&graph, original)) {
      if (Object *evaluated = DEG_get_evaluated(&graph, member)) {
        members.append(evaluated);
      }
    }
    const ModifierEvalContext ctx{&graph, object, MOD_APPLY_USECACHE};
    inputs.colliders = collision::sample_colliders(
        ctx, world_collision({&object, 1}, &scene), scale, {}, members);
    for (const Object *member : members) {
      if (member != object) {
        groom_freeze_member(graph, *member, cache, scale, inputs.colliders);
      }
    }
  }
  passive.history_end = 0;
  passive.history[0].bodies.append(preview->roots);
  passive.history[0].colliders = inputs.colliders;
  preview->save_initial_pose();
  preview->publish();
  return preview;
}

/** The host's result for a member of its world, if it has simulated one. */
static const float4x4 *member_output(Depsgraph *depsgraph,
                                     const Object &host_original,
                                     const unsigned int object,
                                     const StringRef bone)
{
  const auto *cache = group_runtime(*DEG_get_evaluated_scene(depsgraph), host_original);
  if (!cache || !cache->output_time) {
    return nullptr;
  }
  for (const int i : cache->output_rigid.index_range()) {
    if (cache->output_rigid_objects[i] == object && cache->output_rigid_bones[i] == bone) {
      return &cache->output_rigid[i];
    }
  }
  return nullptr;
}

static bool rigid_world_member(Depsgraph *depsgraph, Object *object, float (*r_matrix)[4])
{
  Object *original = DEG_get_original(object);
  if (!is_rigid_candidate(*original, DEG_get_input_scene(depsgraph))) {
    return false;
  }
  const Vector<Object *> world = world_of_member(depsgraph, *original);
  if (world.is_empty()) {
    return false;
  }
  if (!r_matrix) {
    return true;
  }
  float4x4 transform = object->object_to_world();
  transform.x_axis() = math::normalize(transform.x_axis());
  transform.y_axis() = math::normalize(transform.y_axis());
  transform.z_axis() = math::normalize(transform.z_axis());
  if (const float4x4 *output = member_output(depsgraph, *world.first(), original_uid(*original), "")) {
    transform = *output;
  }
  copy_m4_m4(r_matrix, transform.ptr());
  return true;
}

static int jiggle_world_pose(Depsgraph *depsgraph,
                             Object *object,
                             const char *bone,
                             float (*r_matrix)[4])
{
  Object *original = DEG_get_original(object);
  if (!is_jiggle_candidate(*original)) {
    return 0;
  }
  const Vector<Object *> world = world_of_member(depsgraph, *original);
  if (world.is_empty()) {
    return 0;
  }
  const float4x4 *output = member_output(depsgraph, *world.first(), original_uid(*original), bone);
  if (!output) {
    return 2;
  }
  copy_m4_m4(r_matrix, output->ptr());
  return 1;
}

void register_rigid_world_members()
{
  BKE_rigidbody_set_world_member_fn(rigid_world_member);
  BKE_pose_jiggle_set_world_fn(jiggle_world_pose);
}

void deform(ModifierData *md,
            const ModifierEvalContext *ctx,
            Mesh *mesh,
            MutableSpan<float3> positions)
{
  if (!mesh) {
    BKE_modifier_set_error(ctx->object, md, "Expected a mesh");
    return;
  }
  deform_member(md, ctx, positions, mesh->attributes_for_write());
}

/* Keep authored vertex indices, including all pins, stable. Only the evaluated
 * loose edge at the guide is split. Cache the continuous chain coordinate so
 * baked subframes interpolate across vertex crossings rather than between IDs. */
Mesh *eyelet_mesh(const ModifierEvalContext &ctx, Mesh &mesh)
{
  const auto *world = group_runtime(*DEG_get_evaluated_scene(ctx.depsgraph), *ctx.object);
  if (!world || mesh.faces_num != 0) {
    return nullptr;
  }
  const auto *path = world->routed_paths.lookup_ptr(original_uid(*ctx.object));
  if (!path) {
    return nullptr;
  }
  struct Cut {
    int edge, vertex;
    float fraction;
  };
  Vector<Cut> cuts;
  const Span<int2> edges = mesh.edges();
  Array<int2> adjacent(mesh.verts_num, int2(-1));
  for (const int i : edges.index_range()) {
    for (const int v : {edges[i].x, edges[i].y}) {
      auto &slots = adjacent[v];
      if (slots.x == -1) slots.x = i;
      else slots.y = i;
    }
  }
  for (const int r : path->index_range()) {
    const float3 state = (*path)[r][0];
    int a = int(state.x), b = int(state.y), edge = -1;
    if (a < 0 || a >= mesh.verts_num || b < 0 || b >= mesh.verts_num) {
      return nullptr;
    }
    int steps = int(std::floor(state.z));
    float u = state.z - steps;
    for (int n = 0; n <= steps && n <= edges.size(); ++n) {
      const int first = adjacent[a].x, second = adjacent[a].y;
      edge = first >= 0 && (edges[first].x == b || edges[first].y == b) ? first : second;
      if (edge < 0 || (edges[edge].x != b && edges[edge].y != b)) return nullptr;
      if (n == steps) break;
      const int next = adjacent[b].x == edge ? adjacent[b].y : adjacent[b].x;
      if (next < 0) {
        u = 1.0f;
        break;
      }
      a = b;
      b = edges[next].x == a ? edges[next].y : edges[next].x;
    }
    cuts.append({edge, r, edges[edge].x == a ? u : 1.0f - u});
  }
  std::stable_sort(cuts.begin(), cuts.end(), [](const Cut &a, const Cut &b) {
    return std::pair(a.edge, a.fraction) < std::pair(b.edge, b.fraction);
  });
  Mesh *result = BKE_mesh_new_nomain_from_template(
      &mesh, mesh.verts_num + cuts.size(), mesh.edges_num + cuts.size(), 0, 0);
  bke::LegacyMeshInterpolator verts(mesh, *result, bke::AttrDomain::Point);
  bke::LegacyMeshInterpolator lines(mesh, *result, bke::AttrDomain::Edge);
  verts.copy(0, 0, mesh.verts_num);
  lines.copy(0, 0, mesh.edges_num);
  int previous_edge = -1, tail = -1;
  for (const Cut &cut : cuts) {
    const int2 endpoints = edges[cut.edge];
    const int indices[] = {endpoints.x, endpoints.y};
    const float weights[] = {1 - cut.fraction, cut.fraction};
    const int v = mesh.verts_num + cut.vertex, e = mesh.edges_num + cut.vertex;
    verts.mix(Span<int>(indices, 2), Span<float>(weights, 2), v);
    lines.copy(cut.edge, e, 1);
    result->vert_positions_for_write()[v] = (*path)[cut.vertex][1];
    if (previous_edge != cut.edge) {
      tail = cut.edge;
    }
    result->edges_for_write()[tail].y = v;
    result->edges_for_write()[e] = {v, endpoints.y};
    tail = e;
    previous_edge = cut.edge;
  }
  return result;
}

void deform_curves(ModifierData *md, const ModifierEvalContext *ctx, bke::CurvesGeometry &curves)
{
  deform_member(md, ctx, curves.positions_for_write(), curves.attributes_for_write());
  curves.tag_positions_changed();
}

/* Whoever simulates a body reads its driver's evaluated mesh and its pin groups' bones. */
static void add_driver_relations(DepsNodeHandle *node, const ModifierData &md)
{
  const ModifierSettings settings = modifier_settings(md);
  if (settings.driver_object) {
    DEG_add_object_relation(
        node, settings.driver_object, DEG_OB_COMP_GEOMETRY, "Physics Body Driver");
    DEG_add_object_relation(
        node, settings.driver_object, DEG_OB_COMP_TRANSFORM, "Physics Body Driver");
  }
  if (!settings.pin_groups) {
    return;
  }
  for (const PhysicsPinGroup &pin : *settings.pin_groups) {
    if (pin.object && pin.object->type == OB_ARMATURE) {
      DEG_add_object_relation(node, pin.object, DEG_OB_COMP_EVAL_POSE, "Physics Body Pin Bone");
      DEG_add_object_relation(node, pin.object, DEG_OB_COMP_TRANSFORM, "Physics Body Pin Bone");
    }
  }
}

void update_depsgraph(ModifierData *md, const ModifierUpdateDepsgraphContext *ctx)
{
  const int mode = modifier_mode(DEG_get_graph_from_handle(ctx->node));
  if (md && !BKE_modifier_is_enabled(ctx->scene, md, mode)) {
    /* A body that is turned off is in no world. Turning it on rebuilds the relations. */
    return;
  }
  const Vector<Object *> world = world_of(
      DEG_physics_bodies(ctx->node), ctx->scene, *ctx->object, mode);
  if (world.is_empty() ||
      (md ? world.first() != ctx->object : find_body_modifier(*world.first()) != nullptr))
  {
    return;
  }
  for (Object *member : world) {
    const ModifierData *body = find_body_modifier(*member);
    if (!body || body->type != eModifierType_Strand) {
      continue;
    }
    for (const PhysicsAttachment &attachment : *modifier_settings(*body).attachments) {
      if (attachment.mode == PHYSICS_ATTACHMENT_SLIDING_EYELET && attachment.target) {
        DEG_add_object_relation(ctx->node, attachment.target, DEG_OB_COMP_TRANSFORM, "Sliding Eyelet Guide");
      }
    }
  }
  for (Object *target : attachment_colliders(world)) {
    DEG_add_object_relation(ctx->node, target, DEG_OB_COMP_GEOMETRY, "Physics Attachment Surface");
    DEG_add_object_relation(ctx->node, target, DEG_OB_COMP_TRANSFORM, "Physics Attachment Transform");
  }
  const collision::CollisionSettings collision = world_collision(world, ctx->scene);
  if (collision.use_collision) {
    DEG_add_collision_relations(ctx->node,
                                ctx->object,
                                collision.collection,
                                eModifierType_Collision,
                                nullptr,
                                "Physics Body Collision",
                                false,
                                world);
  }
  EffectorWeights weights = force_fields::full_weights();
  DEG_add_forcefield_relations(
      ctx->node, ctx->object, &weights, false, PFIELD_NULL, "Physics Body Field");
  /* A strength curve can change without moving the effector. Record the
   * current parameters, even when the transform was ready before animation. */
  if (const auto *fields = DEG_get_effector_relations(DEG_get_graph_from_handle(ctx->node),
                                                      nullptr))
  {
    for (const EffectorRelation &field : *fields) {
      if (field.ob != ctx->object && !field.psys) {
        DEG_add_object_relation(
            ctx->node, field.ob, DEG_OB_COMP_PARAMETERS, "Physics Body Field Parameters");
      }
    }
  }
  Vector<Object *> members, rigid_members;
  for (Object *body : world.as_span()) {
    if (find_body_modifier(*body)) {
      members.append(body);
    }
    else if (body->type == OB_ARMATURE) {
      DEG_add_jiggle_world_member_relations(
          ctx->node, body, "Physics Jiggle Member");
    }
    else {
      rigid_members.append(body);
    }
  }
  DEG_add_world_member_relations(ctx->node, members, "Physics Body Member");
  if (!rigid_members.is_empty()) {
    DEG_add_rigid_world_member_relations(
        ctx->node, rigid_members, "Physics Rigid Member");
    RigidBodyWorld *rbw = ctx->scene->rigidbody_world;
    if (rbw && rbw->constraints) {
      FOREACH_COLLECTION_OBJECT_RECURSIVE_BEGIN (rbw->constraints, joint) {
        const RigidBodyCon *rbc = joint->rigidbody_constraint;
        if (rbc && rigid_members.contains(rbc->ob1) && rigid_members.contains(rbc->ob2)) {
          DEG_add_object_relation(
              ctx->node, joint, DEG_OB_COMP_TRANSFORM, "Physics Rigid Member Joint");
        }
      }
      FOREACH_COLLECTION_OBJECT_RECURSIVE_END;
    }
  }
  for (Object *member : members) {
    add_driver_relations(ctx->node, *find_body_modifier(*member));
  }
}

}  // namespace blender::physics_world

namespace blender {

bool BKE_modifier_owns_rigid_attachments(const Object &object)
{
  const auto has_target = [&](const ListBaseT<PhysicsAttachment> &attachments) {
    for (const PhysicsAttachment &attachment : attachments) {
      if (attachment.target && attachment.target != &object &&
          BKE_modifier_is_physics_attachment_target(*attachment.target))
      {
        return true;
      }
    }
    return false;
  };
  if (object.rigidbody_object && !physics_world::find_body_modifier(object)) {
    return has_target(object.rigidbody_object->attachments);
  }
  if (physics_world::is_jiggle_candidate(object)) {
    for (const JiggleBone &bone : BKE_pose_jiggle_bones(const_cast<Object &>(object))) {
      if ((bone.settings->flag & JIGGLE_USE_WORLD) && has_target(bone.settings->attachments)) {
        return true;
      }
    }
  }
  return false;
}

void BKE_modifier_link_rigid_attachment_group(const ModifierUpdateDepsgraphContext &ctx)
{
  physics_world::update_depsgraph(nullptr, &ctx);
}

bool BKE_modifier_is_physics_attachment_target(const Object &object)
{
  using namespace physics_world;
  return find_body_modifier(object) || is_jiggle_candidate(object) ||
         (object.type == OB_MESH &&
          (object.rigidbody_object || BKE_modifiers_findby_type(&object, eModifierType_Collision)));
}

void BKE_modifier_eval_physics_group(Depsgraph *graph, Scene *scene, int group_id)
{
  using namespace physics_world;
  auto *runtime = scene->runtime->physics_groups.lookup_ptr(group_id);
  if (!runtime) {
    return;
  }
  const PhysicsGroup *group = BKE_scene_physics_group_find(*scene, group_id);
  if (!group || !BKE_scene_physics_group_is_enabled(*scene, *group)) {
    /* Drop the simulated pose but keep sampled animation for replay. A paused
     * toggle cannot reconstruct earlier pin, collider or bone motion from the current pose. */
    if (*runtime && (*runtime)->output_time) {
      if (!(*runtime)->history.empty()) {
        (*runtime)->reset();
      }
      (*runtime)->output_time.reset();
    }
    return;
  }
  const int mode = modifier_mode(graph);
  uint count = 0;
  Object **objects = BKE_collision_objects_create(graph, nullptr, nullptr, &count,
                                                  eModifierType_TetrahedralSoftbody);
  Vector<Object *> world;
  for (Object *object : Span(objects, count)) {
    if (BKE_scene_physics_group_for_object(*scene, *object) == group &&
        (body_is_enabled(*object, scene, mode) || BKE_modifier_owns_rigid_attachments(*object)))
    {
      world = world_of(Span(objects, count), scene, *object, mode);
      break;
    }
  }
  BKE_collision_objects_free(objects);
  if (world.is_empty()) {
    runtime->reset();
    return;
  }
  Object *first = world.first();
  ModifierEvalContext ctx{graph, first, mode == eModifierMode_Render ? MOD_APPLY_RENDER :
                                                                      MOD_APPLY_USECACHE};
  /* Locked bakes always play their saved result. Live previews publish through
   * the normal graph slot so downstream modifiers and rigs see the preview. */
  const bool preview = !(group->cache->active->flag & PTCACHE_BAKED) &&
                       BKE_scene_physics_preview(*scene, graph);
  if (!preview) {
    if (*runtime && (*runtime)->preview) {
      auto production = std::move((*runtime)->production);
      *runtime = std::move(production);
    }
    simulate(&ctx, world, false, *runtime);
    return;
  }
  std::shared_ptr<TetSoftbodyCache> production;
  if (*runtime && (*runtime)->preview) {
    production = std::move((*runtime)->production);
  }
  else {
    production = std::move(*runtime);
  }
  simulate(&ctx, world, true, *runtime);
  if (*runtime) {
    (*runtime)->preview = true;
    (*runtime)->production = std::move(production);
  }
  else if (production) {
    production->output_time.reset();
    *runtime = std::move(production);
  }
}
int BKE_modifier_version_physics_groups(Scene &scene, const bool has_xpbd_cloth)
{
  using namespace physics_world;
  if (scene.physics_groups.first()) {
    return 0;
  }
  const PhysicsSettings defaults;
  scene.physics_settings.substeps = defaults.substeps;
  scene.physics_settings.frame_start = defaults.frame_start;
  scene.physics_settings.frame_end = defaults.frame_end;
  scene.next_physics_group_id = 1;
  BKE_scene_physics_group_add(scene, "Default");
  if (!scene.master_collection) {
    return 0;
  }
  Vector<Object *> objects;
  FOREACH_COLLECTION_OBJECT_RECURSIVE_BEGIN (scene.master_collection, ob) {
    if (find_body_modifier(*ob) || is_rigid_candidate(*ob, &scene) || is_jiggle_candidate(*ob)) {
      objects.append(ob);
    }
  }
  FOREACH_COLLECTION_OBJECT_RECURSIVE_END;
  std::sort(objects.begin(), objects.end(), by_name);
  Set<Object *> assigned;
  int invalid = 0;
  for (Object *object : objects) {
    if (!find_body_modifier(*object) || assigned.contains(object)) {
      continue;
    }
    Vector<Object *> world = legacy_world_of(objects, &scene, *object, eModifierMode_Realtime);
    if (world.is_empty()) {
      continue;
    }
    PhysicsGroup &group = *BKE_scene_physics_group_add(scene, world.first()->id.name + 2);
    const ModifierData *host_modifier = find_body_modifier(*world.first());
    const ModifierSettings host = modifier_settings(*host_modifier);
    group.overrides = PHYS_GROUP_SUBSTEPS | PHYS_GROUP_RANGE | PHYS_GROUP_COLLIDERS;
    group.substeps = host.substeps;
    group.colliders = world_collision(world).collection;
    id_us_plus(reinterpret_cast<ID *>(group.colliders));
    for (Object *member : world) {
      assigned.add(member);
      auto *entry = MEM_new<PhysicsGroupMember>(__func__);
      entry->object = member;
      BLI_addtail(&group.members, entry);
      if (const ModifierData *md = find_body_modifier(*member)) {
        group.substeps = std::max(group.substeps, modifier_settings(*md).substeps);
      }
    }
    PTCacheID old;
    BKE_ptcache_id_from_physics_body(&old, world.first(), const_cast<ModifierData *>(host_modifier));
    /* Classic cloth cached world-space coordinates, unified cloth caches local positions. */
    const bool classic_cloth = !has_xpbd_cloth && host_modifier->type == eModifierType_Cloth;
    const bool readable = world.size() == 1 && !classic_cloth;
    BKE_ptcache_free_list(&group.cache->slots);
    BKE_ptcache_copy_list(&group.cache->slots, old.ptcaches, readable ? LIB_ID_COPY_CACHES : 0);
    group.cache->active = static_cast<PointCache *>(BLI_findlink(
        &group.cache->slots, BLI_findindex(old.ptcaches, host.point_cache)));
    bool needs_rebake = false;
    for (auto [index, slot] : group.cache->slots.enumerate()) {
      const auto &original = *static_cast<const PointCache *>(BLI_findlink(old.ptcaches, index));
      if (!(original.flag & PTCACHE_BAKED)) {
        continue;
      }
      if (!readable) {
        slot.flag |= PTCACHE_OUTDATED | PTCACHE_SOURCE_CHANGED;
        needs_rebake = true;
      }
      else if ((original.flag & PTCACHE_DISK_CACHE) && !(original.flag & PTCACHE_EXTERNAL) &&
               !original.name[0]) {
        STRNCPY(slot.physics_legacy_owner, world.first()->id.name + 2);
      }
    }
    invalid += needs_rebake;
  }
  return invalid;
}

}  // namespace blender
