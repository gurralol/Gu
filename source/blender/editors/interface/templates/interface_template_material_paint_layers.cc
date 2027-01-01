/* SPDX-FileCopyrightText: 2027 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edinterface
 *
 * Tree of the native paint layers and groups of a material.
 */

#include "BKE_context.hh"
#include "BKE_material_paint.hh"
#include "BKE_report.hh"

#include "BLI_listbase.hh"
#include "BLI_string.hh"

#include "BLT_translation.hh"

#include "DNA_material_types.h"

#include "ED_undo.hh"

#include "RNA_access.hh"
#include "RNA_prototypes.hh"

#include "UI_interface.hh"
#include "UI_interface_layout.hh"
#include "UI_tree_view.hh"

#include "WM_api.hh"
#include "WM_types.hh"

#include <fmt/format.h>

namespace blender::ui {
namespace material_paint_layers {

using namespace bke::material_paint;

class PaintLayerTreeView : public AbstractTreeView {
  Material &material_;

 public:
  /**
   * Collapsing is stored in the material once the tree has been drawn. While it is being built,
   * searching can open groups temporarily and must not change the file.
   */
  bool is_interactive = false;

  explicit PaintLayerTreeView(Material &material) : material_(material) {}

  void build_tree() override;
  std::unique_ptr<DropTargetInterface> create_drop_target() override;

 private:
  void build_children(TreeViewOrItem &parent, StringRef parent_uid);
};

static const wmDragPaintLayer *drag_data(const wmDrag &drag, const Material &material)
{
  if (drag.type != WM_DRAG_PAINT_LAYER) {
    return nullptr;
  }
  const auto *data = static_cast<const wmDragPaintLayer *>(drag.poin);
  return data->material_session_uid == material.id.session_uid ? data : nullptr;
}

static MoveLocation move_location(const DropLocation location)
{
  switch (location) {
    case DropLocation::Before:
      return MoveLocation::Above;
    case DropLocation::After:
      return MoveLocation::Below;
    case DropLocation::Into:
      break;
  }
  return MoveLocation::Into;
}

/** Let the operator do the move, so that dragging refreshes, reports and undoes like the menus. */
static bool drop_layer(bContext &C,
                       const Material &material,
                       const char *uid,
                       const PaintStackItem *target,
                       const MoveLocation location)
{
  const MaterialPaintData &stack = material.native_paint;
  const PaintStackItem *item = find(stack, uid);
  if (!item) {
    return false;
  }
  if (const char *error = move_check(stack, *item, target, location)) {
    BKE_report(CTX_wm_reports(&C), RPT_WARNING, error);
    return false;
  }
  PointerRNA props = WM_operator_properties_create("PAINT_OT_native_layer");
  RNA_enum_set_identifier(&C, &props, "action", "MOVE");
  RNA_string_set(&props, "uid", item->uid);
  RNA_string_set(&props, "source_uid", target ? target->uid : "");
  RNA_enum_set(&props, "location", int(location));
  const wmOperatorStatus status = WM_operator_name_call(
      &C, "PAINT_OT_native_layer", wm::OpCallContext::ExecDefault, &props, nullptr);
  WM_operator_properties_free(&props);
  return status == OPERATOR_FINISHED;
}

class PaintLayerDropTarget : public TreeViewItemDropTarget {
  const Material &material_;
  std::string uid_;

 public:
  PaintLayerDropTarget(AbstractTreeViewItem &item,
                       const Material &material,
                       std::string uid,
                       const DropBehavior behavior)
      : TreeViewItemDropTarget(item, behavior), material_(material), uid_(std::move(uid))
  {
  }

  bool can_drop(const wmDrag &drag, const char **r_disabled_hint) const override
  {
    const wmDragPaintLayer *data = drag_data(drag, material_);
    const MaterialPaintData &stack = material_.native_paint;
    const PaintStackItem *item = data ? find(stack, data->uid) : nullptr;
    const PaintStackItem *target = find(stack, uid_.c_str());
    if (!item || !target || item == target) {
      return false;
    }
    const char *error = nullptr;
    for (const MoveLocation location :
         {MoveLocation::Above, MoveLocation::Below, MoveLocation::Into})
    {
      if (location == MoveLocation::Into && target->kind != PAINT_STACK_GROUP) {
        continue;
      }
      error = move_check(stack, *item, target, location);
      if (!error) {
        return true;
      }
    }
    *r_disabled_hint = error;
    return false;
  }

