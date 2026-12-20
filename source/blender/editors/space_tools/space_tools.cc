/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "DNA_space_types.h"
#include "DNA_windowmanager_types.h"

#include "MEM_guardedalloc.h"
#include "BLI_listbase.hh"
#include "BLI_string.hh"
#include "BKE_screen.hh"
#include "BLO_read_write.hh"

#include "ED_screen.hh"
#include "ED_space_api.hh"
#include "UI_interface.hh"
#include "UI_view2d.hh"
#include "WM_api.hh"
#include "WM_types.hh"

namespace blender::ed::tools {

template<typename Space, int ID> static SpaceLink *create(const ScrArea *, const Scene *)
{
  auto *space = MEM_new<Space>(__func__);
  space->spacetype = ID;
  ARegion *header = BKE_area_region_new();
  header->regiontype = RGN_TYPE_HEADER;
  header->alignment = RGN_ALIGN_TOP;
  BLI_addtail(&space->regionbase, header);
  ARegion *window = BKE_area_region_new();
  window->regiontype = RGN_TYPE_WINDOW;
  BLI_addtail(&space->regionbase, window);
  return reinterpret_cast<SpaceLink *>(space);
}

static void listen(const wmRegionListenerParams *params)
{
  const wmNotifier &note = *params->notifier;
  if (ELEM(note.category, NC_SCENE, NC_OBJECT, NC_GROUP, NC_GEOM, NC_ID, NC_SPACE, NC_SCREEN) ||
      (note.category == NC_WM && note.data == ND_UNDO))
  {
    ED_region_tag_redraw(params->region);
  }
}

}  // namespace blender::ed::tools

namespace blender {

template<typename Space, int ID> static void register_space(const char *name)
{
  auto st = std::make_unique<SpaceType>();
  st->spaceid = ID;
  STRNCPY(st->name, name);
  st->struct_size = sizeof(Space);
  st->create = ed::tools::create<Space, ID>;
  st->free = [](SpaceLink *) {};
  st->init = [](wmWindowManager *, ScrArea *) {};
  st->duplicate = [](SpaceLink *sl) {
    auto *copy = MEM_dupalloc(reinterpret_cast<Space *>(sl));
    return reinterpret_cast<SpaceLink *>(copy);
  };
  st->blend_write = [](BlendWriter *writer, SpaceLink *sl) {
    writer->write_struct_cast<Space>(sl);
  };

  auto *window = MEM_new_zeroed<ARegionType>(__func__);
  window->regionid = RGN_TYPE_WINDOW;
  if constexpr (ID == SPACE_PATTERN) {
    window->init = [](wmWindowManager *wm, ARegion *region) {
      wmKeyMap *map = WM_keymap_ensure(
          wm->runtime->defaultconf, "Pattern Editor", SPACE_PATTERN, RGN_TYPE_WINDOW);
      WM_event_add_keymap_handler(&region->runtime->handlers, map);
    };
    /* The pattern canvas uses a post-pixel draw handler. */
    window->draw = [](const bContext *, ARegion *) {};
  }
  else {
    window->init = [](wmWindowManager *wm, ARegion *region) {
      region->v2d.scroll = V2D_SCROLL_RIGHT | V2D_SCROLL_VERTICAL_HIDE;
      ED_region_panels_init(wm, region);
    };
    window->layout = ED_region_panels_layout;
    window->draw = ED_region_panels_draw;
  }
  window->listener = ed::tools::listen;
  window->keymapflag = ED_KEYMAP_UI;
  BLI_addhead(&st->regiontypes, window);

  auto *header = MEM_new_zeroed<ARegionType>(__func__);
  header->regionid = RGN_TYPE_HEADER;
  header->prefsizey = HEADERY;
  header->keymapflag = ED_KEYMAP_UI | ED_KEYMAP_VIEW2D | ED_KEYMAP_HEADER;
  header->init = [](wmWindowManager *, ARegion *region) { ED_region_header_init(region); };
  header->draw = ED_region_header;
  header->listener = ed::tools::listen;
  BLI_addhead(&st->regiontypes, header);
  BKE_spacetype_register(std::move(st));
}

void ED_spacetype_tools()
{
  register_space<SpaceTools, SPACE_TOOLS>("Tools");
  register_space<SpacePattern, SPACE_PATTERN>("Pattern Editor");
}

}  // namespace blender
