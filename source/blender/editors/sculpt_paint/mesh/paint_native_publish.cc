/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Renderer boundary. The compositor never reads this graph or treats an output as a source. */

#include "BKE_context.hh"
#include "BKE_idprop.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_library.hh"
#include "BKE_main_invariants.hh"
#include "BKE_material.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_node.hh"
#include "BKE_node_legacy_types.hh"
#include "BKE_node_runtime.hh"
#include "BKE_node_tree_update.hh"
#include "BKE_report.hh"
#include "BLI_listbase.hh"
#include "BLI_string_utf8.hh"
#include "DEG_depsgraph.hh"
#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_node_types.h"
#include "DNA_object_types.h"
#include "IMB_imbuf_types.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"

namespace blender {
namespace {

constexpr char output_tag[] = "_gu_native_output_v1";

struct OutputChannel {
  int id;
  const char *role;
  const char *socket;
  bNode *texture = nullptr;
  bNode *mix = nullptr;
  bNodeSocket *input = nullptr;
  Image *staged = nullptr;
  Image *prior = nullptr;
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

static bNodeSocket *mix_input(const OutputChannel &channel, const bool painted)
{
  if (channel.id == 1) {
    return bke::node_find_socket(*channel.mix, SOCK_IN, painted ? "B_Color"_ustr : "A_Color"_ustr);
  }
  return bke::node_find_socket(*channel.mix, SOCK_IN, painted ? "B_Float"_ustr : "A_Float"_ustr);
}

static bNodeSocket *mix_result(const OutputChannel &channel)
{
  return bke::node_find_socket(
      *channel.mix, SOCK_OUT, channel.id == 1 ? "Result_Color"_ustr : "Result_Float"_ustr);
}

static bool inspect(bNodeTree &tree, bNode &shader, OutputChannel &channel)
{
  channel.input = bke::node_find_socket(shader, SOCK_IN, UString(channel.socket));
  if (!channel.input || (channel.input->link && channel.input->link->is_muted())) {
    return false;
  }
  for (bNode *node : tree.all_nodes()) {
    if (marker(node->prop) != channel.id) {
      continue;
    }
    if (node->is_type("ShaderNodeMix"_ustr) && !channel.mix) {
      channel.mix = node;
    }
    else if (node->is_type("ShaderNodeTexImage"_ustr) && !channel.texture) {
      channel.texture = node;
    }
    else {
      return false;
    }
  }
  if (!channel.mix && !channel.texture) {
    return true;
  }
  if (!channel.mix || !channel.texture || channel.mix->is_muted() || channel.texture->is_muted() ||
      !channel.texture->id || GS(channel.texture->id->name) != ID_IM ||
      marker(channel.texture->id->properties) != channel.id ||
      BKE_image_is_dirty(id_cast<Image *>(channel.texture->id)))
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
  bNodeSocket *base = mix_input(channel, false);
  bNodeSocket *paint = mix_input(channel, true);
  int connected = 0;
  for (const bNodeLink &link : tree.links) {
    if (link.fromnode == channel.texture || link.fromnode == channel.mix ||
        link.tonode == channel.texture || link.tonode == channel.mix)
    {
      if (link.is_muted()) {
        return false;
      }
      if (link.tosock == base && link.fromnode != channel.texture && link.fromnode != channel.mix) {
        continue;
      }
      if ((link.tosock == channel.input && link.fromsock == mix_result(channel)) ||
          (link.tosock == factor &&
           link.fromsock == bke::node_find_socket(*channel.texture, SOCK_OUT, "Alpha"_ustr)) ||
          (link.tosock == paint &&
           link.fromsock == bke::node_find_socket(*channel.texture, SOCK_OUT, "Color"_ustr)))
      {
        connected++;
        continue;
      }
      return false;
    }
  }
  return connected == 3;
}

static const char *stage(Main &main, const MaterialPaintData &stack, OutputChannel &channel)
{
  const int size = stack.resolution;
  const float clear[4] = {};
  const bool color = channel.id == 1;
  Image *image = BKE_image_add_generated(&main, size, size, channel.socket, 32, true,
                                         IMA_GENTYPE_BLANK, clear, false, !color, false);
  channel.staged = image;
  if (!image) {
    return "Could not allocate paint output";
  }
  image->alpha_mode = color ? IMA_ALPHA_PREMUL : IMA_ALPHA_CHANNEL_PACKED;
  IDP_AddToGroup(IDP_EnsureProperties(&image->id), IDP_NewInt(channel.id, output_tag));
  ImBuf *buf = BKE_image_acquire_ibuf(image, nullptr, nullptr);
  if (!buf || !buf->float_data()) {
    BKE_image_release_ibuf(image, buf, nullptr);
    return "Could not allocate paint output pixels";
  }
  MutableSpan<float4> pixels(reinterpret_cast<float4 *>(buf->float_data_for_write()),
                             int64_t(size) * size);
  const char *error = bke::material_paint::evaluate(
      stack, channel.role, 1001, std::min(size, 128), pixels);
  if (!error && !color) {
    for (float4 &pixel : pixels) {
      if (pixel.w > 0) {
        pixel.x = pixel.y = pixel.z = pixel.x / pixel.w;
      }
    }
  }
  BKE_image_release_ibuf(image, buf, nullptr);
  if (error) {
    return error;
  }
  return BKE_image_memorypack(image) ? nullptr : "Could not pack paint output";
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
  settings.data_type = channel.id == 1 ? SOCK_RGBA : SOCK_FLOAT;
  BKE_ntree_update_tag_node_property(&tree, channel.mix);
  bNodeSocket *base = mix_input(channel, false);
  if (bNodeLink *old = channel.input->link) {
    bNode *node = old->fromnode;
    bNodeSocket *socket = old->fromsock;
    bke::node_remove_link(&tree, *old);
    bke::node_add_link(tree, *node, *socket, *channel.mix, *base);
  }
  else if (channel.id == 1) {
    auto *dst = static_cast<bNodeSocketValueRGBA *>(base->default_value);
    const auto *src = static_cast<bNodeSocketValueRGBA *>(channel.input->default_value);
    std::copy_n(src->value, 4, dst->value);
  }
  else {
    static_cast<bNodeSocketValueFloat *>(base->default_value)->value =
        static_cast<bNodeSocketValueFloat *>(channel.input->default_value)->value;
  }
  bke::node_add_link(tree, *channel.texture,
                     *bke::node_find_socket(*channel.texture, SOCK_OUT, "Alpha"_ustr),
                     *channel.mix, *bke::node_find_socket(*channel.mix, SOCK_IN, "Factor_Float"_ustr));
  bke::node_add_link(tree, *channel.texture,
                     *bke::node_find_socket(*channel.texture, SOCK_OUT, "Color"_ustr),
                     *channel.mix, *mix_input(channel, true));
  bke::node_add_link(tree, *channel.mix, *mix_result(channel), shader, *channel.input);
}

static void disconnect(Main &main, bNodeTree &tree, bNode &shader, OutputChannel &channel)
{
  if (!channel.mix) {
    return;
  }
  bNodeLink *old = mix_input(channel, false)->link;
  bNode *node = old ? old->fromnode : nullptr;
  bNodeSocket *socket = old ? old->fromsock : nullptr;
  bke::node_remove_node(&main, tree, *channel.mix, true);
  bke::node_remove_node(&main, tree, *channel.texture, true);
  if (node) {
    bke::node_add_link(tree, *node, *socket, shader, *channel.input);
  }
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
  if (!remove) {
    if (stack.resolution < 1 || stack.resolution > 8192) {
      return OPERATOR_CANCELLED;
    }
    for (const PaintStackItem &item : stack.items) {
      if (item.image && item.image->source == IMA_SRC_TILED) {
        BKE_report(op->reports, RPT_ERROR, "Multi-tile publication is unavailable");
        return OPERATOR_CANCELLED;
      }
    }
  }
  bNodeTree &tree = *material->nodetree;
  tree.ensure_topology_cache();
  const Span<bNode *> shaders = tree.nodes_by_type("ShaderNodeBsdfPrincipled"_ustr);
  if (shaders.size() != 1) {
    BKE_report(op->reports, RPT_ERROR, "Expected exactly one Principled shader");
    return OPERATOR_CANCELLED;
  }
  bNode &shader = *shaders.first();
  OutputChannel channels[] = {{1, "color", "Base Color"},
                              {2, "roughness", "Roughness"},
                              {3, "metallic", "Metallic"}};
  for (OutputChannel &channel : channels) {
    if (!inspect(tree, shader, channel)) {
      BKE_report(op->reports, RPT_ERROR, "Edited paint connection, leaving shader intact");
      return OPERATOR_CANCELLED;
    }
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
  for (OutputChannel &channel : channels) {
    if (remove) {
      disconnect(*main, tree, shader, channel);
    }
    else {
      connect(C, tree, shader, channel);
    }
  }
  BKE_main_ensure_invariants(*main);
  for (const OutputChannel &channel : channels) {
    if (channel.prior && channel.prior->id.us == 0) {
      BKE_id_free(main, channel.prior);
    }
  }
  DEG_id_tag_update(&material->id, ID_RECALC_SHADING);
  WM_event_add_notifier(C, NC_MATERIAL | ND_SHADING, material);
  return OPERATOR_FINISHED;
}

}  // namespace

void PAINT_OT_native_publish(wmOperatorType *ot)
{
  ot->name = "Publish Paint Outputs";
  ot->idname = "PAINT_OT_native_publish";
  ot->description = "Connect a snapshot of native color, roughness and metallic to the material";
  ot->exec = publish_exec;
  ot->flag = OPTYPE_UNDO | OPTYPE_INTERNAL;
  RNA_def_boolean(ot->srna, "disconnect", false, "Disconnect", "Restore previous input connections");
}

}  // namespace blender
