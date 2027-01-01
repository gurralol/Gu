/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <memory>

namespace blender::gpu {

/** Resources released with their owning context still active, before backend teardown.
 * Never retain references across context switches. */
struct ContextCache {
  virtual ~ContextCache() = default;
};

namespace context_cache_internal {
std::unique_ptr<ContextCache> &context_cache_slot(const void *key);
}

template<typename T> T &context_cache_get()
{
  static const char key = 0;
  auto &slot = context_cache_internal::context_cache_slot(&key);
  if (!slot) {
    slot = std::make_unique<T>();
  }
  return static_cast<T &>(*slot);
}

}  // namespace blender::gpu
