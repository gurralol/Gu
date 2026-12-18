/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <thread>

#include "quad_remesh.hh"

namespace blender::ed::object::quad {

/* One worker per preview. Its owner holds the immutable snapshot until after join.
 * Settings are copied so no brush data can change underneath the worker. */
class PreviewJob {
 private:
  Result result_;
  std::atomic_bool ready_ = false;
  /* Destroy the thread first. std::jthread requests cancellation and joins on teardown. */
  std::jthread worker_;

 public:
  bool running() const
  {
    return worker_.joinable();
  }

  void start(const Surface &surface, const Options &options)
  {
    BLI_assert(!running());
    ready_ = false;
    worker_ = std::jthread([this, &surface, options](std::stop_token stop) {
      result_ = solve(surface, options, stop);
      ready_ = true;
    });
  }

  void cancel()
  {
    worker_.request_stop();
  }

  bool take_result(Result &result)
  {
    if (!running() || !ready_) {
      return false;
    }
    worker_.join();
    if (worker_.get_stop_token().stop_requested()) {
      /* A cancel can arrive after the solve has finished but before the timer runs. */
      result_ = {};
      result = {{}, {}, "Solve cancelled"};
    }
    else {
      result = std::move(result_);
    }
    return true;
  }
};

}  // namespace blender::ed::object::quad
