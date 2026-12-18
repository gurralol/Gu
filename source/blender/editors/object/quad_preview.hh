/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <optional>

#include "quad_job.hh"
#include "quad_overlay.hh"

namespace blender::ed::object::quad {

/* The snapshot, previous good result and current job have different lifetimes.
 * In particular Retry never uses the already remeshed cage as input. */
struct Preview {
  const Surface surface;
  Options options;
  Settings submitted;
  Overlay overlay;
  std::optional<Result> result;
  std::string message;
  bool stale = false;
  PreviewJob job;

  Preview(Surface &&snapshot, Options settings)
      : surface(std::move(snapshot)), options(std::move(settings)), overlay(surface, options)
  {
  }

  bool matches(const Surface &current) const
  {
    return surface.positions == current.positions && surface.triangles == current.triangles &&
           surface.groups == current.groups;
  }

  const Result *visible() const
  {
    return result ? &*result : nullptr;
  }

  bool can_keep() const
  {
    return !job.running() && result.has_value() && !stale;
  }

  void changed()
  {
    stale = result.has_value();
    message.clear();
  }

  void start()
  {
    changed();
    submitted = options;
    job.start(surface, options);
  }

  bool update()
  {
    Result next;
    if (!job.take_result(next)) {
      return false;
    }
    if (!next.error.empty()) {
      message = std::move(next.error);
      stale = result.has_value();
    }
    else {
      result = std::move(next);
      stale = submitted != options;
      message.clear();
    }
    return true;
  }
};

}  // namespace blender::ed::object::quad
