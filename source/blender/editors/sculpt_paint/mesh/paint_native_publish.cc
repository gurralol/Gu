/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Renderer boundary. The compositor never reads this graph or treats an output as a source. */

#include "ANIM_action.hh"
#include "ANIM_action_iterators.hh"
#include "BKE_context.hh"
#include "BKE_idprop.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_library.hh"
#include "BKE_main_invariants.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_node.hh"
#include "BKE_node_legacy_types.hh"
#include "BKE_node_runtime.hh"
#include "BKE_node_tree_update.hh"
#include "BKE_report.hh"
#include "BLI_listbase.hh"
#include "BLI_string_utf8.hh"
#include "DEG_depsgraph.hh"
#include "DNA_anim_types.h"
#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_node_types.h"
#include "DNA_object_types.h"
#include "IMB_imbuf_types.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "RNA_prototypes.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"
#include "paint_native_publish.hh"

namespace blender {
namespace {

using bke::material_paint::output_tag;
using bke::material_paint::live_tag;

struct OutputChannel {
  int id;
  const char *role;
  const char *socket;
  bNode *texture = nullptr;
  bNode *mix = nullptr;
  /** Height mixes with zero before perturbing the artist's original normal. */
  bNode *bump = nullptr;
  bNodeSocket *input = nullptr;
  Image *staged = nullptr;
  Image *prior = nullptr;
  bool restore_default = false;
  bNode *direction = nullptr;
  bNode *geometry = nullptr;
  bNode *destination = nullptr;