  std::string drop_tooltip(const DragInfo &drag_info) const override
  {
    const wmDragPaintLayer *data = drag_data(drag_info.drag_data, material_);
    const MaterialPaintData &stack = material_.native_paint;
    const PaintStackItem *item = data ? find(stack, data->uid) : nullptr;
    const PaintStackItem *target = find(stack, uid_.c_str());
    if (!item || !target) {
      return {};
    }
    if (const char *error = move_check(
            stack, *item, target, move_location(drag_info.drop_location)))
    {
      return TIP_(error);
    }
    switch (drag_info.drop_location) {
      case DropLocation::Into:
        return fmt::format(fmt::runtime(TIP_("Move {} into {}")), item->name, target->name);
      case DropLocation::Before:
        return fmt::format(fmt::runtime(TIP_("Move {} above {}")), item->name, target->name);
      case DropLocation::After:
        return fmt::format(fmt::runtime(TIP_("Move {} below {}")), item->name, target->name);
    }
    return {};
  }

  bool on_drop(bContext *C, const DragInfo &drag_info) const override
  {
    const wmDragPaintLayer *data = drag_data(drag_info.drag_data, material_);
    const PaintStackItem *target = find(material_.native_paint, uid_.c_str());
    return data && target &&
           drop_layer(*C, material_, data->uid, target, move_location(drag_info.drop_location));
  }
};

/** The empty rows below the layers: a place to drag something out of a group. */
class PaintLayerBottomDropTarget : public DropTargetInterface {
  const Material &material_;

 public:
  explicit PaintLayerBottomDropTarget(const Material &material) : material_(material) {}

  bool can_drop(const wmDrag &drag, const char **r_disabled_hint) const override
  {
    const wmDragPaintLayer *data = drag_data(drag, material_);
    const PaintStackItem *item = data ? find(material_.native_paint, data->uid) : nullptr;
    if (!item) {
      return false;
    }
    *r_disabled_hint = move_check(material_.native_paint, *item, nullptr, MoveLocation::Below);
    return *r_disabled_hint == nullptr;
  }

  std::string drop_tooltip(const DragInfo &drag_info) const override
  {
    const wmDragPaintLayer *data = drag_data(drag_info.drag_data, material_);
    const PaintStackItem *item = data ? find(material_.native_paint, data->uid) : nullptr;
    return item ? fmt::format(fmt::runtime(TIP_("Move {} to the bottom")), item->name) : "";
  }

  bool on_drop(bContext *C, const DragInfo &drag_info) const override
  {
    const wmDragPaintLayer *data = drag_data(drag_info.drag_data, material_);
    return data && drop_layer(*C, material_, data->uid, nullptr, MoveLocation::Below);
  }
};

class PaintLayerDragController : public AbstractViewItemDragController {
  const Material &material_;
  std::string uid_;

 public:
  PaintLayerDragController(AbstractView &view, const Material &material, std::string uid)
      : AbstractViewItemDragController(view), material_(material), uid_(std::move(uid))
  {
  }

  std::optional<eWM_DragDataType> get_drag_type() const override
  {
    return WM_DRAG_PAINT_LAYER;
  }

  void *create_drag_data() const override
  {
    /* Identifiers stay valid if the stack changes while dragging. */
    wmDragPaintLayer *data = MEM_new_zeroed<wmDragPaintLayer>(__func__);
    data->material_session_uid = material_.id.session_uid;
    STRNCPY(data->uid, uid_.c_str());
    return data;
  }
};

class PaintLayerViewItem : public AbstractTreeViewItem {
  Material &material_;
  /** Old items are compared with new ones after an edit, which may have freed the record. */
  std::string uid_;
  bool is_group_;
  bool is_collapsed_data_;
  /** The chevron activates a group that hides the active layer. Keep the brush target instead. */
  bool chevron_toggled_ = false;

 public:
  PaintLayerViewItem(Material &material, const PaintStackItem &item)
      : material_(material),
        uid_(item.uid),
        is_group_(item.kind == PAINT_STACK_GROUP),
        is_collapsed_data_(item.ui_flags & PAINT_STACK_UI_COLLAPSED)
  {
    this->label_ = item.name;
    /* Organizing layers by dragging should not change what the brush paints on. */
    this->select_on_click_set();
  }

