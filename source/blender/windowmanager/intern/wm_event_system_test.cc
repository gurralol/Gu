/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: Apache-2.0 */

#include "testing/testing.h"

#include "BKE_context.hh"
#include "CLG_log.h"
#include "DNA_listBase.h"
#include "wm_event_system.hh"

namespace blender::tests {

TEST(wm_event, postponed_ui_handler_cleanup)
{
  CLG_init();
  bContext *C = CTX_create();
  const auto handle = [](bContext *, const wmEvent *, void *) { return 0; };
  const auto remove = [](bContext *, void *data) { ++*static_cast<int *>(data); };

  for (const bool shutdown : {false, true}) {
    ListBaseT<wmEventHandler> handlers{};
    int live = 0, released = 0;
    WM_event_add_ui_handler(C, &handlers, handle, remove, &live, eWM_EventHandlerFlag(0));
    WM_event_add_ui_handler(C, &handlers, handle, remove, &released, eWM_EventHandlerFlag(0));

    /* A panel drag ends on mouse release. Quit before another event can unlink its handler. */
    WM_event_remove_ui_handler(&handlers, handle, remove, &released, true);
    remove(C, &released);
    if (shutdown) {
      WM_event_remove_handlers(C, &handlers);
    }
    else {
      WM_event_free_ui_handler_all(C, &handlers, handle, remove);
    }
    EXPECT_TRUE(handlers.is_empty());
    EXPECT_EQ(live, 1);
    EXPECT_EQ(released, 1);
  }
  CTX_free(C);
  CLG_exit();
}

}  // namespace blender::tests