  bool is_normal() const
  {
    return ELEM(StringRef(role), "shader.tangent_normal", "shader.coat_normal");
  }
};

static int marker(const IDProperty *props)
{
  return props ? IDP_group_lookup_int(*props, output_tag).value_or(0) : 0;
}

static void tag_node(bNode &node, const int role, const char *label)
{
  if (!node.prop) {
    IDPropertyTemplate value{};
    node.prop = IDP_New(IDP_GROUP, &value, "Properties");
  }
  IDP_AddToGroup(node.prop, IDP_NewInt(role, output_tag));
  STRNCPY_UTF8(node.label, label);
}

static eNodeSocketDatatype mix_type(const OutputChannel &channel)
{
  if (bke::material_paint::color_channel(channel.role)) {
    return SOCK_RGBA;
  }
  return channel.is_normal() || ELEM(StringRef(channel.role), "shader.subsurface_radius", "shader.tangent") ?
             SOCK_VECTOR : SOCK_FLOAT;
}

static bNodeSocket *mix_input(const OutputChannel &channel, const bool painted)
{
  if (mix_type(channel) == SOCK_RGBA) {
    return bke::node_find_socket(*channel.mix, SOCK_IN, painted ? "B_Color"_ustr : "A_Color"_ustr);
  }
  if (mix_type(channel) == SOCK_VECTOR) {
    return bke::node_find_socket(*channel.mix, SOCK_IN, painted ? "B_Vector"_ustr : "A_Vector"_ustr);
  }
  return bke::node_find_socket(*channel.mix, SOCK_IN, painted ? "B_Float"_ustr : "A_Float"_ustr);
}

static bNodeSocket *mix_result(const OutputChannel &channel)
{
  const auto type = mix_type(channel);
  return bke::node_find_socket(*channel.mix, SOCK_OUT,
                               type == SOCK_RGBA ? "Result_Color"_ustr :
                               type == SOCK_VECTOR ? "Result_Vector"_ustr : "Result_Float"_ustr);
}

static bNodeSocket *artist_input(const OutputChannel &channel)
{
  return channel.bump ? bke::node_find_socket(*channel.bump, SOCK_IN, "Normal"_ustr) :
                        mix_input(channel, false);
}

static bool inspect(bNodeTree &tree, bNode &shader, OutputChannel &channel)
{
  channel.destination = &shader;
  channel.input = bke::node_find_socket(shader, SOCK_IN, UString(channel.socket));
  const auto expected = channel.id == 4 ? SOCK_VECTOR :
                        STREQ(channel.role, "shader.thin_wall") ? SOCK_BOOLEAN : mix_type(channel);
  if (!channel.input || channel.input->type != expected ||
      (channel.input->link && channel.input->link->is_muted())) {
    return false;
  }
  for (bNode *node : tree.all_nodes()) {
    if (marker(node->prop) != channel.id) {
      continue;
    }
    if (node->is_type("ShaderNodeMix"_ustr) && !channel.mix) {
      channel.mix = node;
    }
    else if (channel.id == 4 && node->is_type("ShaderNodeBump"_ustr) && !channel.bump) {
      channel.bump = node;
    }
    else if (channel.is_normal() && node->is_type("ShaderNodeNormalMap"_ustr) && !channel.direction) {
      channel.direction = node;
    }
    else if (channel.is_normal() && node->is_type("ShaderNodeNewGeometry"_ustr) && !channel.geometry) {
      channel.geometry = node;
    }
    else if (node->is_type("ShaderNodeTexImage"_ustr) && !channel.texture) {
      channel.texture = node;
    }
    else {
      return false;
    }
  }
  if (!channel.mix && !channel.texture && !channel.bump && !channel.geometry && !channel.direction) {
    return true;
  }
  if (!channel.mix || !channel.texture || channel.mix->is_muted() || channel.texture->is_muted() ||
      !channel.texture->id || GS(channel.texture->id->name) != ID_IM ||
      marker(channel.texture->id->properties) != channel.id ||
      BKE_image_is_dirty(id_cast<Image *>(channel.texture->id)))
  {
    return false;
  }
  const auto &settings = *static_cast<const NodeShaderMix *>(channel.mix->storage);
  if (settings.data_type != mix_type(channel) ||
      (channel.is_normal() && (!channel.direction || channel.direction->is_muted() ||
                               channel.direction->parent)) ||
      (channel.geometry && (channel.geometry->is_muted() || channel.geometry->parent)) ||
      (channel.id == 4 && (!channel.bump || channel.bump->parent || channel.bump->is_muted())))
  {
    return false;
  }
  channel.prior = id_cast<Image *>(channel.texture->id);
  if (!ID_IS_EDITABLE(channel.prior) || ID_IS_OVERRIDE_LIBRARY(channel.prior) ||
      channel.mix->parent || channel.texture->parent)
  {
    return false;
  }
  bNodeSocket *factor = bke::node_find_socket(*channel.mix, SOCK_IN, "Factor_Float"_ustr);
  bNodeSocket *base = artist_input(channel);
  if (channel.is_normal() && !base->link) {
    return false;
  }
  bNodeSocket *result = mix_result(channel);
  if (channel.bump) {
    if (static_cast<bNodeSocketValueFloat *>(mix_input(channel, false)->default_value)->value != 0) {
      return false;
    }
    result = bke::node_find_socket(*channel.bump, SOCK_OUT, "Normal"_ustr);
  }
  bNodeSocket *paint = mix_input(channel, true);
  int connected = 0;
  for (const bNodeLink &link : tree.links) {
    if (link.fromnode == channel.texture || link.fromnode == channel.mix ||
        link.tonode == channel.texture || link.tonode == channel.mix ||
        (channel.geometry && (link.tonode == channel.geometry || link.fromnode == channel.geometry)) ||
        (channel.direction && (link.tonode == channel.direction || link.fromnode == channel.direction)) ||
        (channel.bump && (link.tonode == channel.bump || link.fromnode == channel.bump)))
    {
      if (link.is_muted()) {
        return false;
      }
      if (link.tosock == base && link.fromnode != channel.texture && link.fromnode != channel.mix &&
          link.fromnode != channel.bump && link.fromnode != channel.direction &&
          (!channel.geometry || link.fromsock == bke::node_find_socket(*channel.geometry, SOCK_OUT, "Normal"_ustr)))
      {
        continue;
      }
      if ((link.tosock == channel.input && link.fromsock == result) ||
          (channel.bump && link.fromsock == mix_result(channel) &&
           link.tosock == bke::node_find_socket(*channel.bump, SOCK_IN, "Height"_ustr)) ||
          (link.tosock == factor &&
           link.fromsock == bke::node_find_socket(*channel.texture, SOCK_OUT, "Alpha"_ustr)) ||
          (channel.direction && link.tosock == paint &&
           link.fromsock == bke::node_find_socket(*channel.direction, SOCK_OUT, "Normal"_ustr)) ||
          (link.tosock == (channel.direction ?
                              bke::node_find_socket(*channel.direction, SOCK_IN, "Color"_ustr) : paint) &&
           link.fromsock == bke::node_find_socket(*channel.texture, SOCK_OUT, "Color"_ustr)))
      {
        connected++;
        continue;
      }
      return false;
    }
  }
  return connected == (channel.bump || channel.direction ? 4 : 3);
}

static const char *stage(Main &main, const MaterialPaintData &stack, OutputChannel &channel)
{
  if (const char *error = bke::material_paint::bake_output(
          main, stack, channel.role, channel.socket, channel.staged))
  {
    return error;
  }
  Image *image = channel.staged;
  IDP_AddToGroup(IDP_EnsureProperties(&image->id), IDP_NewInt(channel.id, output_tag));
  return BKE_image_memorypack(image) ? nullptr : "Could not pack paint output";
}

static constexpr char original_default[] = "_gu_paint_original_default";

static MutableSpan<float> socket_default(bNodeSocket &socket)
{
  if (socket.type == SOCK_RGBA) {
    return {static_cast<bNodeSocketValueRGBA *>(socket.default_value)->value, 4};
  }
  if (socket.type == SOCK_VECTOR) {
    return {static_cast<bNodeSocketValueVector *>(socket.default_value)->value, 3};
  }
  BLI_assert(socket.type == SOCK_FLOAT);
  return {&static_cast<bNodeSocketValueFloat *>(socket.default_value)->value, 1};
}

static Span<float> shader_default(bNodeSocket &socket, float &boolean)
{
  if (socket.type == SOCK_BOOLEAN) {
    boolean = float(static_cast<bNodeSocketValueBoolean *>(socket.default_value)->value);
    return {&boolean, 1};
  }
  return socket_default(socket);
}

/* The artist can edit either the coverage mix or the original Principled
 * socket while connected. Resolve all channels before removing any nodes. */
static bool resolve_default(OutputChannel &channel)
{
  if (!channel.mix || channel.bump || artist_input(channel)->link) {
    return true;
  }
  float boolean;
  const Span<float> shader = shader_default(*channel.input, boolean);
  const Span<float> base = socket_default(*artist_input(channel));
  if (channel.input->type == SOCK_BOOLEAN && !ELEM(base[0], 0.0f, 1.0f)) {
    return false;
  }
  if (base == shader) {
    return true;
  }
  const auto original = IDP_group_lookup_float_array(
      *channel.mix->prop, original_default, shader.size());
  if (!original) {
    /* Older files have no record of which value changed. */
    return false;
  }
  if (base == *original) {
    return true;
  }
  channel.restore_default = shader == *original;
  return channel.restore_default;
}

/* During a multi-channel edit the cached socket link may still describe the
 * previous topology. Follow the actual links, including newly inserted bumps. */
static bNodeLink *incoming(bNodeTree &tree, const bNodeSocket *socket)
{
  for (bNodeLink &link : tree.links) {
    if (link.tosock == socket) {
      return &link;
    }
  }
  return nullptr;
}

static void connect(bContext *C, bNodeTree &tree, bNode &shader, OutputChannel &channel)
{
  if (channel.texture) {
    Image *old = id_cast<Image *>(channel.texture->id);
    channel.texture->id = &channel.staged->id;
    id_us_min(&old->id);
    BKE_ntree_update_tag_node_property(&tree, channel.texture);
    return;
  }
  channel.texture = bke::node_add_static_node(C, tree, SH_NODE_TEX_IMAGE);
  channel.mix = bke::node_add_static_node(C, tree, SH_NODE_MIX);
  channel.texture->id = &channel.staged->id;
  tag_node(*channel.texture, channel.id, channel.socket);
  tag_node(*channel.mix, channel.id, "Paint Coverage");
  const float y = shader.location[1] - (channel.id - 1) * 370;
  channel.mix->location[0] = shader.location[0] - 220;
  channel.mix->location[1] = y;
  channel.texture->location[0] = shader.location[0] - 580;
  channel.texture->location[1] = y;
  auto &settings = *static_cast<NodeShaderMix *>(channel.mix->storage);
  settings.data_type = mix_type(channel);
  BKE_ntree_update_tag_node_property(&tree, channel.mix);
  if (channel.id == 4) {
    channel.bump = bke::node_add_static_node(C, tree, SH_NODE_BUMP);
    tag_node(*channel.bump, channel.id, "Paint Height");
    channel.bump->location[0] = channel.mix->location[0];
    channel.bump->location[1] = y;
    channel.mix->location[0] -= 220;
    channel.texture->location[0] -= 220;
    static_cast<bNodeSocketValueFloat *>(mix_input(channel, false)->default_value)->value = 0;
  }
  bNodeSocket *base = artist_input(channel);
  if (bNodeLink *old = incoming(tree, channel.input)) {
    bNode *node = old->fromnode;
    bNodeSocket *socket = old->fromsock;
    bke::node_remove_link(&tree, *old);
    bke::node_add_link(tree, *node, *socket, channel.bump ? *channel.bump : *channel.mix, *base);
  }
  else if (channel.is_normal()) {
    channel.geometry = bke::node_add_static_node(C, tree, SH_NODE_NEW_GEOMETRY);
    tag_node(*channel.geometry, channel.id, "Original Normal");
    channel.geometry->location[0] = channel.mix->location[0] - 220;
    channel.geometry->location[1] = y + 220;
    bke::node_add_link(tree, *channel.geometry,
                       *bke::node_find_socket(*channel.geometry, SOCK_OUT, "Normal"_ustr),
                       *channel.mix, *base);
  }
  else if (!channel.bump) {
    float boolean;
    const Span<float> original = shader_default(*channel.input, boolean);
    socket_default(*base).copy_from(original);
    IDPropertyTemplate value{};
    value.array.type = IDP_FLOAT;
    value.array.len = original.size();
    IDProperty *saved = IDP_New(IDP_ARRAY, &value, original_default);
    std::copy(original.begin(), original.end(), IDP_array_float_get(saved));
    IDP_AddToGroup(channel.mix->prop, saved);
  }
  bke::node_add_link(tree, *channel.texture,
                     *bke::node_find_socket(*channel.texture, SOCK_OUT, "Alpha"_ustr),
                     *channel.mix, *bke::node_find_socket(*channel.mix, SOCK_IN, "Factor_Float"_ustr));
  bNode *source = channel.texture;
  bNodeSocket *color = bke::node_find_socket(*source, SOCK_OUT, "Color"_ustr);
  if (channel.is_normal()) {
    channel.direction = bke::node_add_static_node(C, tree, SH_NODE_NORMAL_MAP);
    tag_node(*channel.direction, channel.id, "Paint Normal");
    channel.direction->location[0] = channel.mix->location[0] - 220;
    channel.direction->location[1] = y;
    channel.texture->location[0] -= 220;
    bke::node_add_link(tree, *source, *color, *channel.direction,
                       *bke::node_find_socket(*channel.direction, SOCK_IN, "Color"_ustr));
    source = channel.direction;
    color = bke::node_find_socket(*source, SOCK_OUT, "Normal"_ustr);
  }
  bke::node_add_link(tree, *source, *color, *channel.mix, *mix_input(channel, true));
  if (channel.bump) {
    bke::node_add_link(tree,
                       *channel.mix,
                       *mix_result(channel),
                       *channel.bump,
                       *bke::node_find_socket(*channel.bump, SOCK_IN, "Height"_ustr));
    bke::node_add_link(tree,
                       *channel.bump,
                       *bke::node_find_socket(*channel.bump, SOCK_OUT, "Normal"_ustr),
                       shader,
                       *channel.input);
  }
  else {
    bke::node_add_link(tree, *channel.mix, *mix_result(channel), shader, *channel.input);
  }
}

static void disconnect(Main &main, bNodeTree &tree, bNode &shader, OutputChannel &channel)
{
  if (!channel.mix) {
    return;
  }
  if (channel.restore_default) {
    const Span<float> value = socket_default(*artist_input(channel));
    if (channel.input->type == SOCK_BOOLEAN) {
      static_cast<bNodeSocketValueBoolean *>(channel.input->default_value)->value = value[0] != 0;
    }
    else {
      socket_default(*channel.input).copy_from(value);
    }
  }
  bNodeLink *old = channel.geometry ? nullptr : incoming(tree, artist_input(channel));
  bNode *node = old ? old->fromnode : nullptr;
  bNodeSocket *socket = old ? old->fromsock : nullptr;
  if (channel.bump) {
    bke::node_remove_node(&main, tree, *channel.bump, true);
  }
  for (bNode *node : {channel.direction, channel.geometry}) {
    if (node) {
      bke::node_remove_node(&main, tree, *node, true);
    }
  }
  bke::node_remove_node(&main, tree, *channel.mix, true);
  bke::node_remove_node(&main, tree, *channel.texture, true);
  if (node) {
    bke::node_add_link(tree, *node, *socket, shader, *channel.input);
  }
}

/* Connecting copies an unlinked default only once. Disconnecting deletes nodes
 * and their animation curves. Check every affected path before staging images. */
static bool animation_conflict(bNodeTree &tree,
                               const Span<OutputChannel> channels,
                               const bool disconnecting)
{
  if (!tree.adt) {
    return false;
  }
  Vector<std::string> paths;
  for (const OutputChannel &channel : channels) {
    if (disconnecting) {
      for (bNode *node : {channel.texture, channel.mix, channel.bump, channel.direction, channel.geometry}) {
        if (node) {
          const PointerRNA ptr = RNA_pointer_create_discrete(&tree.id, RNA_Node, node);
          paths.append(*RNA_path_from_ID_to_struct(&ptr));
        }
      }
    }
    if (channel.restore_default || (!disconnecting && !channel.mix && !channel.input->link)) {
      const PointerRNA ptr = RNA_pointer_create_discrete(&tree.id, RNA_NodeSocket, channel.input);
      paths.append(*RNA_path_from_ID_to_struct(&ptr) + ".default_value");
    }
  }
  if (paths.is_empty()) {
    return false;
  }
  bool conflict = false;
  const auto check = [&](const FCurve &curve) {
    if (!conflict) {
      for (const std::string &path : paths) {
        if (curve.rna_path().startswith(path)) {
          conflict = true;
          break;
        }
      }
    }
  };
  for (const FCurve &driver : tree.adt->drivers) {
    check(driver);
  }
  animrig::foreach_action_slot_use(tree.id, [&](animrig::Action &action, animrig::slot_handle_t slot) {
    animrig::foreach_fcurve_in_action_slot(action, slot, check);
    return !conflict;
  });
  if (tree.adt->tmpact) {
    animrig::foreach_fcurve_in_action_slot(
        tree.adt->tmpact->wrap(), tree.adt->tmp_slot_handle, check);
  }
  return conflict;
}

static wmOperatorStatus publish_exec(bContext *C, wmOperator *op)
{
  Main *main = CTX_data_main(C);
  Object *ob = CTX_data_active_object(C);
  Material *material = ob ? BKE_object_material_get(ob, ob->actcol) : nullptr;
  if (!material || !ID_IS_EDITABLE(material) || ID_IS_OVERRIDE_LIBRARY(material) ||
      !material->native_paint.version || !material->nodetree)
  {
    return OPERATOR_CANCELLED;
  }
  const bool remove = RNA_boolean_get(op->ptr, "disconnect");
  const MaterialPaintData &stack = material->native_paint;
  bNodeTree &tree = *material->nodetree;
  tree.ensure_topology_cache();
  const Span<bNode *> shaders = tree.nodes_by_type("ShaderNodeBsdfPrincipled"_ustr);
  if (shaders.size() != 1) {
    BKE_report(op->reports, RPT_ERROR, "Expected exactly one Principled shader");
    return OPERATOR_CANCELLED;
  }
  bNode &shader = *shaders.first();
  using namespace bke::material_paint;
  Vector<OutputChannel, 4> channels;
  /* Retain existing sockets when a role is temporarily disabled. This also lets
   * disconnect restore artist links after the last contributing layer is removed. */
  Set<int> enabled;
  for (const bNode *node : tree.all_nodes()) {
    enabled.add(marker(node->prop));
  }
  for (int i = 0; i < int(std::size(shader_channels)); i++) {
    const auto &entry = shader_channels[i];
    bool include = i < 3 || enabled.contains(i + 1);
    if (!remove && !include) {
      const std::string binding = std::string("OUTPUT.") + entry.role;
      for (const PaintStackItem &item : stack.items) {
        if ((i == 3 && item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "OUTPUT.tangent_normal") &&
             item.flags & ShaderOutput) ||
            (i == 3 && item.kind == PAINT_STACK_CHANNEL && STREQ(item.role, "height") &&
             !(item.flags & Locked)) ||
            (item.kind == PAINT_STACK_EFFECT && item.role == binding && item.flags & ShaderOutput))
        {
          include = true;
          break;
        }
      }
    }
    if (include) {
      channels.append({i + 1, entry.evaluation, entry.socket});
    }
  }
  OutputChannel *height = nullptr;
  for (OutputChannel &channel : channels) {
    if (channel.id == 4) {
      height = &channel;
    }
    const bool tangent = STREQ(channel.role, "shader.tangent_normal");
    if ((tangent && !height) ||
        !inspect(tree, tangent && height->bump ? *height->bump : shader, channel)) {
      BKE_report(op->reports, RPT_ERROR, "Edited paint connection, leaving shader intact");
      return OPERATOR_CANCELLED;
    }
    if (remove && !resolve_default(channel)) {
      BKE_reportf(op->reports,
                  RPT_ERROR,
                  "Conflicting %s values. Match the shader and Paint Coverage inputs before disconnecting",
                  channel.socket);
      return OPERATOR_CANCELLED;
    }
  }
  if (animation_conflict(tree, channels, remove)) {
    BKE_report(op->reports,
               RPT_ERROR,
               remove ? "Move animation off affected inputs before disconnecting" :
                        "Connect an animated source node to the shader input before publishing");
    return OPERATOR_CANCELLED;
  }
  if (!remove) {
    for (OutputChannel &channel : channels) {
      if (const char *error = stage(*main, stack, channel)) {
        for (OutputChannel &staged : channels) {
          if (staged.staged) {
            BKE_id_free(main, staged.staged);
          }
        }
        BKE_report(op->reports, RPT_ERROR, error);
        return OPERATOR_CANCELLED;
      }
    }
  }
  const bool live = !remove && RNA_boolean_get(op->ptr, "live");
  const int token = live ? int(channels[0].staged->id.session_uid) : 0;
  IDP_ReplaceInGroup(IDP_EnsureProperties(&material->id), IDP_NewInt(token, live_tag));
  /* Detach the painted normal before removing its destination bump. */
  for (const int64_t index : channels.index_range()) {
    OutputChannel &channel = channels[remove ? channels.size() - 1 - index : index];
    if (live) {
      IDP_AddToGroup(IDP_EnsureProperties(&channel.staged->id), IDP_NewInt(token, live_tag));
    }
    if (remove) {
      disconnect(*main, tree, *channel.destination, channel);
    }
    else {
      if (STREQ(channel.role, "shader.tangent_normal")) {
        channel.destination = height->bump;
        channel.input = bke::node_find_socket(*height->bump, SOCK_IN, "Normal"_ustr);
      }
      connect(C, tree, *channel.destination, channel);
    }
  }
  BKE_main_ensure_invariants(*main);
  for (const OutputChannel &channel : channels) {
    if (channel.prior && channel.prior->id.us == 0) {
      BKE_id_free(main, channel.prior);
    }
  }
  if (live) {
    bke::material_paint::refresh_live(*material);
  }
  DEG_id_tag_update(&material->id, ID_RECALC_SHADING);
  WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, material);
  return OPERATOR_FINISHED;
}

}  // namespace

