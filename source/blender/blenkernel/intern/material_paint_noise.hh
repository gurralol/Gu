/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <bit>
#include <cmath>

#include "BLI_array.hh"
#include "BLI_fixed_width_int.hh"

namespace blender::bke::material_paint {

/** Match the previous material_eval_masks two-band value noise. Legacy files
 * store only the seed and scale, so changing the random stream would move all
 * of the painted details. No mutable random state is shared between workers. */
class MaskNoise {
  struct Cell {
    int a, b;
    float weight;
  };

  struct Band {
    Array<Cell> u, v;
  };

  Array<float> grid_ = Array<float>(256 * 256);
  Band low_, high_;
  int size_;

  /* NumPy SeedSequence for one unsigned seed, with a four-word pool and eight
   * output words. Only seeds exactly representable in the paint record are used. */
  static std::array<uint32_t, 8> seed_words(const uint32_t seed)
  {
    uint32_t factor = 0x43b0d7e5u;
    const auto mix = [&](uint32_t word) {
      word ^= factor;
      factor *= 0x931e8875u;
      word *= factor;
      return word ^ (word >> 16);
    };
    uint32_t pool[] = {mix(seed), mix(0), mix(0), mix(0)};
    for (int i = 0; i < 4; i++) {
      for (int j = 0; j < 4; j++) {
        if (i != j) {
          const uint32_t x = 0xca01f9ddu * pool[j] - 0x4973f715u * mix(pool[i]);
          pool[j] = x ^ (x >> 16);
        }
      }
    }
    factor = 0x8b51f9ddu;
    std::array<uint32_t, 8> words;
    for (int i = 0; i < 8; i++) {
      uint32_t x = pool[i % 4] ^ factor;
      factor *= 0x58f38dedu;
      x *= factor;
      words[i] = x ^ (x >> 16);
    }
    return words;
  }

  /* PCG64 XSL-RR outputs two 24-bit float samples per step, low half first. */
  void generate_grid(const uint32_t seed)
  {
    using Word = fixed_width_int::UInt128_32;
    const auto words = seed_words(seed);
    Word multiplier, state, stream;
    multiplier.v = {0x9fccf645u, 0x4385df64u, 0x1fc65da4u, 0x2360ed05u};
    state.v = {words[2], words[3], words[0], words[1]};
    stream.v = {words[6], words[7], words[4], words[5]};
    const Word increment = stream + stream + Word(1);
    state = (state + increment) * multiplier + increment;
    for (int i = 0; i < grid_.size(); i += 2) {
      state = state * multiplier + increment;
      const uint64_t bits = uint64_t(state.v[0] ^ state.v[2]) |
                            (uint64_t(state.v[1] ^ state.v[3]) << 32);
      const uint64_t random = std::rotr(bits, int(state.v[3] >> 26));
      grid_[i] = float(uint32_t(random) >> 8) * 0x1p-24f - 0.5f;
      grid_[i + 1] = float(random >> 40) * 0x1p-24f - 0.5f;
    }
  }

  Array<Cell> coordinates(const int offset, const double frequency) const
  {
    Array<Cell> cells(size_);
    for (const int64_t i : cells.index_range()) {
      const double p = ((i + 0.5) / size_ + offset) * frequency;
      const double base = std::floor(p);
      const int a = int(std::fmod(base, 256.0));
      const float t = float(p - base);
      cells[i] = {a, (a + 1) & 255, t * t * (3 - 2 * t)};
    }
    return cells;
  }

  float sample(const Band &band, const int x, const int y) const
  {
    const Cell u = band.u[x], v = band.v[y];
    const auto row = [&](const int i) {
      return grid_[i * 256 + u.a] * (1 - u.weight) + grid_[i * 256 + u.b] * u.weight;
    };
    const float lower = row(v.a);
    return lower + (row(v.b) - lower) * v.weight;
  }

 public:
  MaskNoise(const int size, const int tile, const double scale, const uint32_t seed) : size_(size)
  {
    const int u = (tile - 1001) % 10, v = (tile - 1001) / 10;
    low_ = {coordinates(u, scale), coordinates(v, scale)};
    high_ = {coordinates(u, 4.7 * scale), coordinates(v, 4.7 * scale)};
    generate_grid(seed);
  }

  float operator[](const int64_t pixel) const
  {
    const int x = pixel % size_, y = pixel / size_;
    return 0.65f * sample(low_, x, y) + 0.35f * sample(high_, x, y);
  }
};

}  // namespace blender::bke::material_paint
