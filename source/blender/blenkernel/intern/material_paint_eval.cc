/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Deterministic reference compositor for native paint canvases. */

#include "BKE_material_paint_eval.hh"
#include "BKE_image.hh"
#include "BKE_material_paint.hh"

#include "BLI_array.hh"
#include "BLI_listbase.hh"
#include "BLI_math_color_c.hh"
#include "BLI_math_vector.hh"
#include "BLI_task.hh"
#include "BLI_vector.hh"

#include "DNA_image_types.h"
#include "IMB_imbuf_types.hh"

namespace blender::bke::material_paint {

struct Plane {
  const float *floats = nullptr;
  const uint8_t *bytes = nullptr;

  bool empty() const
  {
    return !floats && !bytes;
  }

  float alpha(const int64_t pixel) const
  {
    return floats ? floats[pixel * 4 + 3] : bytes[pixel * 4 + 3] / 255.0f;
  }

  float3 color(const int64_t pixel) const
  {
    if (floats) {
      const float a = alpha(pixel);
      return a > 0 ? float3(floats + pixel * 4) / a : float3(0);
    }
    float3 linear;
    for (int c = 0; c < 3; c++) {
      linear[c] = srgb_to_linearrgb(bytes[pixel * 4 + c] / 255.0f);
    }
    return linear;
  }