static bool constant_input(bNodeSocket *input, const MutableSpan<float> result)
{
  if (!input) {
    return false;
  }
  if (input->link) {
    const bNode &node = *input->link->fromnode;
    if (input->link->is_muted() || node.is_muted() ||
        !(node.is_type("ShaderNodeValue"_ustr) || node.is_type("ShaderNodeRGB"_ustr)))
    {
      return false;
    }
    input = input->link->fromsock;
  }
  if (input->type == SOCK_FLOAT) {
    result.fill(socket_default(*input).first());
    return true;
  }
  if (input->type != SOCK_RGBA) {
    return false;
  }
  const Span<float> rgb = socket_default(*input).take_front(3);
  if (result.size() == 1 && (rgb[1] != rgb[0] || rgb[2] != rgb[0])) {
    return false;
  }
  result.copy_from(rgb.take_front(result.size()));
  return true;
}

const char *paint_material_bases(Material &material, PaintMaterialBases &result)
{
  static constexpr const char *connected =
      "The material has textures or nodes below the paint, which cannot be exported yet. "
      "Turn off Fill Unpainted Areas to export only the paint";
  if (!material.nodetree) {
    return "Fill Unpainted Areas needs a Principled shader. Turn it off to export only the paint";
  }
  bNodeTree &tree = *material.nodetree;
  tree.ensure_topology_cache();
  const Span<bNode *> shaders = tree.nodes_by_type("ShaderNodeBsdfPrincipled"_ustr);
  if (shaders.size() != 1 || shaders.first()->is_muted()) {
    return "Fill Unpainted Areas needs one Principled shader. Turn it off to export only the "
           "paint";
  }
  bNode &shader = *shaders.first();
  OutputChannel channels[] = {{1, "color", "Base Color"},
                              {2, "roughness", "Roughness"},
                              {3, "metallic", "Metallic"},
                              {4, "height", "Normal"},
                              {5, "shader.emission", "Emission Color"},
                              {6, "shader.opacity", "Alpha"}};
  const MutableSpan<float> values[] = {{result.color, 3},
                                       {&result.roughness, 1},
                                       {&result.metallic, 1},
                                       {},
                                       {result.emission, 3},
                                       {&result.opacity, 1}};
  for (const int i : IndexRange(int(std::size(channels)))) {
    OutputChannel &channel = channels[i];
    if (!inspect(tree, shader, channel) || !resolve_default(channel)) {
      return "The paint connections in the shader were changed. Use Reconnect Live Preview in the "
             "More menu, or turn off Fill Unpainted Areas";
    }
    bNodeSocket *base = channel.mix ? artist_input(channel) : channel.input;
    if (channel.id == 4) {
      if (base->link) {
        return connected;
      }
      continue;
    }
    if (channel.mix && !base->link && !channel.restore_default) {
      /* Ignore the generated mix link when the underlying default wins. */
      MutableSpan<float> value = values[i];
      value.copy_from(socket_default(*channel.input).take_front(value.size()));
    }
    else if (!constant_input(base, values[i])) {
      return connected;
    }
  }
  /* The strength scales painted emission too, so it only matters where nothing is painted. */
  float strength;
  if (constant_input(bke::node_find_socket(shader, SOCK_IN, "Emission Strength"_ustr),
                     {&strength, 1}))
  {
    result.emission *= strength;
  }
  return nullptr;
}

void PAINT_OT_native_publish(wmOperatorType *ot)
{
  ot->name = "Publish Paint Outputs";
  ot->idname = "PAINT_OT_native_publish";
  ot->description = "Connect native color, roughness, metallic and enabled height to the material";
  ot->exec = publish_exec;
  ot->flag = OPTYPE_UNDO | OPTYPE_INTERNAL;
  RNA_def_boolean(ot->srna, "live", false, "Live", "Refresh output textures on native edits");
  RNA_def_boolean(ot->srna, "disconnect", false, "Disconnect", "Restore previous input connections");
  native_forget_options(ot);
}

}  // namespace blender