  void build_row(Layout &row) override
  {
    PaintStackItem *item = this->item();
    if (!item) {
      return;
    }
    const MaterialPaintData &stack = material_.native_paint;
    PointerRNA ptr = RNA_pointer_create_discrete(&material_.id, RNA_PaintStackItem, item);
    row.use_property_decorate_set(false);

    Layout &eye = row.row(true);
    eye.active_set(this->parents_visible());
    eye.prop(
        &ptr, "hidden", ITEM_R_ICON_ONLY, "", item->flags & Hidden ? ICON_HIDE_ON : ICON_HIDE_OFF);

    Layout &body = row.row(true);
    body.active_set(!(item->flags & Hidden) && this->parents_visible());

    PaintStackItem *color = nullptr;
    PaintStackItem *mask = nullptr;
    bool is_style = false;
    for (PaintStackItem &child : stack.items) {
      if (!STREQ(child.parent_uid, item->uid)) {
        continue;
      }
      if (child.kind == PAINT_STACK_MASK) {
        mask = &child;
      }
      else if (child.kind == PAINT_STACK_CHANNEL && STREQ(child.role, "color") &&
               !(child.flags & Locked))
      {
        color = &child;
      }
      is_style |= StringRef(child.role).startswith("STYLE");
    }

    int icon = ICON_BRUSH_DATA;
    if (is_group_) {
      icon = ICON_FILE_FOLDER;
    }
    else if (item->flags & Fill) {
      icon = ICON_SHADERFX;
      if (color && !is_style) {
        PointerRNA color_ptr = RNA_pointer_create_discrete(
            &material_.id, RNA_PaintStackItem, color);
        Layout &swatch = body.row(true);
        swatch.ui_units_x_set(0.8f);
        swatch.emboss_set(EmbossType::Emboss);
        swatch.prop(&color_ptr, "color", UI_ITEM_NONE, "", ICON_NONE);
        icon = ICON_NONE;
      }
    }
    body.label(this->label_, icon);

    if (is_group_ && is_collapsed_data_ && this->contains_active()) {
      /* The selected layer is in here. */
      body.label("", ICON_LAYER_ACTIVE);
    }
    if (item->flags & Locked) {
      body.label("", ICON_LOCKED);
    }
    if (mask && !is_group_) {
      const bool is_active = STREQ(mask->uid, stack.active_uid);
      Layout &sub = body.row(true);
      sub.emboss_set(is_active ? EmbossType::Emboss : EmbossType::None);
      PointerRNA props = sub.op("MATERIAL_OT_native_target",
                                "",
                                ICON_MOD_MASK,
                                wm::OpCallContext::ExecDefault,
                                is_active ? ITEM_O_DEPRESS : UI_ITEM_NONE);
      if (props.data) {
        RNA_string_set(&props, "uid", item->uid);
        RNA_string_set(&props, "channel", "mask");
      }
    }
    Layout &opacity = body.row(true);
    opacity.ui_units_x_set(2.2f);
    opacity.emboss_set(EmbossType::None);
    opacity.prop(&ptr, "opacity", UI_ITEM_NONE, "", ICON_NONE);
  }

  bool supports_collapsing() const override
  {
    return is_group_;
  }

  std::optional<bool> should_be_collapsed() const override
  {
    return is_group_ ? std::optional(is_collapsed_data_) : std::nullopt;
  }

  bool set_collapsed(const bool collapsed) override
  {
    if (!AbstractTreeViewItem::set_collapsed(collapsed)) {
      return false;
    }
    if (static_cast<PaintLayerTreeView &>(this->get_tree_view()).is_interactive) {
      if (PaintStackItem *item = this->item()) {
        SET_FLAG_FROM_TEST(item->ui_flags, collapsed, PAINT_STACK_UI_COLLAPSED);
      }
    }
    return true;
  }

  void on_collapse_change(bContext &C, const bool /*is_collapsed*/) override
  {
    chevron_toggled_ = true;
    /* #set_collapsed() stored the value. Redraw other editors that show this material. */
    WM_event_add_notifier(&C, NC_MATERIAL, &material_);
  }

  std::optional<bool> should_be_active() const override
  {
    /* An active row opens the groups around it. Keep them closed when the artist closed them. */
    const MaterialPaintData &stack = material_.native_paint;
    const PaintStackItem *active = active_row(stack);
    if (!active || uid_ != active->uid) {
      return false;
    }
    for (const PaintStackItem *parent = find(stack, active->parent_uid); parent;
         parent = find(stack, parent->parent_uid))
    {
      if (parent->ui_flags & PAINT_STACK_UI_COLLAPSED) {
        return false;
      }
    }
    return true;
  }

  void on_activate(bContext &C) override
  {
    if (chevron_toggled_) {
      chevron_toggled_ = false;
      return;
    }
    const PaintStackItem *item = this->item();
    if (!item) {
      return;
    }
    PointerRNA ptr = RNA_pointer_create_discrete(
        &material_.id, RNA_MaterialPaintData, &material_.native_paint);
    PropertyRNA *prop = RNA_struct_find_property(&ptr, "active_index");
    RNA_property_int_set(&ptr, prop, BLI_findindex(&material_.native_paint.items, item));
    RNA_property_update(&C, &ptr, prop);
    ED_undo_push(&C, "Active Paint Layer");
  }

  bool supports_renaming() const override
  {
    const PaintStackItem *item = this->item();
    return item && !(item->flags & Locked);
  }

