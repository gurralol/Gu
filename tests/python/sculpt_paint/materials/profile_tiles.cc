/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Standalone timing probe for two opaque colors mixed by a single-channel coverage map.
 * The Python caller supplies contiguous float32 buffers. Keep this independent of Blender APIs. */
#include <algorithm>
#include <cstddef>

extern "C" void profile_mix(const int side,
                            const int tile,
                            const float *base,
                            const float *coat,
                            const float *coverage,
                            float *rgba)
{
  for (int y0 = 0; y0 < side; y0 += tile) {
    for (int x0 = 0; x0 < side; x0 += tile) {
      for (int y = y0; y < std::min(side, y0 + tile); ++y) {
        for (int x = x0; x < std::min(side, x0 + tile); ++x) {
          const std::size_t i = std::size_t(y) * side + x;
          const float w = coverage[i];
          for (int c = 0; c < 3; ++c) {
            rgba[i * 4 + c] = base[c] * (1.0f - w) + coat[c] * w;
          }
          rgba[i * 4 + 3] = 1.0f;
        }
      }
    }
  }
}