  float scalar(const int64_t pixel, const bool height) const
  {
    if (floats) {
      return floats[pixel * 4];
    }
    const float value = bytes[pixel * 4] / 255.0f;
    return height ? value * 2.0f - 1.0f : value;
  }
};

struct Pass {
  /* Nonzero for an isolated group, including this opening record. */
  int64_t group_size;
  Plane source;
  Plane mask;
  float opacity;
  float3 value;
  int flags;
  int blend;
  bool inverted_mask;
  bool disabled;
  bool independent;
};

static const PaintStackItem *child(const MaterialPaintData &stack,
                                   const PaintStackItem &parent,
                                   ePaintStackItemKind kind,
                                   StringRef role = {})
{
  for (const PaintStackItem &entry : stack.items) {
    if (entry.kind == kind && STREQ(entry.parent_uid, parent.uid) &&
        (role.is_empty() || role == entry.role))
    {
      return &entry;
    }
  }
  return nullptr;
}

static bool load_plane(ImagePool *pool, Image &image, int tile, int size, Plane &plane)
{
  const ImageTile *requested = BKE_image_get_tile(&image, tile);
  if (!requested || requested->tile_number != tile) {
    return false;
  }
  ImageUser user{};
  BKE_imageuser_default(&user);
  user.tile = tile;
  const ImBuf *buf = BKE_image_pool_acquire_ibuf(&image, &user, pool);
  if (!buf || buf->x != size || buf->y != size || buf->channels != 4) {
    return false;
  }
  plane = {buf->float_data(), buf->byte_data()};
  return !plane.empty();
}

static float3 blend(const int mode, const float3 base, const float3 value)
{
  switch (mode) {
    case 1:
      return base * value;
    case 2:
      return 1.0f - (1.0f - base) * (1.0f - value);
    case 3: {
      float3 result;
      for (int i = 0; i < 3; i++) {
        result[i] = base[i] < 0.5f ? 2 * base[i] * value[i] :
                                      1 - 2 * (1 - base[i]) * (1 - value[i]);
      }
      return result;
    }
    case 4:
      return base + value;
    case 5:
      return base - value;
    default:
      return value;
  }
}

static float4 composite_pixel(const Span<Pass> passes,
                              const int64_t pixel,
                              const bool color,
                              const bool height)
{
  float3 rgb(0.0f);
  float alpha = 0;
  float previous = 1;
  for (int64_t index = 0; index < passes.size(); index++) {
    const Pass &pass = passes[index];
    float weight = pass.opacity;
    if (!pass.group_size && !(pass.flags & Fill)) {
      weight *= pass.source.alpha(pixel);
    }
    if (!pass.mask.empty()) {
      const float mask = pass.mask.alpha(pixel);
      weight *= pass.inverted_mask ? 1 - mask : mask;
    }
    if (pass.flags & Clip) {
      weight *= previous;
    }
    if (pass.group_size) {
      const Span<Pass> members = passes.slice(index + 1, pass.group_size - 1);
      const float4 group = composite_pixel(members, pixel, color, height);
      previous = group.w * weight;
      rgb = rgb * (1 - previous) + group.xyz() * weight;
      alpha += (1 - alpha) * previous;
      index += pass.group_size - 1;
      continue;
    }
    previous = std::clamp(weight, 0.0f, 1.0f);
    if (pass.disabled || previous == 0) {
      continue;
    }
    float3 value = pass.value;
    if (!(pass.flags & Fill)) {
      if (color && (pass.flags & PaintRGB)) {
        value = pass.source.color(pixel);
      }
      else if (pass.independent) {
        value = float3(pass.source.scalar(pixel, height));
      }
    }
    if (pass.blend && alpha > 0) {
      value = value * (1 - alpha) + blend(pass.blend, rgb / alpha, value) * alpha;
    }
    rgb = rgb * (1 - previous) + value * previous;
    alpha += (1 - alpha) * previous;
  }
  return float4(rgb, alpha);
}

const char *evaluate(const MaterialPaintData &stack,
                     const StringRef role,
                     const int tile,
                     const int block,
                     const MutableSpan<float4> output,
                     const float normal_strength)
{
  if (const char *error = validate(stack)) {
    return error;
  }
  const int size = stack.resolution;
  if (size <= 0 || size > 32768 || output.size() != int64_t(size) * size || block < 1 ||
      block > size)
  {
    return "Invalid evaluation dimensions";
  }
  if (role == "normal" || role == "normal_dx") {
    if (size < 2) {
      return "Height derivatives require at least two samples";
    }
    if (const char *error = evaluate(stack, "height", tile, block, output)) {
      return error;
    }
    /* Complete the height pass before sampling neighbors across block edges. */
    Array<float> heights(output.size());
    for (const int64_t i : output.index_range()) {
      heights[i] = output[i].x;
    }
    const float sign = role == "normal_dx" ? 1.0f : -1.0f;
    threading::parallel_for(IndexRange(size), 8, [&](const IndexRange rows) {
      for (const int64_t y : rows) {
        for (int x = 0; x < size; x++) {
          const int64_t i = y * size + x;
          const float dx = x == 0 ? heights[i + 1] - heights[i] :
                           x == size - 1 ? heights[i] - heights[i - 1] :
                                           (heights[i + 1] - heights[i - 1]) * 0.5f;
          const float dy = y == 0 ? heights[i + size] - heights[i] :
                           y == size - 1 ? heights[i] - heights[i - size] :
                                           (heights[i + size] - heights[i - size]) * 0.5f;
          const float3 n = math::normalize(float3(-dx * normal_strength, sign * dy * normal_strength, 1));
          output[i] = float4(n * 0.5f + 0.5f, 1);
        }
      }
    });
    return nullptr;
  }
  const bool color = role == "color";
  const bool height = role == "height";
  if (!color && !height && role != "roughness" && role != "metallic") {
    return "Unsupported channel";
  }
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  Vector<Pass> passes;
  for (const PaintStackItem &item : stack.items) {
    if (ELEM(item.kind, PAINT_STACK_EFFECT, PAINT_STACK_REFERENCE)) {
      return "Unsupported paint operation";
    }
  }
  const auto compile = [&](auto &self, const char *parent, float opacity, int depth) -> const char * {
    if (depth > 32) {
      return "Paint groups nested too deeply";
    }
    for (const PaintStackItem &layer : stack.items) {
      if (!ELEM(layer.kind, PAINT_STACK_LAYER, PAINT_STACK_GROUP) ||
          !STREQ(layer.parent_uid, parent))
      {
        continue;
      }
      Pass pass{};
      pass.flags = layer.flags;
      pass.opacity = layer.flags & Hidden ? 0 : layer.opacity * opacity;
      const PaintStackItem *mask = child(stack, layer, PAINT_STACK_MASK);
      if (mask && !(mask->flags & Hidden)) {
        pass.inverted_mask = mask->flags & Invert;
        if (!load_plane(pool.get(), *mask->image, tile, size, pass.mask)) {
          return "Unavailable layer mask or tile";
        }
      }
      if (layer.kind == PAINT_STACK_GROUP) {
        const bool isolated = STREQ(layer.role, "isolated") || !pass.mask.empty();
        const int64_t index = passes.size();
        if (isolated) {
          passes.append(pass);
        }
        if (const char *error = self(self, layer.uid, isolated ? 1.0f : pass.opacity, depth + 1)) {
          return error;
        }
        if (isolated) {
          passes[index].group_size = passes.size() - index;
        }
        continue;
      }
      const PaintStackItem *channel = child(stack, layer, PAINT_STACK_CHANNEL, role);
      if (!channel) {
        continue;
      }
      pass.disabled = channel->flags & Locked;
      pass.value = float3(channel->value);
      pass.blend = channel->blend;
      if (!(layer.flags & Fill)) {
        const PaintStackItem *target = child(stack, *channel, PAINT_STACK_TARGET);
        pass.independent = target && !color;
        if (!target) {
          const PaintStackItem *base = child(stack, layer, PAINT_STACK_CHANNEL, "color");
          target = base ? child(stack, *base, PAINT_STACK_TARGET) : nullptr;
        }
        if (!target || !load_plane(pool.get(), *target->image, tile, size, pass.source)) {
          return "Unavailable channel source or tile";
        }
      }
      passes.append(pass);
    }
    return nullptr;
  };
  if (const char *error = compile(compile, "", 1.0f, 0)) {
    return error;
  }

  const int side = (size + block - 1) / block;
  threading::parallel_for(IndexRange(int64_t(side) * side), 1, [&](const IndexRange tiles) {
    for (const int64_t index : tiles) {
      const int x0 = (index % side) * block;
      const int y0 = (index / side) * block;
      for (int y = y0; y < std::min(y0 + block, size); y++) {
        for (int x = x0; x < std::min(x0 + block, size); x++) {
          const int64_t pixel = int64_t(y) * size + x;
          output[pixel] = composite_pixel(passes, pixel, color, height);
        }
      }
    }
  });
  return nullptr;
}

}  // namespace blender::bke::material_paint