  bool rename(const bContext &C, StringRefNull new_name) override
  {
    PaintStackItem *item = this->item();
    if (!item || new_name.is_empty() || new_name == item->name) {
      return false;
    }
    PointerRNA ptr = RNA_pointer_create_discrete(&material_.id, RNA_PaintStackItem, item);
    PropertyRNA *prop = RNA_struct_find_property(&ptr, "name");
    bContext &context = const_cast<bContext &>(C);
    RNA_property_string_set(&ptr, prop, new_name.c_str());
    RNA_property_update(&context, &ptr, prop);
    /* Rows are matched by name first when the tree is rebuilt. */
    this->label_ = item->name;
    ED_undo_push(&context, "Rename Paint Layer");
    return true;
  }

  void delete_item(bContext *C) override
  {
    /* Deleting a group removes its contents, so ask like the button does. */
    PointerRNA props = WM_operator_properties_create("MATERIAL_OT_native_delete");
    RNA_string_set(&props, "uid", uid_.c_str());
    WM_operator_name_call(
        C, "MATERIAL_OT_native_delete", wm::OpCallContext::InvokeDefault, &props, nullptr);
    WM_operator_properties_free(&props);
  }

  void build_context_menu(bContext &C, Layout &layout) const override
  {
    if (MenuType *mt = WM_menutype_find("MATERIAL_MT_native_layer", true)) {
      menutype_draw(&C, mt, &layout);
    }
  }

  std::unique_ptr<AbstractViewItemDragController> create_drag_controller() const override
  {
    return std::make_unique<PaintLayerDragController>(this->get_tree_view(), material_, uid_);
  }

  std::unique_ptr<TreeViewItemDropTarget> create_drop_target() override
  {
    return std::make_unique<PaintLayerDropTarget>(*this,
                                                  material_,
                                                  uid_,
                                                  is_group_ ? DropBehavior::ReorderAndInsert :
                                                              DropBehavior::Reorder);
  }

 protected:
  /** Names are not unique. */
  bool matches_single(const AbstractTreeViewItem &other) const override
  {
    const auto *other_item = dynamic_cast<const PaintLayerViewItem *>(&other);
    return other_item && uid_ == other_item->uid_;
  }

 private:
  PaintStackItem *item() const
  {
    return find(material_.native_paint, uid_.c_str());
  }

  static const PaintStackItem *active_row(const MaterialPaintData &stack)
  {
    /* Selecting a canvas, mask or channel highlights the layer that owns it. */
    const PaintStackItem *item = find(stack, stack.active_uid);
    while (item && !is_row(*item)) {
      item = find(stack, item->parent_uid);
    }
    return item;
  }

  bool contains_active() const
  {
    const MaterialPaintData &stack = material_.native_paint;
    const PaintStackItem *active = active_row(stack);
    while (active && active->parent_uid[0]) {
      active = find(stack, active->parent_uid);
      if (active && uid_ == active->uid) {
        return true;
      }
    }
    return false;
  }

  bool parents_visible() const
  {
    const MaterialPaintData &stack = material_.native_paint;
    const PaintStackItem *item = this->item();
    while (item && item->parent_uid[0]) {
      item = find(stack, item->parent_uid);
      if (item && item->flags & Hidden) {
        return false;
      }
    }
    return true;
  }
};

void PaintLayerTreeView::build_children(TreeViewOrItem &parent, const StringRef parent_uid)
{
  /* Later records are higher in the stack. */
  for (const PaintStackItem *item = material_.native_paint.items.last(); item; item = item->prev) {
    if (is_row(*item) && parent_uid == item->parent_uid) {
      PaintLayerViewItem &row = parent.add_tree_item<PaintLayerViewItem>(material_, *item);
      if (item->kind == PAINT_STACK_GROUP) {
        this->build_children(row, item->uid);
      }
    }
  }
}

void PaintLayerTreeView::build_tree()
{
  this->build_children(*this, "");
}

std::unique_ptr<DropTargetInterface> PaintLayerTreeView::create_drop_target()
{
  return std::make_unique<PaintLayerBottomDropTarget>(material_);
}

}  // namespace material_paint_layers

void template_material_paint_layers(Layout *layout, bContext *C, Material *material)
{
  /* The tree relies on parents preceding their children. */
  if (!material || !material->native_paint.version ||
      bke::material_paint::validate(material->native_paint))
  {
    return;
  }
  auto view = std::make_unique<material_paint_layers::PaintLayerTreeView>(*material);
  material_paint_layers::PaintLayerTreeView &tree = *view;
  AbstractTreeView *tree_view = block_add_view(
      *layout->block(), "Material Paint Layer Tree View", std::move(view));
  tree_view->set_context_menu_title("Paint Layer");
  tree_view->set_default_rows(6);
  TreeViewBuilder::build_tree_view(*C, *tree_view, *layout);
  tree.is_interactive = true;
}

}  // namespace blender::ui
