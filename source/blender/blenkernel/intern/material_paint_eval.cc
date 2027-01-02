/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Deterministic reference compositor for native paint canvases. */

#include <atomic>
#include <bit>

#include "BKE_global.hh"
#include "BKE_idprop.hh"
#include "BKE_image.hh"
#include "BKE_library.hh"
#include "BKE_main.hh"
#include "BKE_material_fields.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_node.hh"
#include "BKE_node_runtime.hh"

#include "BLI_array.hh"
#include "BLI_listbase.hh"
#include "BLI_map.hh"
#include "BLI_math_color_c.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_vector.hh"
#include "BLI_set.hh"
#include "BLI_string.hh"
#include "BLI_task.hh"
#include "BLI_threads.hh"
#include "BLI_uuid.hh"
#include "BLI_vector.hh"

#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_query.hh"

#include "DNA_image_types.h"
#include "DNA_node_types.h"

#include "GPU_capabilities.hh"
#include "GPU_compute.hh"
#include "GPU_context.hh"
#include "GPU_context_cache.hh"
#include "GPU_shader.hh"
#include "GPU_state.hh"
#include "GPU_storage_buffer.hh"

#include "IMB_colormanagement.hh"
#include "IMB_imbuf_types.hh"
#include "IMB_partial_update.hh"

#include "material_paint_filter.hh"
#include "material_paint_generator.hh"
#include "material_paint_pattern.hh"
#include "material_paint_style.hh"
#include "material_paint_noise.hh"

namespace blender::bke::material_paint {

bool color_channel(StringRef role)
{
  if (role.startswith("shader.")) {
    role = role.drop_prefix(7);
  }
  return ELEM(role, "color", "emission", "specular_tint", "coat_tint", "sheen_tint");
}

bool vector_channel(const StringRef role)
{
  return ELEM(role, "tangent", "tangent_normal", "coat_normal", "subsurface_radius");
}

const char *output_roles(const MaterialPaintData &stack, Vector<const char *> &roles)
{
  Set<StringRef> seen;
  for (const char *name : {"color", "roughness", "metallic", "height"}) {
    roles.append(name);
    seen.add(name);
  }
  for (const PaintStackItem &item : stack.items) {
    if (item.kind != PAINT_STACK_CHANNEL || !seen.add(item.role)) {
      continue;
    }
    const StringRef role(item.role);
    /* Roles are also portable file stems. Keep derived normals separate. */
    if (ELEM(role, "normal", "normal_dx") || role.is_empty() ||
        !std::all_of(role.begin(), role.end(), [](const char c) {
          return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_';
        }))
    {
      return "Use lowercase letters, digits and underscores for custom channels and reserve normal and normal_dx";
    }
    roles.append(item.role);
  }
  return nullptr;
}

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

  float3 data_rgb(const int64_t pixel) const
  {
    return floats ? float3(floats + pixel * 4) : float3(bytes + pixel * 4) / 255.0f;
  }

  float3 color(const int64_t pixel) const
  {
    if (floats) {
      const float a = alpha(pixel);
      return a > 0 ? float3(floats + pixel * 4) / a : float3(0);
    }
    float4 linear;
    srgb_to_linearrgb_uchar4(linear, bytes + pixel * 4);
    return linear.xyz();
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

enum class Motif { None, Stripes, Dots, Checker, Weave, Baked, Surface };

static Motif motif_kind(const StringRef role)
{
  if (pattern::kind(role) != pattern::Kind::None) {
    return Motif::Surface;
  }
  if (role == "BAKED_PATTERN") {
    return Motif::Baked;
  }
  if (role == "STRIPES") {
    return Motif::Stripes;
  }
  if (role == "DOTS") {
    return Motif::Dots;
  }
  if (role == "CHECKER") {
    return Motif::Checker;
  }
  return role == "WEAVE" ? Motif::Weave : Motif::None;
}

bool channel_pattern(const StringRef role)
{
  return motif_kind(role) != Motif::None;
}

struct ImageSignal {
  Plane plane;
  int width, height;
  bool srgb;
  float3 luminance;

  float sample(float2 uv) const;
};

struct Pattern {
  ImageSignal image;
  Motif kind;
  Plane baked, coords, normals, flow, controls;
  int mapping;
  pattern::Kind surface;
  float seed, spacing, angle;
  int size;
  int tile;
  float frequency;
  float strength;
  float3 low;
  bool invert;
  bool as_mask;

  float sample(const int64_t pixel) const
  {
    if (kind == Motif::Baked) {
      const float signal = baked.alpha(pixel);
      return invert ? 1 - strength * signal : (1 - strength) + strength * signal;
    }
    const float u = (tile - 1001) % 10 + (float(pixel % size) + 0.5f) / size;
    const float v = (tile - 1001) / 10 + (float(pixel / size) + 0.5f) / size;
    if (kind == Motif::Surface) {
      const float3 p = mapping ? coords.data_rgb(pixel) : float3(u, v, 0);
      const float3 direction = flow.empty() ? float3(0) : flow.data_rgb(pixel);
      const float3 control = controls.empty() ? float3(0) : controls.data_rgb(pixel);
      const auto evaluate = [&](const float3 position) {
        if (surface == pattern::Kind::Image) {
          return image.sample(position.xy() / spacing);
        }
        return pattern::sample(surface, position / spacing, seed, angle, direction, control.x, control.y);
      };
      float signal = 0;
      if (!mapping || coords.alpha(pixel) > 0) {
        if (mapping == 3) {
          const float3 n = math::normalize(normals.data_rgb(pixel));
          signal = n.x * n.x * evaluate(float3(p.y, p.z, 0)) +
                   n.y * n.y * evaluate(float3(p.x, p.z, 0)) +
                   n.z * n.z * evaluate(float3(p.x, p.y, 0));
        }
        else {
          signal = evaluate(p);
        }
      }
      return invert ? 1 - strength * signal : (1 - strength) + strength * signal;
    }
    using material_fields::Periodic;
    const Periodic shape = kind == Motif::Dots ? Periodic::Dots :
                           kind == Motif::Checker ? Periodic::Checker :
                           kind == Motif::Weave ? Periodic::Weave : Periodic::Stripes;
    const float signal = material_fields::periodic(shape, float2(u, v), frequency);
    return invert ? 1 - strength * signal : (1 - strength) + strength * signal;
  }
};

using MaskField = std::shared_ptr<Array<float>>;

static bool is_anchor(const PaintStackItem &item)
{
  return item.kind == PAINT_STACK_REFERENCE &&
         (STREQ(item.role, "coverage") || StringRef(item.role).startswith("anchor."));
}

static bool is_image_mask(const PaintStackItem &item)
{
  return is_baked_generator(item) ||
         (item.kind == PAINT_STACK_EFFECT &&
          ELEM(StringRef(item.role), "MASK.PAINT", "MASK.GRAPH", "MASK.SOURCE", "MASK.MAP", "MASK.LEVEL_MAP"));
}

static float combine_mask(const int operation, const float previous, const float value)
{
  switch (operation) {
    case 0:
      return previous * value;
    case 2:
      return std::min(previous + value, 1.0f);
    case 3:
      return std::max(previous - value, 0.0f);
    case 4:
      return std::max(previous, value);
    default:
      return value;
  }
}

struct Pass {
  /* Nonzero for an isolated group, including this opening record. */
  int64_t group_size;
  Pattern pattern;
  Pattern coverage;
  std::shared_ptr<Array<float4>> styled;
  int style_stride, source_width;

  const float4 &style_pixel(const int64_t pixel) const
  {
    if (style_stride == 1) {
      return (*styled)[pixel];
    }
    const int width = (source_width + style_stride - 1) / style_stride;
    return (*styled)[pixel / source_width / style_stride * width + (pixel % source_width) / style_stride];
  }

  Plane local_mask, pigment_image;
  float amount;
  bool inverse;
  MaskField effects;
  MaskField canvas_clip;
  float canvas_scale = 1;
  std::shared_ptr<Array<float3>> filtered;
  Plane source;
  Plane mask;
  float opacity;
  float3 value;
  int flags;
  int blend;
  bool inverted_mask;
  bool disabled;
  bool raster, raster_coverage, output_normal;
  bool independent;
  bool associated;
  bool vector;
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

static float3 pigment(const Pass &pass, const int64_t pixel, const bool color, const bool height)
{
  if (pass.raster) {
    const float3 rgb = pass.source.data_rgb(pixel);
    return color || pass.vector ? rgb : float3(rgb.x);
  }
  if (pass.styled) {
    return pass.style_pixel(pixel).xyz();
  }
  float3 value = pass.pigment_image.empty() ? pass.value : pass.pigment_image.data_rgb(pixel);
  if (!(pass.flags & Fill)) {
    if (color && ((pass.flags & PaintRGB) || pass.independent)) {
      value = pass.source.color(pixel);
    }
    else if (pass.vector && pass.independent) {
      const Plane &src = pass.source;
      value = src.floats ? float3(src.floats + pixel * 4) :
                          float3(src.bytes[pixel * 4], src.bytes[pixel * 4 + 1],
                                 src.bytes[pixel * 4 + 2]) / 255.0f;
    }
    else if (pass.independent) {
      value = float3(pass.source.scalar(pixel, height));
    }
    if (pass.associated && pass.source.floats && !color) {
      const float alpha = pass.source.alpha(pixel);
      value = alpha > 0 ? value / alpha : float3(0);
    }
  }
  if (pass.pattern.kind != Motif::None && !pass.pattern.as_mask) {
    value = pass.pattern.low + pass.pattern.sample(pixel) * (value - pass.pattern.low);
  }
  return value * pass.canvas_scale;
}

static float4 composite_pixel(const Span<Pass> passes,
                              const int64_t pixel,
                              const bool color,
                              const bool height,
                              float previous = 1.0f,
                              const bool tangent = false,
                              const bool opaque_base = false)
{
  float3 rgb = opaque_base ? float3(.5f, .5f, 1) : float3(0);
  float alpha = opaque_base ? 1 : 0;
  const auto normalize_tangent = [&]() {
    const float3 axis = math::normalize(rgb * 2 - alpha);
    rgb = (math::is_zero(axis) ? float3(0, 0, 1) : axis) * (.5f * alpha) + .5f * alpha;
  };
  for (int64_t index = 0; index < passes.size(); index++) {
    const Pass &pass = passes[index];
    float weight = pass.opacity;
    if (pass.styled && (pass.flags & Fill)) {
      weight *= pass.style_pixel(pixel).w;
    }
    else if (!pass.local_mask.empty()) {
      weight *= pass.local_mask.alpha(pixel);
    }
    else if (!pass.group_size && !(pass.flags & Fill)) {
      weight *= pass.source.alpha(pixel);
    }
    if (!pass.mask.empty()) {
      const float mask = pass.mask.alpha(pixel);
      weight *= pass.inverted_mask ? 1 - mask : mask;
    }
    if (pass.effects) {
      weight *= (*pass.effects)[pixel];
    }
    if (pass.canvas_clip) {
      weight *= (*pass.canvas_clip)[pixel];
    }
    else if (pass.flags & Clip) {
      weight *= previous;
    }
    if (pass.group_size) {
      const Span<Pass> members = passes.slice(index + 1, pass.group_size - 1);
      const float4 group = composite_pixel(members, pixel, color, height, 1, tangent);
      previous = group.w * weight;
      rgb = rgb * (1 - previous) + group.xyz() * weight;
      alpha += (1 - alpha) * previous;
      if (tangent) {
        normalize_tangent();
      }
      index += pass.group_size - 1;
      continue;
    }
    previous = std::clamp(weight, 0.0f, 1.0f);
    weight = previous;
    if (pass.raster || !pass.local_mask.empty()) {
      /* Clipping follows the raw shape even on a locked or inverted channel. */
      const float signal = pass.coverage.sample(pixel);
      previous *= signal;
      weight *= pass.raster_coverage ? signal : pass.raster ? pass.source.alpha(pixel) :
                              pass.amount * (pass.inverse ? 1 - signal : signal);
    }
    if (pass.disabled || weight == 0) {
      continue;
    }
    float3 value = pass.filtered ? (*pass.filtered)[pixel] : pigment(pass, pixel, color, height);
    if (pass.pattern.kind != Motif::None && pass.pattern.as_mask) {
      weight *= pass.pattern.sample(pixel);
    }
    if (pass.blend && alpha > 0) {
      value = value * (1 - alpha) + material_fields::blend(pass.blend, rgb / alpha, value) * alpha;
    }
    rgb = rgb * (1 - weight) + value * weight;
    alpha += (1 - alpha) * weight;
    if (tangent || pass.output_normal) {
      normalize_tangent();
    }
  }
  return float4(rgb, alpha);
}

static float3 adjusted(const float3 value, const StringRef role, const PaintStackItem &effect)
{
  if (role == "color") {
    const float luminance = math::dot(value, float3(0.2126f, 0.7152f, 0.0722f));
    return math::max(float3(0), luminance + effect.value[1] * (value - luminance)) *
           std::exp2(effect.value[0]);
  }
  if (role == "roughness") {
    return float3(std::clamp(value.x + effect.value[2], 0.0f, 1.0f));
  }
  return value;
}

struct UVFill {
  Plane plane;
  int width, height, address;
  bool srgb;
  float2 offset, tiling;
  float c, s;

  int index(const int64_t i, const int size) const
  {
    if (address == 2) {
      return int(std::clamp<int64_t>(i, 0, size - 1));
    }
    const int64_t period = address == 1 ? 2LL * size : size;
    const int64_t j = ((i % period) + period) % period;
    return int(j < size ? j : period - j - 1);
  }

  float2 transform(const float2 uv) const
  {
    const float2 p = uv - offset - 0.5f;
    const float2 rotated(p.x * c + p.y * s, p.y * c - p.x * s);
    return rotated * tiling + 0.5f;
  }

  /* Test the inclusive bilinear footprint against a half-open changed interval.
   * Check both halves of a mirrored period, including repeated negative UVs. */
  bool overlaps(float lo, float hi, int size, int begin, int end) const
  {
    const double first = std::floor(double(lo) * size - 0.5);
    const double last = std::floor(double(hi) * size - 0.5) + 1;
    if (address == 2) {
      return (begin == 0 || last >= begin) && (end == size || first < end);
    }
    const double period = address == 1 ? 2.0 * size : size;
    const auto intersects = [&](const double a, const double b) {
      const double shift = std::floor((last - a) / period) * period;
      return first < b + shift;
    };
    return intersects(begin, end) || (address == 1 && intersects(period - end, period - begin));
  }

  bool affected(const rcti &block, const int size, const Span<rcti> regions) const
  {
    float2 lo(FLT_MAX), hi(-FLT_MAX);
    for (const int y : {block.ymin, block.ymax - 1}) {
      for (const int x : {block.xmin, block.xmax - 1}) {
        const float2 p = transform((float2(x, y) + 0.5f) / float(size));
        lo = math::min(lo, p);
        hi = math::max(hi, p);
      }
    }
    for (const rcti &rect : regions) {
      if (overlaps(lo.x, hi.x, width, rect.xmin, rect.xmax) &&
          overlaps(lo.y, hi.y, height, rect.ymin, rect.ymax))
      {
        return true;
      }
    }
    return false;
  }

  float3 sample(const float2 uv) const
  {
    const float2 coord = transform(uv);
    if (!(std::abs(coord.x) < 1e9f && std::abs(coord.y) < 1e9f)) {
      return float3(NAN);
    }
    const double x = double(coord.x) * width - 0.5;
    const double y = double(coord.y) * height - 0.5;
    const int64_t ix = int64_t(std::floor(x)), iy = int64_t(std::floor(y));
    const float fx = float(x - ix), fy = float(y - iy);
    const int x0 = index(ix, width), x1 = index(ix + 1, width);
    const auto row = [&](const int64_t j) {
      const int64_t start = int64_t(index(j, height)) * width;
      const auto pixel = [&](const int col) {
        return srgb ? plane.color(start + col) : plane.data_rgb(start + col);
      };
      return (1 - fx) * pixel(x0) + fx * pixel(x1);
    };
    return (1 - fy) * row(iy) + fy * row(iy + 1);
  }
};

float ImageSignal::sample(const float2 uv) const
{
  const UVFill texture{plane, width, height, 0, srgb, float2(0), float2(1), 1, 0};
  return std::clamp(math::dot(texture.sample(uv), luminance), 0.0f, 1.0f);
}

/* Resolve earlier layers independently of the output being composited. Cache each
 * signal once per compilation. A snapshot owns the finished fields and never holds
 * references to the original material or its images. */
struct EffectCompiler {
  const MaterialPaintData &stack;
  int tile;
  ImagePool *pool;
  int64_t &remaining;
  Map<std::pair<StringRef, StringRef>, MaskField> signals;
  Map<StringRef, MaskField> masks;
  int depth = 0;
  int style_stride = 1;
  const PaintStackItem *stop_before = nullptr;

  MaskField allocate()
  {
    const int64_t count = int64_t(stack.resolution) * stack.resolution;
    if (remaining < count * int64_t(sizeof(float))) {
      return nullptr;
    }
    remaining -= count * int64_t(sizeof(float));
    return std::make_shared<Array<float>>(count);
  }

  /* A painted output uses its own alpha. Constants and texture fills share the
   * layer shape and intentionally ignore the texture's alpha. */
  const char *material_output(const PaintStackItem &layer,
                              const PaintStackItem &channel,
                              const PaintStackItem &binding,
                              const bool shader,
                              Pass &pass)
  {
    if (const auto *canvas = child(stack, channel, PAINT_STACK_TARGET)) {
      if (shader) {
        if (const auto *baked = child(stack, binding, PAINT_STACK_TARGET, "SHADER_BAKE")) {
          canvas = baked;
        }
      }
      if (child(stack, binding, PAINT_STACK_TARGET, "OUTPUT_IMAGE")) {
        return "Choose either a painted output or a texture fill";
      }
      const StringRef role(channel.role);
      pass.flags &= ~(Fill | PaintRGB | Clip);
      pass.opacity *= channel.opacity;
      pass.disabled = channel.flags & Locked;
      pass.independent = true;
      pass.vector = vector_channel(role);
      pass.output_normal = role == "tangent_normal";
      pass.canvas_scale = channel.value[3];
      if (!(std::isfinite(pass.canvas_scale) && pass.canvas_scale >= 0) ||
          !load_plane(pool, *canvas->image, tile, stack.resolution, pass.source)) {
        return "Invalid material canvas scale or unavailable pixels";
      }
      if (layer.flags & Clip) {
        /* The layer immediately below can have no output for this role. */
        for (const PaintStackItem *prior = layer.prev; prior; prior = prior->prev) {
          if (prior->kind == PAINT_STACK_LAYER) {
            if (const char *error = signal(*prior, "coverage", pass.canvas_clip)) {
              return error;
            }
            break;
          }
        }
      }
      return mask(layer, pass.effects);
    }
    pass = {};
    pass.flags = Fill;
    pass.opacity = channel.opacity;
    pass.disabled = channel.flags & Locked;
    const StringRef role(channel.role);
    pass.output_normal = role == "tangent_normal";
    const bool scalar = !vector_channel(role) && !color_channel(role);
    pass.value = scalar ? float3(channel.value[0]) : float3(channel.value);
    if (pass.disabled || !pass.opacity) {
      return nullptr;
    }
    if (const char *error = signal(layer, "coverage", pass.effects)) {
      return error;
    }
    const auto *image = child(stack, binding, PAINT_STACK_TARGET, "OUTPUT_IMAGE");
    if (!image) {
      if ((channel.flags & SignedNormal) && ELEM(role, "tangent_normal", "coat_normal")) {
        if (pass.output_normal) {
          const float length = math::length(pass.value);
          if (!(std::isfinite(length) && length >= 1e-8f)) {
            return "Tangent normals need a nonzero direction";
          }
          pass.value /= length;
        }
        pass.value = pass.value * .5f + .5f;
      }
      if (role == "emission") {
        if (!(std::isfinite(channel.value[3]) && channel.value[3] >= 0)) {
          return "Invalid emission strength";
        }
        pass.value *= channel.value[3];
      }
      return nullptr;
    }
    ImageUser user{};
    BKE_imageuser_default(&user);
    user.tile = image->image->source == IMA_SRC_TILED ? tile : 1001;
    const ImageTile *requested = BKE_image_get_tile(image->image, user.tile);
    if (!requested || requested->tile_number != user.tile) {
      return "Missing material output texture tile";
    }
    const ImBuf *buf = BKE_image_pool_acquire_ibuf(image->image, &user, pool);
    if (!buf || buf->x < 1 || buf->y < 1 || buf->channels != 4 ||
        !(buf->float_data() || buf->byte_data())) {
      return "Missing material output texture or tile";
    }
    const int size = stack.resolution;
    const int64_t count = int64_t(size) * size;
    remaining -= count * int64_t(sizeof(float3));
    if (remaining < 0) {
      return "Material output exceeds the memory budget";
    }
    const UVFill field{{buf->float_data(), buf->byte_data()}, buf->x, buf->y,
                       2, false, float2(0), float2(1), 1, 0};
    const bool srgb = color_channel(role) && !buf->float_data() &&
                      STREQ(image->image->colorspace_settings.name, "sRGB");
    pass.filtered = std::make_shared<Array<float3>>(count);
    threading::parallel_for(IndexRange(count), 2048, [&](IndexRange range) {
      for (const int64_t i : range) {
        float3 rgb = field.sample((float2(i % size, i / size) + .5f) / float(size));
        if (pass.output_normal) {
          float3 axis = rgb * 2 - 1;
          if (image->flags & Invert) {
            axis.y = -axis.y;
          }
          rgb = math::normalize(axis) * .5f + .5f;
        }
        else if (scalar) {
          rgb = float3(std::clamp(rgb.x, 0.0f, 1.0f));
        }
        else if (srgb) {
          for (int j = 0; j < 3; j++) {
            rgb[j] = srgb_to_linearrgb(std::nearbyint(rgb[j] * 255) / 255);
          }
        }
        (*pass.filtered)[i] = role == "emission" ? rgb * image->value[0] : rgb;
      }
    });
    for (const float3 &rgb : *pass.filtered) {
      if (!(std::isfinite(rgb.x) && std::isfinite(rgb.y) && std::isfinite(rgb.z)) ||
          (pass.output_normal && math::is_zero(rgb - .5f))) {
        return "Invalid material output texture values";
      }
    }
    return nullptr;
  }

  const char *compile(StringRef role, Vector<Pass> &passes, const PaintStackItem *only);

  const char *signal(const PaintStackItem &source, const StringRef role, MaskField &result)
  {
    const std::pair<StringRef, StringRef> key(source.uid, role);
    if (const MaskField *cached = signals.lookup_ptr(key)) {
      result = *cached;
      return nullptr;
    }
    if (depth >= 32) {
      return "Paint reference chain too deep";
    }
    depth++;
    Vector<Pass> single;
    const bool coverage = role == "coverage";
    if (const char *error = compile(coverage ? StringRef("color") : role, single, &source)) {
      return error;
    }
    if (single.size() != 1) {
      return "Missing anchor channel";
    }
    MaskField clip;
    if (source.flags & Clip) {
      for (const PaintStackItem *prior = source.prev; prior; prior = prior->prev) {
        if (prior->kind == PAINT_STACK_LAYER) {
          if (const char *error = signal(*prior, "coverage", clip)) {
            return error;
          }
          break;
        }
      }
    }
    depth--;
    Pass &pass = single.first();
    if (coverage) {
      if (pass.raster) {
        /* A coverage anchor reads the shared signal, independent of channel alpha. */
        pass.raster_coverage = true;
      }
      pass.disabled = false;
      pass.amount = 1;
      pass.inverse = false;
      pass.pattern.kind = Motif::None;
      pass.flags &= ~PaintRGB;
      pass.opacity = source.flags & Hidden ? 0.0f : source.opacity;
    }
    float group_opacity = 1.0f;
    const PaintStackItem *owner = &source;
    while (owner->parent_uid[0]) {
      owner = find(stack, owner->parent_uid);
      group_opacity *= owner->flags & Hidden ? 0 : owner->opacity;
      if (const PaintStackItem *mask = child(stack, *owner, PAINT_STACK_MASK)) {
        if (!(mask->flags & Hidden)) {
          return "Cannot reference a layer inside a group with a painted mask";
        }
      }
    }
    result = allocate();
    if (!result) {
      return "Paint references exceed the memory budget";
    }
    const bool color = color_channel(role);
    threading::parallel_for(result->index_range(), 4096, [&](const IndexRange range) {
      for (const int64_t i : range) {
        const float4 value = composite_pixel(single, i, color, role == "height", clip ? (*clip)[i] : 1);
        const float luma = color ? math::dot(value.xyz(), float3(.2126f, .7152f, .0722f)) : value.x;
        (*result)[i] = group_opacity * (coverage ? value.w : luma);
      }
    });
    signals.add_new(key, result);
    return nullptr;
  }

  /** Coverage of a layer for display, without opacity, groups and the layer that it is clipped to. */
  const char *shown(const PaintStackItem &layer,
                    const int block,
                    const Span<uint8_t> dirty,
                    MutableSpan<float> result)
  {
    Vector<Pass> passes;
    if (const char *error = compile("color", passes, &layer)) {
      return error;
    }
    if (passes.size() != 1) {
      result.fill(0.0f);
      return nullptr;
    }
    Pass &pass = passes.first();
    pass.raster_coverage |= bool(pass.raster);
    pass.disabled = false;
    pass.amount = 1;
    pass.inverse = false;
    pass.pattern.kind = Motif::None;
    pass.flags &= ~PaintRGB;
    pass.opacity = 1;
    const int size = stack.resolution;
    const int side = (size + block - 1) / block;
    threading::parallel_for(dirty.index_range(), 1, [&](const IndexRange range) {
      for (const int64_t i : range) {
        if (!dirty[i]) {
          continue;
        }
        const int x0 = int(i % side) * block, y0 = int(i / side) * block;
        for (int y = y0; y < std::min(y0 + block, size); y++) {
          for (int x = x0; x < std::min(x0 + block, size); x++) {
            const int64_t pixel = int64_t(y) * size + x;
            result[pixel] = composite_pixel(passes, pixel, true, false).w;
          }
        }
      }
    });
    return nullptr;
  }

  /* Square dilation is separable. The field extends across block boundaries, but
   * never wraps to a different UV island on the opposite edge of the tile. */
  const char *outer_band(MaskField &field, const int radius)
  {
    const int size = stack.resolution;
    MaskField horizontal = allocate(), band = allocate();
    if (!horizontal || !band) {
      return "Paint edge buffers exceed the memory budget";
    }
    for (const bool vertical : {false, true}) {
      const Array<float> &src = vertical ? *horizontal : *field;
      Array<float> &dst = vertical ? *band : *horizontal;
      threading::parallel_for(IndexRange(size), 8, [&](const IndexRange rows) {
        for (const int64_t y : rows) {
          for (int x = 0; x < size; x++) {
            const int64_t i = y * size + x;
            const int pos = vertical ? int(y) : x;
            const int step = vertical ? size : 1;
            float highest = src[i];
            for (int d = std::max(-pos, -radius); d <= std::min(size - pos - 1, radius); d++) {
              highest = std::max(highest, src[i + d * step]);
            }
            dst[i] = vertical ? highest - (*field)[i] : highest;
          }
        }
      });
    }
    field = std::move(band);
    return nullptr;
  }

  template<typename Pixel>
  const char *mapped_fill(const PaintStackItem &item, Array<Pixel> &pixels, bool rgb, bool first)
  {
    const PaintStackItem *texture = child(stack, item, PAINT_STACK_TARGET, "UV_TEXTURE");
    if (!texture || texture->image->source == IMA_SRC_TILED || item.blend < 0 || item.blend > 4) {
      return "Missing or invalid UV texture";
    }
    for (const float v : item.value) {
      if (!std::isfinite(v) || std::abs(v) > 10000) {
        return "Invalid UV transform";
      }
    }
    const float angle = texture->value[0], address = texture->value[1];
    if (!std::isfinite(angle) || !(address == 0 || address == 1 || address == 2)) {
      return "Invalid UV rotation or addressing";
    }
    ImageUser user{};
    BKE_imageuser_default(&user);
    const ImBuf *buf = BKE_image_pool_acquire_ibuf(texture->image, &user, pool);
    if (!buf || buf->x < 1 || buf->y < 1 || buf->channels != 4 ||
        !(buf->float_data() || buf->byte_data()))
    {
      return "Missing UV fill pixels";
    }
    UVFill fill{{buf->float_data(), buf->byte_data()},
                      buf->x, buf->y, int(address),
                      !buf->float_data() && STREQ(texture->image->colorspace_settings.name, "sRGB"),
                      float2(item.value + 2), float2(item.value), std::cos(angle), std::sin(angle)};
    const int size = stack.resolution;
    const float mode = texture->value[2];
    if (!(mode == 0 || mode == 1 || mode == 2 || mode == 3)) {
      return "Unknown fill projection";
    }
    const bool alternate = mode == 1, object = mode >= 2, triplanar = mode == 3;
    Plane coords, normals;
    const PaintStackItem *binding = child(stack, item, PAINT_STACK_TARGET, "PROJECTION_COORDS");
    const PaintStackItem *blend = child(stack, item, PAINT_STACK_TARGET, "PROJECTION_NORMALS");
    if (bool(binding) != (mode != 0) || bool(blend) != triplanar ||
        (binding && !load_plane(pool, *binding->image, tile, size, coords)) ||
        (blend && !load_plane(pool, *blend->image, tile, size, normals)))
    {
      return "Missing or inconsistent paint projection maps";
    }
    const float scale = binding ? binding->value[0] : 1;
    const float sharpness = binding ? binding->value[2] : 1;
    if (object && (!(scale >= 1e-5f) || !std::isfinite(scale) ||
                   !std::isfinite(binding->value[1]) || !(sharpness >= 0.1f && sharpness <= 16)))
    {
      return "Invalid projection size, offset or sharpness";
    }
    const float3 offset(item.value[2], item.value[3], binding ? binding->value[1] : 0);
    if (object) {
      fill.offset = float2(-0.5f);
    }
    std::atomic<bool> invalid = false;
    const auto sample = [&](const int64_t i) -> float3 {
      if (!binding) {
        return fill.sample((float2(i % size, i / size) + 0.5f) / float(size));
      }
      if (coords.alpha(i) <= 0) {
        return float3(0);
      }
      const float3 p = coords.data_rgb(i);
      if (alternate) {
        return fill.sample(p.xy());
      }
      const float3 q = (p - offset) / scale;
      if (!triplanar) {
        return fill.sample(q.xy());
      }
      const float3 n = math::abs(normals.data_rgb(i));
      const float3 w = math::pow(n / std::max(math::reduce_max(n), 1e-16f), sharpness);
      return (fill.sample(float2(q.y, q.z)) * w.x + fill.sample(float2(q.x, q.z)) * w.y +
              fill.sample(q.xy()) * w.z) / std::max(math::reduce_add(w), 1e-16f);
    };
    threading::parallel_for(pixels.index_range(), 4096, [&](const IndexRange range) {
      for (const int64_t i : range) {
        const float3 color = sample(i);
        if (!std::isfinite(color.x) || !std::isfinite(color.y) || !std::isfinite(color.z)) {
          invalid = true;
          return;
        }
        const float gray = math::dot(color, float3(0.2126f, 0.7152f, 0.0722f));
        Pixel value;
        if constexpr (std::is_same_v<Pixel, float>) {
          value = first ? gray : combine_mask(item.blend, pixels[i], gray);
        }
        else {
          value = rgb ? color : float3(gray);
        }
        pixels[i] += item.opacity * (value - pixels[i]);
      }
    });
    return invalid ? "Invalid projected texture coordinate or pixel" : nullptr;
  }

  const char *channel_filters(const PaintStackItem &layer, const StringRef role, Pass &pass)
  {
    const std::string prefix = std::string(role) + ".";
    const bool color = color_channel(role);
    const bool height = role == "height";
    for (const PaintStackItem &item : stack.items) {
      if (filter::kind(item) == filter::Kind::None || !STREQ(item.parent_uid, layer.uid) ||
          item.flags & Hidden || !item.opacity || !StringRef(item.role).startswith(prefix))
      {
        continue;
      }
      if (!pass.filtered) {
        const int64_t count = int64_t(stack.resolution) * stack.resolution;
        remaining -= count * int64_t(sizeof(float3));
        if (remaining < 0) {
          return "Paint channels exceed the memory budget";
        }
        pass.filtered = std::make_shared<Array<float3>>(count);
        threading::parallel_for(IndexRange(count), 4096, [&](const IndexRange range) {
          for (const int64_t i : range) {
            (*pass.filtered)[i] = pigment(pass, i, color, height);
          }
        });
      }
      if (filter::kind(item) == filter::Kind::UVFill) {
        if (const char *error = mapped_fill(item, *pass.filtered, color, false)) {
          return error;
        }
        continue;
      }
      if (const char *error = filter::apply(
              stack, item, *pass.filtered, stack.resolution, color, height, remaining))
      {
        return error;
      }
    }
    return nullptr;
  }

  const char *mask_filter(const PaintStackItem &item, MaskField &result)
  {
    const bool first = !result;
    if (first) {
      result = allocate();
      if (!result) {
        return "Paint mask exceeds the memory budget";
      }
      result->fill(1);
    }
    if (filter::kind(item) == filter::Kind::UVFill) {
      return mapped_fill(item, *result, false, first);
    }
    if (filter::kind(item) == filter::Kind::Fill) {
      if (!std::isfinite(item.value[0]) || item.blend < 0 || item.blend > 4) {
        return "Invalid mask fill";
      }
      for (float &previous : *result) {
        const float value = first ? item.value[0] : combine_mask(item.blend, previous, item.value[0]);
        previous += item.opacity * (value - previous);
      }
      return nullptr;
    }
    return filter::apply(stack, item, *result, stack.resolution, false, false, remaining);
  }

  /* Legacy noise samples use double precision for lattice coordinates.
   * Keep the low part only while it rounds back to the editable frequency. */
  static double noise_frequency(const PaintStackItem &settings)
  {
    const double full = double(settings.value[0]) + settings.value[3];
    return float(full) == settings.value[0] ? full : settings.value[0];
  }

  struct MaskMaps {
    Plane primary;
    Plane position;
    Plane ao;
    double3 axis = double3(0);
    float3 along = float3(0);
    float3 across = float3(0);

    float streaks(const int64_t i, const float frequency, const float seed) const
    {
      const float3 p = (position.empty() ? primary : position).data_rgb(i);
      const float x = math::dot(p, across);
      const float y = math::dot(p, along);
      const float phase = x * frequency * float(M_PI) * 2 + seed;
      return 0.5f + 0.19f * std::sin(phase + std::sin(y * 4)) +
             0.2f * std::sin(phase * 2.37f) + 0.09f * std::cos(phase * 4.14f + 3 * y);
    }

    float elevation(const int64_t i) const
    {
      const Plane &map = position.empty() ? primary : position;
      return float(0.5 + math::dot(double3(map.data_rgb(i) - 0.5f), axis));
    }

    float coverage(const int64_t i) const
    {
      float valid = primary.alpha(i);
      if (!position.empty()) {
        valid = std::min(valid, position.alpha(i));
      }
      if (!ao.empty()) {
        valid = std::min(valid, ao.alpha(i));
      }
      return valid;
    }
  };

  const char *procedural_mask(const PaintStackItem &item, MaskField &field, const MaskMaps &maps)
  {
    using generator::Kind;
    const PaintStackItem *settings = child(stack, item, PAINT_STACK_EFFECT, "UV_SETTINGS");
    if (!settings || tile < 1001) {
      return "Missing procedural mask settings or tile";
    }
    const double frequency = noise_frequency(*settings);
    const float seed_value = settings->value[1];
    const double angle = settings->value[2];
    if (!std::isfinite(frequency) || frequency <= 0 || frequency > 4096 ||
        !std::isfinite(seed_value) || seed_value < 0 || seed_value > 16777215 ||
        std::floor(seed_value) != seed_value || !std::isfinite(angle))
    {
      return "Invalid procedural mask frequency, seed or rotation";
    }
    /* Mapped generators consume and replace their own decoded field in place. */
    if (!field) {
      field = allocate();
    }
    if (!field) {
      return "Procedural mask exceeds the memory budget";
    }
    const int size = stack.resolution;
    const uint32_t seed = uint32_t(seed_value);
    const Kind kind = generator::kind(item);
    std::optional<MaskNoise> first, second;
    if (ELEM(kind, Kind::Chips, Kind::Expose, Kind::Oxide)) {
      const bool oxide = kind == Kind::Oxide;
      first.emplace(size, tile, frequency * (oxide ? 0.43 : 1.0), seed);
      second.emplace(
          size, tile, frequency * (oxide ? 2.5 : 4.0), (seed + (oxide ? 37 : 13)) % 16777216);
    }
    else if (generator::accumulation(kind) && kind != Kind::Runoff) {
      first.emplace(size, tile, frequency * 1.7, seed);
      if (generator::needs_bounds(kind)) {
        second.emplace(size, tile, frequency * 0.38, (seed + 51) % 16777216);
      }
    }
    else if (kind == Kind::Highlight) {
      first.emplace(size, tile, frequency, seed);
    }
    else if (kind == Kind::Skin || kind == Kind::Pores) {
      const bool skin = kind == Kind::Skin;
      first.emplace(size, tile, frequency * (skin ? 0.25 : 1.7), seed);
      second.emplace(
          size, tile, frequency * (skin ? 4.0 : 1.8), skin ? seed : (seed + 41) % 16777216);
    }
    else if (ELEM(kind, Kind::Noise, Kind::Veins, Kind::Wood)) {
      const double scale = kind == Kind::Noise ? 1.0 : kind == Kind::Veins ? 0.29 : 0.23;
      first.emplace(size, tile, frequency * scale, seed);
    }
    const double c = std::cos(angle), s = std::sin(angle);
    const auto fract = [](const double x) { return x - std::floor(x); };
    const auto square = [](const double x) { return x * x; };
    const auto sample = [&](const int64_t i) -> float {
      if (kind == Kind::Streaks) {
        return maps.streaks(i, float(frequency), seed_value);
      }
      if (generator::accumulation(kind)) {
        const float up = (*field)[i];
        const float occlusion = maps.ao.empty() ? 0.0f : 1.0f - maps.ao.scalar(i, false);
        if (kind == Kind::Runoff) {
          const float wall = 1 - std::abs(2 * up - 1);
          return maps.streaks(i, float(frequency), seed_value) * (0.42f + wall * 0.58f) +
                 occlusion * 0.18f;
        }
        const float fine = 0.5f + (*first)[i];
        if (kind == Kind::Dust) {
          return up * 0.73f + occlusion * 0.23f + fine * 0.27f;
        }
        if (kind == Kind::Snow) {
          return up + (fine - 0.5f) * 0.24f + occlusion * 0.08f;
        }
        const float broad = 0.5f + (*second)[i];
        const float low = 1 - maps.elevation(i);
        if (kind == Kind::Mud) {
          return low * 0.76f + 0.32f * (broad - 0.5f) + 0.21f * fine + 0.16f * occlusion;
        }
        return 0.23f * low + 0.22f * up + 0.34f * broad + 0.18f * fine + 0.23f * occlusion;
      }
      if (kind == Kind::Highlight) {
        const float band = std::nearbyint((*field)[i] * 5) / 5;
        return band + 0.15f * ((0.5f + (*first)[i]) - 0.5f);
      }
      if (kind == Kind::Oxide) {
        return (0.5f + (*first)[i]) * 0.75f + (*field)[i] * 0.42f +
               (0.5f + (*second)[i]) * 0.25f;
      }
      float chips = 0;
      if (ELEM(kind, Kind::Chips, Kind::Expose)) {
        chips = 0.34f + ((*field)[i] - 0.5f) * 1.25f +
                ((0.5f + (*first)[i]) - 0.5f) * 0.8f +
                ((0.5f + (*second)[i]) - 0.5f) * 0.34f;
        if (kind == Kind::Chips) {
          return chips;
        }
      }
      if (kind == Kind::Noise) {
        return 0.5f + (*first)[i];
      }
      if (kind == Kind::Skin) {
        return (0.5f + (*first)[i]) * 0.63f + (0.5f + (*second)[i]) * 0.37f;
      }
      const float u = ((i % size + 0.5f) / size + (tile - 1001) % 10) * float(frequency);
      const float v = ((i / size + 0.5f) / size + (tile - 1001) / 10) * float(frequency);
      if (ELEM(kind, Kind::Scratch, Kind::Expose)) {
        const float offset = seed * 0.312;
        const float line = std::abs(std::sin((v + 0.24f * u) * float(M_PI) + offset));
        const float stops = std::sin(u * 0.76f + offset) * std::sin(v * 4.32f);
        const float scratch = std::clamp(1 - line * 7, 0.0f, 1.0f) *
                              std::clamp(stops * 2.4f, 0.0f, 1.0f);
        return std::max(chips, scratch);
      }
      const double x = u * c - v * s + (seed % 103) * 0.17;
      const double y = u * s + v * c + (seed % 41) * 0.27;
      if (kind == Kind::Pores) {
        const double dx = fract(x + 0.52f * (0.5f + (*first)[i])) - 0.5;
        const double dy = fract(y + 0.44f * (0.5f + (*second)[i])) - 0.5;
        return std::max(0.0, 1 - (dx * dx + dy * dy) * 16);
      }
      if (kind == Kind::Veins) {
        const float warp = (0.5f + (*first)[i] - 0.5f) * 2;
        const double branch = std::sin(2.4 * y + 0.91 * x + warp * 2);
        return std::exp(-50 * std::min(square(std::sin(1.6 * x + warp)),
                                      square(branch) + square(std::sin(x * 1.6) * 0.3)));
      }
      if (kind == Kind::Ridges) {
        const double dx = fract(x + fract(std::floor(y) * 0.5)) - 0.5;
        const double dy = fract(y) - 0.5;
        return std::exp(-100 * square(std::sqrt(dx * dx + dy * dy) - 0.435));
      }
      if (kind == Kind::Wood) {
        const double phase = x * 3.1 + 6 * (0.5f + (*first)[i]);
        return 0.5 + 0.5 * std::sin(phase + 0.38 * std::sin(y * 0.57));
      }
      BLI_assert(ELEM(kind, Kind::Weave, Kind::Seam));
      const bool warp = std::fmod(std::floor(x) + std::floor(y), 2.0) != 0;
      const double weave = std::sin(M_PI * fract(warp ? x : y));
      if (kind == Kind::Seam) {
        return weave * std::clamp(0.3f + 2.8f * ((*field)[i] - 0.5f), 0.0f, 1.0f);
      }
      return weave;
    };
    threading::parallel_for(field->index_range(), 4096, [&](const IndexRange range) {
      for (const int64_t i : range) {
        (*field)[i] = sample(i);
      }
    });
    return nullptr;
  }

  const char *mask_image(const PaintStackItem &item, MaskField &field, MaskMaps &maps)
  {
    const auto kind = generator::kind(item);
    const bool accumulation = generator::accumulation(kind);
    const PaintStackItem *target = child(stack, item, PAINT_STACK_TARGET, accumulation ? "NORMAL" : "");
    Plane plane;
    if (!target || !load_plane(pool, *target->image, tile, stack.resolution, plane)) {
      return "Missing mask source or tile";
    }
    field = allocate();
    if (!field) {
      return "Image mask exceeds the memory budget";
    }
    /* Mesh maps store an independent data channel and valid-UV alpha. Keep
     * invalid pixels hidden even when the signal is inverted or dilated. */
    const bool map = is_baked_generator(item) ||
                     ELEM(StringRef(item.role), "MASK.MAP", "MASK.LEVEL_MAP");
    const bool recess = ELEM(StringRef(item.role), "MASK.RECESS", "MASK.DIRT", "MASK.OXIDE");
    const bool selection = STREQ(item.role, "MASK.MATERIAL_ID");
    const bool slope = accumulation || ELEM(StringRef(item.role), "MASK.SLOPE", "MASK.HIGHLIGHT");
    const bool elevation = STREQ(item.role, "MASK.ELEVATION");
    const bool directional = STREQ(item.role, "MASK.DIRECTIONAL");
    float3 axis(target->value);
    const PaintStackItem *x = child(stack, item, PAINT_STACK_EFFECT, "WORLD_X");
    const PaintStackItem *y = child(stack, item, PAINT_STACK_EFFECT, "WORLD_Y");
    const PaintStackItem *z = child(stack, item, PAINT_STACK_EFFECT, "WORLD_Z");
    float3x3 matrix = float3x3::identity();
    float3x3 inverse = float3x3::identity();
    if (x || y || z) {
      if (!(x && y && z)) {
        return "Incomplete world transform";
      }
      matrix = float3x3(float3(x->value), float3(y->value), float3(z->value));
      bool success;
      inverse = math::invert(matrix, success);
      if (!success || !std::isfinite(math::determinant(matrix))) {
        return "Invalid world transform";
      }
    }
    const float3x3 normal_matrix = math::transpose(inverse);
    if (accumulation) {
      if (const PaintStackItem *ao = child(stack, item, PAINT_STACK_TARGET, "AO")) {
        if (!load_plane(pool, *ao->image, tile, stack.resolution, maps.ao)) {
          return "Missing occlusion map or tile";
        }
      }
      if (generator::needs_position(kind)) {
        const PaintStackItem *pos = child(stack, item, PAINT_STACK_TARGET, "POSITION");
        if (!pos || !load_plane(pool, *pos->image, tile, stack.resolution, maps.position)) {
          return "Missing position map or tile";
        }
      }
    }
    if (elevation || generator::needs_bounds(kind)) {
      const PaintStackItem *bounds = child(stack, item, PAINT_STACK_EFFECT, "BOUNDS");
      if (!bounds) {
        return "Missing position bounds";
      }
      const float3 extent(bounds->value);
      maps.axis = double3(math::transpose(matrix) * axis) * double3(extent);
      const double length = math::reduce_add(math::abs(maps.axis));
      if (!std::isfinite(length) || math::reduce_min(extent) < 0) {
        return "Invalid elevation bounds or direction";
      }
      maps.axis /= std::max(length, 1e-8);
    }
    if (slope || directional || kind == generator::Kind::Streaks || elevation) {
      const float length = math::length(axis);
      if (!std::isfinite(length) || length <= 1e-8f) {
        return "Choose a finite nonzero mask direction";
      }
      axis /= length;
      if (ELEM(kind, generator::Kind::Streaks, generator::Kind::Runoff)) {
        /* Streak tangents transform as vectors, independently of runoff normals. */
        const float3 along = math::normalize(inverse * float3(target->value));
        const float3 a = math::abs(along);
        float3 base(0);
        base[a.x <= a.y && a.x <= a.z ? 0 : a.y <= a.z ? 1 : 2] = 1;
        const float3 side = math::cross(along, base);
        maps.along = along;
        maps.across = side + math::cross(along, side) * 0.37f;
      }
    }
    const float selected = target->value[0];
    if (selection && (!std::isfinite(selected) || selected < 0 || selected > 16777215 ||
                      std::floor(selected) != selected))
    {
      return "Material ID must be an integer from 0 to 16777215";
    }
    if (map) {
      maps.primary = plane;
    }
    threading::parallel_for(field->index_range(), 4096, [&](const IndexRange range) {
      for (const int64_t i : range) {
        float value = map ? plane.scalar(i, false) : plane.alpha(i);
        if (recess) {
          value = std::sqrt(std::clamp(value, 0.0f, 1.0f));
        }
        else if (selection) {
          value = float(value == selected);
        }
        else if (elevation) {
          value = maps.elevation(i);
        }
        else if (slope || directional) {
          /* Packed normals are linear data independent of UV coverage. */
          const float3 local = 2.0f * plane.data_rgb(i) - 1.0f;
          const float3 normal = x ? normal_matrix * local : local;
          const float cosine = math::dot(normal, axis) / std::max(math::length(normal), 1e-8f);
          value = 0.5f + 0.5f * std::clamp(cosine, -1.0f, 1.0f);
          if (directional) {
            value = std::max(2.0f * value - 1.0f, 0.0f);
          }
        }
        (*field)[i] = value;
      }
    });
    return nullptr;
  }

  const char *mask(const PaintStackItem &layer, MaskField &result)
  {
    if (const MaskField *cached = masks.lookup_ptr(layer.uid)) {
      result = *cached;
      return nullptr;
    }
    for (const PaintStackItem &item : stack.items) {
      if (!STREQ(item.parent_uid, layer.uid) || item.flags & Hidden) {
        continue;
      }
      if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "MASK.FOLDER")) {
        if (!item.opacity) {
          continue;
        }
        if (item.blend < 0 || item.blend > 4 || !std::isfinite(item.opacity)) {
          return "Invalid mask folder settings";
        }
        MaskField members;
        if (const char *error = mask(item, members)) {
          return error;
        }
        if (!members) {
          continue;
        }
        const bool first = !result;
        if (first) {
          result = allocate();
          if (!result) {
            return "Paint mask folder exceeds the memory budget";
          }
        }
        threading::parallel_for(result->index_range(), 4096, [&](const IndexRange range) {
          for (const int64_t i : range) {
            const float previous = first ? 1.0f : (*result)[i];
            const float value = (*members)[i];
            const float combined = first ? value : combine_mask(item.blend, previous, value);
            (*result)[i] = previous + item.opacity * (combined - previous);
          }
        });
        continue;
      }
      if (filter::kind(item) != filter::Kind::None && StringRef(item.role).startswith("MASK.")) {
        if (item.opacity) {
          if (const char *error = mask_filter(item, result)) {
            return error;
          }
        }
        continue;
      }
      const bool image = is_image_mask(item);
      const bool procedural = generator::kind(item) != generator::Kind::None;
      if (!is_anchor(item) && !image && !procedural) {
        continue;
      }
      const bool legacy = STREQ(item.role, "coverage");
      const bool direct_map = STREQ(item.role, "MASK.MAP");
      const bool raw = direct_map || ELEM(StringRef(item.role), "MASK.PAINT", "MASK.GRAPH");
      const float mix = raw ? item.opacity : (legacy ? 1 : item.value[3]);
      const float threshold = item.value[0], width = item.value[1];
      if (!std::isfinite(threshold) || !std::isfinite(width) || width < 0 ||
          !std::isfinite(item.value[2]) || item.value[2] < 0 || item.value[2] > 32 ||
          !std::isfinite(mix) || mix < 0 || mix > 1 || item.blend < 0 || item.blend > 4)
      {
        return "Invalid anchor parameters";
      }
      if (!mix) {
        continue;
      }
      MaskField input;
      MaskMaps maps;
      if (image) {
        if (const char *error = mask_image(item, input, maps)) {
          return error;
        }
      }
      if (procedural) {
        if (const char *error = procedural_mask(item, input, maps)) {
          return error;
        }
      }
      else if (!image) {
        const StringRef role = legacy ? StringRef("coverage") : StringRef(item.role).drop_prefix(7);
        if (const char *error = signal(*find(stack, item.source_uid), role, input)) {
          return error;
        }
      }
      if (!raw && item.value[2] > 0) {
        if (const char *error = outer_band(input, int(item.value[2]))) {
          return error;
        }
      }
      std::optional<MaskNoise> noise;
      float amount = 0;
      if (const PaintStackItem *settings = child(stack, item, PAINT_STACK_EFFECT, "BREAKUP")) {
        if (!(settings->flags & Hidden) && settings->opacity) {
          const float scale = settings->value[0], seed = settings->value[1];
          if (!std::isfinite(seed) || !std::isfinite(scale) || seed < 0 || seed > 16777215 ||
              std::floor(seed) != seed || scale < 0.01f || tile < 1001)
          {
            return "Invalid mask noise scale or seed";
          }
          const double frequency = STREQ(item.role, "MASK.EDGE_BREAK") ?
                                       noise_frequency(*settings) :
                                       scale;
          noise.emplace(stack.resolution, tile, frequency, uint32_t(seed));
          amount = settings->opacity;
        }
      }
      const bool first = !result;
      if (first) {
        result = allocate();
        if (!result) {
          return "Paint masks exceed the memory budget";
        }
      }
      /* A wide transition or noise must not create creases on a flat surface.
       * Determine support after dilation, before noise, inversion and valid-UV coverage. */
      const bool convex = ELEM(StringRef(item.role), "MASK.EDGE", "MASK.WEAR", "MASK.EDGE_BREAK");
      const bool crease = convex || ELEM(StringRef(item.role), "MASK.RECESS", "MASK.DIRT");
      const float floor = convex ? 0.5f : 0.0f;
      const float start = std::max(floor, threshold - 0.5f * width);
      const float end = std::max(floor, threshold) + 0.5f * width;
      threading::parallel_for(result->index_range(), 4096, [&](const IndexRange range) {
        for (const int64_t i : range) {
          float value = (*input)[i];
          const bool supported = !crease || value > floor;
          if (noise) {
            value += amount * (*noise)[i];
          }
          if (direct_map) {
            value = std::clamp(value, 0.0f, 1.0f);
            if (item.flags & Invert) {
              value = 1 - value;
            }
          }
          else if (!raw) {
            float t = float(value >= threshold);
            if (width > 0) {
              t = crease ? (value - start) / std::max(end - start, 1e-8f) :
                           (value - threshold) / width + 0.5f;
              t = std::clamp(t, 0.0f, 1.0f);
            }
            const float smooth = supported ? t * t * (3 - 2 * t) : 0;
            value = item.opacity * ((item.flags & Invert) ? 1 - smooth : smooth);
          }
          if (!maps.primary.empty()) {
            value *= maps.coverage(i);
          }
          const float previous = first ? 1.0f : (*result)[i];
          const float combined = first ? value : combine_mask(item.blend, previous, value);
          (*result)[i] = previous + mix * (combined - previous);
        }
      });
    }
    masks.add_new(layer.uid, result);
    return nullptr;
  }
};

const char *EffectCompiler::compile(const StringRef requested,
                                    Vector<Pass> &passes,
                                    const PaintStackItem *only)
{
  const bool shader = requested.startswith("shader.");
  const StringRef role = shader ? requested.drop_prefix(7) : requested;
  const int size = stack.resolution;
  if (!ELEM(role, "color", "height", "roughness", "metallic")) {
    bool found = false;
    for (const PaintStackItem &item : stack.items) {
      found |= item.kind == PAINT_STACK_CHANNEL && role == item.role;
    }
    if ((!found && !shader) || role.is_empty() || ELEM(role, "normal", "normal_dx")) {
      return "Unsupported channel";
    }
  }
  for (const PaintStackItem &item : stack.items) {
    if (item.kind == PAINT_STACK_EFFECT &&
        !ELEM(StringRef(item.role),
              "ADJUST", "BREAKUP", "UV_SETTINGS", "BOUNDS", "MASK.FOLDER", "CURVE_POINT",
              "WORLD_X", "WORLD_Y", "WORLD_Z", "STYLE", "STYLE_PALETTE", "STYLE_SHADOW",
              "STYLE_MIDDLE", "STYLE_LIGHT", "STYLE_BRUSH", "PIGMENT") &&
        !ELEM(StringRef(item.role), "RASTER", "STYLE_RELIEF", "STYLE_SHADE") &&
        !StringRef(item.role).startswith("OUTPUT.") &&
        !is_image_mask(item) && generator::kind(item) == generator::Kind::None &&
        motif_kind(item.role) == Motif::None && filter::kind(item) == filter::Kind::None)
    {
      return "Unsupported paint operation";
    }
    if (item.kind == PAINT_STACK_REFERENCE) {
      const PaintStackItem *source = find(stack, item.source_uid);
      if (is_anchor(item) && source && source->kind == PAINT_STACK_LAYER) {
        continue;
      }
      if (!source || source->kind != PAINT_STACK_EFFECT || motif_kind(source->role) == Motif::None) {
        return "Unsupported paint reference";
      }
    }
  }
  const std::string binding_role = "OUTPUT." + std::string(role);
  if (!only && !shader) {
    for (const PaintStackItem &item : stack.items) {
      if (item.kind == PAINT_STACK_EFFECT && item.role == binding_role) {
        Pass base{};
        base.flags = Fill;
        base.opacity = 1;
        base.value = float3(item.value);
        passes.append(base);
        /* Legacy material AO starts with the mesh bake over white. Only
         * covered texels contribute, before applying authored AO layers. */
        if (role == "ao") {
          for (const PaintStackItem &group : stack.items) {
            if (group.kind != PAINT_STACK_GROUP || !STREQ(group.role, "GRAPH_MAPS")) {
              continue;
            }
            if (const auto *map = child(stack, group, PAINT_STACK_TARGET, "AO")) {
              Pass baked{};
              if (map->flags & Hidden || !load_plane(pool, *map->image, tile, size, baked.source)) {
                return "Restore the baked ambient occlusion map";
              }
              baked.opacity = 1;
              baked.independent = true;
              passes.append(baked);
              break;
            }
          }
        }
        break;
      }
    }
  }
  const auto compile = [&](auto &self, const char *parent, float opacity, int depth) -> const char * {
    if (depth > 32) {
      return "Paint groups nested too deeply";
    }
    for (const PaintStackItem &layer : stack.items) {
      if (!ELEM(layer.kind, PAINT_STACK_LAYER, PAINT_STACK_GROUP) ||
          !STREQ(layer.parent_uid, parent) || (only && only != &layer))
      {
        continue;
      }
      if (!only && &layer == stop_before) {
        break;
      }
      Pass pass{};
      pass.flags = layer.flags;
      pass.opacity = layer.flags & Hidden ? 0 : layer.opacity * opacity;
      const PaintStackItem *mask = child(stack, layer, PAINT_STACK_MASK);
      if (mask && !(mask->flags & Hidden)) {
        pass.inverted_mask = mask->flags & Invert;
        if (!load_plane(pool, *mask->image, tile, size, pass.mask)) {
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
      const auto *binding = child(stack, layer, PAINT_STACK_EFFECT, binding_role);
      if (shader && (!binding || !(binding->flags & ShaderOutput))) {
        continue;
      }
      if (binding) {
        if (const char *error = material_output(layer, *channel, *binding, shader, pass)) {
          return error;
        }
        passes.append(std::move(pass));
        continue;
      }
      pass.disabled = channel->flags & Locked;
      pass.opacity *= channel->opacity;
      /* A scalar channel exposes one editable (and keyable) component. */
      const bool scalar = !color_channel(role) && !vector_channel(role);
      pass.value = scalar ? float3(channel->value[0]) : float3(channel->value);
      pass.blend = channel->blend;
      if (const char *error = this->mask(layer, pass.effects)) {
        return error;
      }
      const std::string mask_role = std::string(role) + ".mask";
      const std::string local_role = "local." + std::string(role);
      for (const PaintStackItem &item : stack.items) {
        const bool local = local_role == item.role;
        if (item.kind != PAINT_STACK_REFERENCE || !STREQ(item.parent_uid, layer.uid) ||
            (!local && role != item.role && mask_role != item.role) || item.flags & Hidden)
        {
          continue;
        }
        const PaintStackItem &source = *find(stack, item.source_uid);
        if (source.flags & Hidden) {
          continue;
        }
        Pattern &pattern = local ? pass.coverage : pass.pattern;
        if (pattern.kind != Motif::None) {
          return "Ambiguous linked channel patterns";
        }
        pattern.kind = motif_kind(source.role);
        if (pattern.kind == Motif::Surface) {
          pattern.surface = pattern::kind(source.role);
          pattern.spacing = source.value[0];
          pattern.seed = source.value[1];
          pattern.angle = source.value[2];
          if (source.value[0] < .0001f || source.value[1] < 0 || source.value[1] > 16777215 ||
              std::floor(source.value[1]) != source.value[1] ||
              !ELEM(source.value[3], 0, 1, 2, 3) || !std::isfinite(source.value[0]) ||
              !std::isfinite(source.value[2]))
          {
            return "Invalid surface pattern size, seed or mapping";
          }
          pattern.mapping = int(source.value[3]);
          const auto bind = [&](StringRef input, Plane &plane, bool required) {
            const PaintStackItem *texture = child(stack, source, PAINT_STACK_TARGET, input);
            if (!texture) {
              return !required;
            }
            if (!load_plane(pool, *texture->image, tile, size, plane) || !plane.floats) {
              return false;
            }
            /* Prevent invalid coordinates from reaching noise lattice integer conversions. */
            const float limit = input == "SURFACE_COORDS" ?
                                    std::min(1.0e8f, pattern.spacing * 1.0e6f) : 1.0e6f;
            for (const float v : Span<float>(plane.floats, int64_t(size) * size * 4)) {
              if (!(std::abs(v) <= limit)) {
                return false;
              }
            }
            return true;
          };
          if (!bind("SURFACE_COORDS", pattern.coords, pattern.mapping != 0) ||
              !bind("SURFACE_NORMALS", pattern.normals, pattern.mapping == 3) ||
              !bind("SURFACE_FLOW", pattern.flow, false) ||
              !bind("SURFACE_CONTROLS", pattern.controls, false))
          {
            return "Missing or invalid surface pattern binding";
          }
          bool use_original = true;
          if (pattern.surface == pattern::Kind::Image) {
            ImageUser user{};
            BKE_imageuser_default(&user);
            const auto buffer = [&](const PaintStackItem *item) -> const ImBuf * {
              if (!item || item->image->source == IMA_SRC_TILED || BKE_image_is_multiview(item->image)) {
                return nullptr;
              }
              return BKE_image_pool_acquire_ibuf(item->image, &user, pool);
            };
            const PaintStackItem *image = child(stack, source, PAINT_STACK_TARGET, "PATTERN_IMAGE");
            const ImBuf *buf = buffer(image);
            if (!buf || buf->channels != 4 || buf->x < 1 || buf->y < 1 ||
                !(buf->float_data() || buf->byte_data())) {
              return "Missing or invalid image pattern";
            }
            const char *space = image->image->colorspace_settings.name;
            if (!ELEM(StringRef(space), "sRGB", "Non-Color", "Linear Rec.709")) {
              return "Unsupported image pattern color space";
            }
            pattern.image = {{buf->float_data(), buf->byte_data()}, buf->x, buf->y,
                             !buf->float_data() && STREQ(space, "sRGB"), {}};
            IMB_colormanagement_get_luminance_coefficients(pattern.image.luminance);
            /* A packed input can be edited in place, even between file loads. */
            const PaintStackItem *saved = child(stack, source, PAINT_STACK_TARGET, "PATTERN_REFERENCE");
            const ImBuf *ref = buffer(saved);
            use_original = ref && ref->x == buf->x && ref->y == buf->y && ref->channels == 4 &&
                           STREQ(space, saved->image->colorspace_settings.name) &&
                           (buf->float_data() ?
                                ref->float_data() && !memcmp(buf->float_data(), ref->float_data(),
                                                            size_t(buf->x) * buf->y * 4 * sizeof(float)) :
                                !ref->float_data() && ref->byte_data() &&
                                    !memcmp(buf->byte_data(), ref->byte_data(), size_t(buf->x) * buf->y * 4));
          }
          /* Cycles applies adjacent-face margins after shading. Preserve those texels at
           * the original parameters. Edited settings evaluate the bound surface directly. */
          const PaintStackItem *original = child(stack, source, PAINT_STACK_TARGET, "SURFACE_ORIGINAL");
          if (use_original && original && !(original->flags & Hidden) && float4(original->value) == float4(source.value)) {
            if (!load_plane(pool, *original->image, tile, size, pattern.baked)) {
              return "Missing original surface pattern";
            }
            pattern.kind = Motif::Baked;
          }
        }
        else if (pattern.kind == Motif::Baked) {
          const PaintStackItem *texture = child(stack, source, PAINT_STACK_TARGET, "SIGNAL");
          if (!texture || !load_plane(pool, *texture->image, tile, size, pattern.baked)) {
            return "Missing baked channel signal or tile";
          }
        }
        pattern.size = size;
        pattern.tile = tile;
        pattern.frequency = float(double(source.value[0]) * (2.0 * M_PI));
        if (local) {
          const PaintStackItem *mask = child(stack, source, PAINT_STACK_TARGET, "LOCAL_MASK");
          if (!mask || !load_plane(pool, *mask->image, tile, size, pass.local_mask)) {
            return "Missing local pattern mask or tile";
          }
          if (layer.flags & PaintRGB) {
            return "A layer pattern cannot use painted RGB as pigment";
          }
          pass.amount = item.opacity;
          pass.inverse = item.flags & Invert;
        }
        pattern.strength = local ? 1.0f : item.opacity;
        pattern.low = scalar ? float3(item.value[0]) : float3(item.value);
        pattern.invert = !local && (item.flags & Invert);
        pattern.as_mask = mask_role == item.role;
      }
      if (const PaintStackItem *effect = child(stack, layer, PAINT_STACK_EFFECT, "ADJUST")) {
        if (!(effect->flags & Hidden)) {
          pass.value = adjusted(pass.value, role, *effect);
          pass.pattern.low = adjusted(pass.pattern.low, role, *effect);
        }
      }
      if (const auto *raster = child(stack, layer, PAINT_STACK_EFFECT, "RASTER")) {
        const auto *base = child(stack, layer, PAINT_STACK_CHANNEL, "color");
        const auto *canvas = base ? child(stack, *base, PAINT_STACK_TARGET) : nullptr;
        const auto *signal = child(stack, *raster, PAINT_STACK_TARGET, "signal");
        const auto *texture = child(stack, *raster, PAINT_STACK_TARGET, role);
        if (!canvas || !signal || !texture || !pass.local_mask.empty() ||
            pass.pattern.kind != Motif::None || (layer.flags & PaintRGB) ||
            !load_plane(pool, *canvas->image, tile, size, pass.local_mask) ||
            !load_plane(pool, *signal->image, tile, size, pass.coverage.baked) ||
            !load_plane(pool, *texture->image, tile, size, pass.source) || !pass.source.floats)
        {
          return "Missing or conflicting raster layer inputs";
        }
        if (layer.flags & Fill) {
          pass.local_mask = {};
        }
        pass.raster = true;
        pass.vector = vector_channel(role);
        pass.coverage.kind = Motif::Baked;
        pass.coverage.strength = 1;
      }
      if (!(layer.flags & Fill) && pass.local_mask.empty()) {
        const PaintStackItem *target = child(stack, *channel, PAINT_STACK_TARGET);
        pass.independent = target && role != "color";
        pass.vector = vector_channel(role);
        pass.associated = target && (target->flags & Associated);
        if (!target && role != "color") {
          pass.flags &= ~PaintRGB;
        }
        if (!target) {
          const PaintStackItem *base = child(stack, layer, PAINT_STACK_CHANNEL, "color");
          target = base ? child(stack, *base, PAINT_STACK_TARGET) : nullptr;
        }
        if (!target || !load_plane(pool, *target->image, tile, size, pass.source)) {
          return "Unavailable channel source or tile";
        }
      }
      const PaintStackItem *treatment = child(stack, layer, PAINT_STACK_EFFECT, "STYLE");
      const PaintStackItem *pigment = child(stack, layer, PAINT_STACK_EFFECT, "PIGMENT");
      if (role == "color" && pigment && !(pigment->flags & Hidden)) {
        const auto *image = child(stack, *pigment, PAINT_STACK_TARGET, "PIGMENT");
        if (!image || !load_plane(pool, *image->image, tile, size, pass.pigment_image) ||
            !pass.pigment_image.floats || (pass.flags & PaintRGB)) {
          return "Missing or conflicting paint pigment";
        }
      }
      if (treatment && role == "color" && pass.pigment_image.empty()) {
        if (only || layer.parent_uid[0] || (!(pass.flags & Fill) && !pigment) ||
            child(stack, layer, PAINT_STACK_EFFECT, "ADJUST") ||
            pass.pattern.kind != Motif::None || !pass.local_mask.empty())
        {
          return "Stylization needs a top-level fill layer without linked patterns";
        }
        if ((treatment->flags & Hidden) || !pass.opacity || pass.disabled) {
          pass.opacity = 0;
          passes.append(pass);
          continue;
        }
        style::Settings settings{};
        settings.contrast = treatment->value[0];
        settings.simplify = treatment->value[1];
        settings.levels = treatment->value[2];
        settings.protect = treatment->value[3];
        if (!(settings.contrast >= 0 && settings.contrast <= 3 &&
              settings.simplify >= 0 && settings.simplify <= 1 &&
              settings.levels >= 2 && settings.levels <= 64 &&
              settings.levels == std::floor(settings.levels) &&
              settings.protect >= 0 && settings.protect <= 1)) {
          return "Invalid stylization settings";
        }
        if (const auto *palette = child(stack, layer, PAINT_STACK_EFFECT, "STYLE_PALETTE")) {
          settings.palette = palette->opacity;
          settings.weave = palette->value[0];
          const auto *shadow = child(stack, layer, PAINT_STACK_EFFECT, "STYLE_SHADOW");
          const auto *middle = child(stack, layer, PAINT_STACK_EFFECT, "STYLE_MIDDLE");
          const auto *light = child(stack, layer, PAINT_STACK_EFFECT, "STYLE_LIGHT");
          if (!shadow || !middle || !light || !(settings.weave >= 0 && settings.weave <= 1)) {
            return "Missing or invalid style palette";
          }
          settings.shadow = float3(shadow->value);
          settings.middle = float3(middle->value);
          settings.light = float3(light->value);
          for (const float3 color : {settings.shadow, settings.middle, settings.light}) {
            if (!(math::reduce_min(color) >= 0 && math::reduce_max(color) <= 1)) {
              return "Invalid palette color";
            }
          }
        }
        if (const auto *brush = child(stack, layer, PAINT_STACK_EFFECT, "STYLE_BRUSH")) {
          const float width = brush->value[0], seed = brush->value[1];
          if (!(width >= 2 && width <= 96 && seed >= 0 && seed <= 16777215 &&
                brush->value[3] >= 0 && brush->value[3] <= 1 && std::isfinite(brush->value[2])))
          {
            return "Invalid stylization brush";
          }
          settings.strokes = brush->flags & Hidden ? 0 : brush->opacity;
          settings.size = int(width);
          settings.seed = int(seed);
          settings.direction = brush->value[2];
          settings.grain = brush->flags & Hidden ? 0 : brush->value[3];
        }
        settings.source_size = size;
        settings.stride = style_stride;
        const auto map_input = [&](const char *name) -> const float * {
          for (const PaintStackItem &group : stack.items) {
            if (group.kind == PAINT_STACK_GROUP && STREQ(group.role, "GRAPH_MAPS")) {
              const auto *map = child(stack, group, PAINT_STACK_TARGET, name);
              Plane plane;
              if (map && !(map->flags & Hidden) &&
                  load_plane(pool, *map->image, tile, size, plane)) {
                return plane.floats;
              }
            }
          }
          return nullptr;
        };
        if (const auto *relief = child(stack, layer, PAINT_STACK_EFFECT, "STYLE_RELIEF")) {
          settings.edge = relief->opacity;
          settings.cavity = relief->value[0];
          if (!(settings.cavity >= 0 && settings.cavity <= 1)) {
            return "Invalid cavity strength";
          }
          if (settings.edge || settings.cavity) {
            settings.curvature = map_input("CURVATURE");
            if (!settings.curvature) {
              return "Bind a current curvature map for stylization";
            }
          }
        }
        if (const auto *shade = child(stack, layer, PAINT_STACK_EFFECT, "STYLE_SHADE")) {
          settings.lighting = shade->opacity;
          settings.tint = float3(shade->value);
          if (!(math::reduce_min(settings.tint) >= 0 && math::reduce_max(settings.tint) <= 1)) {
            return "Invalid style shadow tint";
          }
          if (settings.lighting) {
            settings.illumination = map_input("LIGHT");
            if (!settings.illumination) {
              return "Bind a current light map for stylization";
            }
          }
        }
        pass.source_width = size;
        pass.style_stride = style_stride;
        const int width = (size + style_stride - 1) / style_stride;
        settings.size = std::max(2, settings.size / style_stride);
        const int64_t count = int64_t(width) * width;
        const int64_t marks = int64_t(style::mark_count(settings, width)) * sizeof(style::Mark);
        if (remaining < count * 2 * int64_t(sizeof(float4)) + marks) {
          return "Stylization exceeds the paint memory budget";
        }
        remaining -= count * sizeof(float4);
        Array<float4> input(count);
        threading::parallel_for(IndexRange(count), 2048, [&](IndexRange range) {
          for (int64_t i : range) {
            const int64_t source = ((i / width) * size + i % width) * style_stride;
            const float4 c = composite_pixel(passes, source, true, false);
            input[i] = c.w > 0 ? float4(c.xyz() / c.w, c.w) : float4(0);
          }
        });
        pass.styled = std::make_shared<Array<float4>>(count);
        style::apply(input, width, settings, *pass.styled);
      }
      if (const char *error = channel_filters(layer, role, pass)) {
        return error;
      }
      passes.append(pass);
    }
    return nullptr;
  };
  return compile(compile, only ? only->parent_uid : "", 1.0f, 0);
}

static const char *compile_passes(const MaterialPaintData &stack,
                                  const StringRef role,
                                  const int tile,
                                  ImagePool *pool,
                                  Vector<Pass> &passes,
                                  int64_t *budget = nullptr)
{
  int64_t limit = 2LL << 30;
  EffectCompiler compiler{stack, tile, pool, budget ? *budget : limit, {}, {}};
  return compiler.compile(role, passes, nullptr);
}

const char *sample_layer(const MaterialPaintData &stack,
                         const PaintStackItem &layer,
                         const StringRef role,
                         const int tile,
                         const Span<int> indices,
                         MutableSpan<float4> output)
{
  const int64_t count = int64_t(stack.resolution) * stack.resolution;
  if (indices.size() != output.size() || layer.kind != PAINT_STACK_LAYER || (layer.flags & Clip)) {
    return "Select an independent source layer";
  }
  for (const int index : indices) {
    if (index < 0 || index >= count) {
      return "Invalid source pixel";
    }
  }
  if (!child(stack, layer, PAINT_STACK_CHANNEL, role)) {
    output.fill(float4(0));
    return nullptr;
  }
  int64_t limit = 2LL << 30;
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  Vector<Pass> passes;
  EffectCompiler compiler{stack, tile, pool.get(), limit, {}, {}};
  if (const char *error = compiler.compile(role, passes, &layer)) {
    return error;
  }
  threading::parallel_for(indices.index_range(), 2048, [&](IndexRange range) {
    for (const int64_t i : range) {
      output[i] = composite_pixel(passes, indices[i], color_channel(role), role == "height");
    }
  });
  return nullptr;
}

const char *graph_input(const MaterialPaintData &stack,
                        const int tile,
                        const char *before_uid,
                        const MutableSpan<float4> output)
{
  if (const char *error = validate(stack)) {
    return error;
  }
  if (output.size() != int64_t(stack.resolution) * stack.resolution) {
    return "Invalid graph input dimensions";
  }
  int64_t limit = 2LL << 30;
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  Vector<Pass> passes;
  EffectCompiler compiler{stack, tile, pool.get(), limit, {}, {}};
  if (before_uid[0]) {
    const PaintStackItem *layer = find(stack, before_uid);
    if (!layer || layer->kind != PAINT_STACK_LAYER || layer->parent_uid[0]) {
      return "Select a top-level graph filter";
    }
    compiler.stop_before = layer;
  }
  if (const char *error = compiler.compile("color", passes, nullptr)) {
    return error;
  }
  threading::parallel_for(output.index_range(), 2048, [&](IndexRange range) {
    for (const int64_t i : range) {
      const float4 value = composite_pixel(passes, i, true, false);
      output[i] = float4(value.xyz() / std::max(1e-8f, value.w), value.w);
    }
  });
  if (std::none_of(output.begin(), output.end(), [](const float4 color) { return color.w > 0; })) {
    return "Paint a visible base color before filtering";
  }
  return nullptr;
}

const char *style_preview(const MaterialPaintData &stack, int tile, MutableSpan<float4> output)
{
  if (const char *error = validate(stack)) {
    return error;
  }
  constexpr int stride = 4;
  const int width = (stack.resolution + stride - 1) / stride;
  if (width <= 0 || output.size() != int64_t(width) * width) {
    return "Invalid style preview dimensions";
  }
  int64_t limit = 2LL << 30;
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  Vector<Pass> passes;
  EffectCompiler compiler{stack, tile, pool.get(), limit, {}, {}};
  compiler.style_stride = stride;
  if (const char *error = compiler.compile("color", passes, nullptr)) {
    return error;
  }
  threading::parallel_for(output.index_range(), 2048, [&](IndexRange range) {
    for (const int64_t i : range) {
      const int64_t pixel = ((i / width) * stack.resolution + i % width) * stride;
      output[i] = composite_pixel(passes, pixel, true, false);
    }
  });
  return nullptr;
}

/* Diagnostic GPU composite. Exact byte mirrors avoid relying on ID lifetimes,
 * edit notifications or hashes when undo or file loading replaces a source. */
struct DensePaintCache : gpu::ContextCache {
  using Buffer = std::unique_ptr<gpu::StorageBuf, decltype(&GPU_storagebuf_free)>;
  struct Batch {
    Array<uint32_t> input;
    Buffer buffer{nullptr, GPU_storagebuf_free};
    int64_t length = 0;
  };
  Vector<Batch> batches;
  int64_t pixels = 0;
  int64_t layers = 0;

  bool ensure(const int64_t count, const int64_t depth, const int64_t slots)
  {
    if (pixels == count && layers == depth && batches.size() == slots) {
      return true;
    }
    batches.clear();
    pixels = count;
    layers = depth;
    for (int64_t i = 0; i < slots; i++) {
      batches.append(Batch{});
      Batch &batch = batches.last();
      batch.input = Array<uint32_t>(count * depth, 0);
      batch.buffer.reset(GPU_storagebuf_create_ex(
          batch.input.as_span().size_in_bytes(), nullptr, GPU_USAGE_DYNAMIC, "Paint sources"));
      if (!batch.buffer) {
        batches.clear();
        return false;
      }
    }
    return true;
  }
};

/* This path is optional and reads only immutable source spans. A caller can always
 * discard the scratch output and run the reference evaluator instead. */
bool evaluate_gpu(const MaterialPaintData &stack,
                  const StringRef role,
                  const int tile,
                  MutableSpan<float4> output,
                  int &r_uploads)
{
  r_uploads = 0;
  if (G.background || role != "color" || !BLI_thread_is_main() || !GPU_context_active_get() ||
      std::endian::native != std::endian::little || validate(stack) || stack.resolution < 1 ||
      output.size() != int64_t(stack.resolution) * stack.resolution ||
      GPU_max_compute_shader_storage_blocks() < 3 || GPU_max_work_group_size(0) < 128)
  {
    return false;
  }
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  Vector<Pass> passes;
  if (compile_passes(stack, role, tile, pool.get(), passes) || passes.is_empty()) {
    return false;
  }
  for (const Pass &pass : passes) {
    if (pass.group_size || pass.disabled || pass.opacity != 1.0f || pass.blend ||
        !(pass.flags & PaintRGB) || (pass.flags & (Fill | Clip)) || !pass.source.bytes ||
        pass.source.floats || !pass.mask.empty() || pass.effects || pass.filtered ||
        !pass.local_mask.empty() || pass.pattern.kind != Motif::None)
    {
      return false;
    }
  }

  /* Reuse up to 128 MiB of source buffers per context. Larger stacks stream
   * through one scratch buffer, retaining no source storage between calls. */
  constexpr int64_t budget = 128LL << 20;
  const bool small = output.size() <= budget / 4 / passes.size();
  const int64_t limit = std::min<int64_t>((small ? 16LL : 64LL) << 20,
                                          GPU_max_storage_buffer_size());
  const int64_t count = std::min({(output.size() + 127) / 128 * 128,
                                  int64_t(GPU_max_work_group_count(0)) * 128,
                                  limit / 16,
                                  limit / 4 / passes.size()}) / 128 * 128;
  if (count < 128) {
    return false;
  }
  using Shader = std::unique_ptr<gpu::Shader, decltype(&GPU_shader_free)>;
  using Buffer = std::unique_ptr<gpu::StorageBuf, decltype(&GPU_storagebuf_free)>;
  Shader shader(GPU_shader_create_from_info_name("gpu_shader_material_paint"), GPU_shader_free);
  if (!shader) {
    return false;
  }
  const int planes = GPU_shader_get_ssbo_binding(shader.get(), "planes");
  const int table = GPU_shader_get_ssbo_binding(shader.get(), "linear_table");
  const int result = GPU_shader_get_ssbo_binding(shader.get(), "composite");
  if (std::min({planes, table, result}) < 0) {
    return false;
  }
  float lut[256];
  for (int i = 0; i < 256; i++) {
    const uchar sample[4] = {uchar(i), 0, 0, 255};
    float4 value;
    srgb_to_linearrgb_uchar4(value, sample);
    lut[i] = value.x;
  }
  DensePaintCache &cache = gpu::context_cache_get<DensePaintCache>();
  const int64_t slots = (output.size() + count - 1) / count;
  const bool resident = slots <= budget / 4 / passes.size() / count;
  if (!cache.ensure(count, passes.size(), resident ? slots : 1)) {
    return false;
  }
  Buffer colors(GPU_storagebuf_create_ex(sizeof(lut), lut, GPU_USAGE_STATIC, "Paint linear table"),
                GPU_storagebuf_free);
  Buffer dst(GPU_storagebuf_create_ex(
                 count * sizeof(float4), nullptr, GPU_USAGE_DEVICE_ONLY, "Paint output"),
             GPU_storagebuf_free);
  if (!colors || !dst) {
    return false;
  }
  GPU_shader_bind(shader.get());
  GPU_shader_uniform_1i(shader.get(), "layer_count", int(passes.size()));
  GPU_storagebuf_bind(colors.get(), table);
  GPU_storagebuf_bind(dst.get(), result);
  bool valid = true;
  for (int64_t start = 0; start < output.size(); start += count) {
    const int64_t n = std::min(output.size() - start, count);
    DensePaintCache::Batch &batch = cache.batches[resident ? start / count : 0];
    bool changed = batch.length != n;
    for (const int64_t i : passes.index_range()) {
      uint32_t *target = batch.input.data() + i * n;
      const uint8_t *source = passes[i].source.bytes + 4 * start;
      if (batch.length != n || memcmp(target, source, n * 4) != 0) {
        memcpy(target, source, n * 4);
        changed = true;
      }
    }
    if (changed) {
      GPU_storagebuf_update(batch.buffer.get(), batch.input.data());
      batch.length = n;
      r_uploads++;
    }
    GPU_storagebuf_bind(batch.buffer.get(), planes);
    GPU_shader_uniform_1i(shader.get(), "pixel_count", int(n));
    GPU_compute_dispatch(shader.get(), int((n + 127) / 128), 1, 1);
    GPU_memory_barrier(GPU_BARRIER_SHADER_STORAGE | GPU_BARRIER_BUFFER_UPDATE);
    /* The storage buffer API has no read status. Seed probes so a skipped read
     * cannot accidentally pass when the old output already matches the stack. */
    const int64_t probes[] = {start, start + n / 2, start + n - 1};
    Array<float4> tail(n == count ? 0 : count);
    float4 *readback = n == count ? output.data() + start : tail.data();
    for (const int64_t pixel : probes) {
      readback[pixel - start] = float4(-1.0f);
    }
    /* Exercise a missing final transfer after earlier batches have completed. */
    if (G.debug_value != 17603 || start + n != output.size()) {
      GPU_storagebuf_read(dst.get(), readback);
    }
    GPU_storagebuf_unbind(batch.buffer.get());
    for (const int64_t pixel : probes) {
      const float4 expected = composite_pixel(passes, pixel, true, false);
      const float4 actual = readback[pixel - start];
      const float4 error = math::abs(actual - expected);
      if (!(error.x <= 1e-4f && error.y <= 1e-4f && error.z <= 1e-4f && error.w <= 1e-4f)) {
        valid = false;
        break;
      }
    }
    if (!valid) {
      break;
    }
    if (n != count) {
      output.slice(start, n).copy_from(tail.as_span().take_front(n));
    }
  }
  if (!resident || !valid) {
    cache.batches.clear();
  }
  GPU_storagebuf_unbind(colors.get());
  GPU_storagebuf_unbind(dst.get());
  GPU_shader_unbind();
  return valid;
}

/* Keep three rows of height samples per worker, including a one-texel border
 * from the adjacent blocks. Do not use the already encoded normal output as
 * temporary height storage during a partial refresh. */
static void normal_block(const Span<Pass> passes,
                         const Span<Pass> authored,
                         const int size,
                         const rcti &rect,
                         const float strength,
                         const float sign,
                         const MutableSpan<float4> output)
{
  const int width = rect.xmax - rect.xmin + 2;
  Array<float, 390> samples(3 * width);
  const auto fill = [&](float *row, const int y) {
    const int64_t offset = int64_t(std::clamp(y, 0, size - 1)) * size;
    for (int i = 0; i < width; i++) {
      const int x = std::clamp(rect.xmin + i - 1, 0, size - 1);
      row[i] = composite_pixel(passes, offset + x, false, true).x;
    }
  };
  float *previous = samples.data(), *current = previous + width, *next = current + width;
  fill(previous, rect.ymin - 1);
  fill(current, rect.ymin);
  for (int y = rect.ymin; y < rect.ymax; y++) {
    fill(next, y + 1);
    for (int x = rect.xmin; x < rect.xmax; x++) {
      const int i = x - rect.xmin + 1;
      const float dx = (current[i + 1] - current[i - 1]) * (ELEM(x, 0, size - 1) ? 1 : .5f);
      const float dy = (next[i] - previous[i]) * (ELEM(y, 0, size - 1) ? 1 : .5f);
      const int64_t pixel = int64_t(y) * size + x;
      float3 n = math::normalize(float3(-dx * strength, -dy * strength, 1));
      if (!authored.is_empty()) {
        const float3 encoded = composite_pixel(authored, pixel, false, false, 1, true, true).xyz();
        n = math::normalize(material_fields::reorient(encoded * 2 - 1, n));
      }
      n.y *= -sign;
      output[pixel] = float4(n * .5f + .5f, 1);
    }
    std::swap(previous, current);
    std::swap(current, next);
  }
}

static const char *evaluate_impl(const MaterialPaintData &stack,
                                 const StringRef role,
                                 const int tile,
                                 const int block,
                                 const MutableSpan<float4> output,
                                 const float normal_strength,
                                 const Span<uint8_t> dirty,
                                 const bool straight_data = false)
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
  const bool normal = ELEM(role, "normal", "normal_dx");
  if (normal && size < 2) {
    return "Height derivatives require at least two samples";
  }
  const bool color = color_channel(role);
  const bool height = role == "height";
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  Vector<Pass> passes;
  if (role.startswith("sculpt_")) {
    for (const PaintStackItem &item : stack.items) {
      if (item.kind != PAINT_STACK_TARGET || role != item.role ||
          find(stack, item.parent_uid)->kind != PAINT_STACK_GROUP ||
          !STREQ(find(stack, item.parent_uid)->role, "SCULPT_MAPS")) {
        continue;
      }
      Plane plane;
      if (!load_plane(pool.get(), *item.image, tile, size, plane) || !plane.floats) {
        return "Unavailable sculpt map or tile";
      }
      for (const int64_t i : output.index_range()) {
        output[i] = float4(plane.floats + i * 4);
      }
      return nullptr;
    }
  }
  Vector<Pass> authored;
  if (normal) {
    for (const PaintStackItem &item : stack.items) {
      if (item.kind == PAINT_STACK_CHANNEL && STREQ(item.role, "tangent_normal")) {
        if (const char *error = compile_passes(stack, "tangent_normal", tile, pool.get(), authored)) {
          return error;
        }
        break;
      }
    }
  }
  const StringRef input = normal ? StringRef("height") : role;
  if (const char *error = compile_passes(stack, input, tile, pool.get(), passes)) {
    return error;
  }
  const int side = (size + block - 1) / block;
  threading::parallel_for(IndexRange(int64_t(side) * side), 1, [&](const IndexRange tiles) {
    for (const int64_t index : tiles) {
      if (!dirty.is_empty() && !dirty[index]) {
        continue;
      }
      const int x0 = (index % side) * block;
      const int y0 = (index / side) * block;
      if (normal) {
        const rcti rect{x0, std::min(x0 + block, size), y0, std::min(y0 + block, size)};
        const float sign = role == "normal_dx" ? 1.0f : -1.0f;
        normal_block(passes, authored, size, rect, normal_strength, sign, output);
        continue;
      }
      for (int y = y0; y < std::min(y0 + block, size); y++) {
        for (int x = x0; x < std::min(x0 + block, size); x++) {
          const int64_t pixel = int64_t(y) * size + x;
          float4 value = composite_pixel(passes, pixel, color, height);
          if (straight_data && value.w > 0) {
            value = float4(value.xyz() / value.w, value.w);
          }
          output[pixel] = value;
        }
      }
    }
  });
  return nullptr;
}

const char *evaluate(const MaterialPaintData &stack,
                     const StringRef role,
                     const int tile,
                     const int block,
                     const MutableSpan<float4> output,
                     const float normal_strength)
{
  return evaluate_impl(stack, role, tile, block, output, normal_strength, {});
}

struct TilePreview {
  std::string settings;
  imbuf::ChangesetID revision = -1;
};

struct PreviewState {
  Map<int, TilePreview> tiles;
  bool managed = false;
  bool needs_pack = false;
};

/* Compare the complete ordered settings rather than trusting a hash collision. No image
 * addresses survive this call. Changes to source pixels use ImBuf's bounded change history. */
static std::string settings_key(const MaterialPaintData &stack,
                                const StringRef role,
                                const int tile,
                                const float strength)
{
  std::string key;
  const auto add = [&](const auto &field) {
    key.append(reinterpret_cast<const char *>(&field), sizeof(field));
  };
  add(stack.version);
  add(stack.resolution);
  add(tile);
  add(strength);
  key.append(role.data(), role.size());
  key.push_back(0);
  for (const PaintStackItem &item : stack.items) {
    add(item.uid);
    add(item.parent_uid);
    add(item.source_uid);
    add(item.role);
    add(item.flags);
    add(item.kind);
    add(item.opacity);
    add(item.blend);
    add(item.value);
    const uint32_t session = item.image ? item.image->id.session_uid : 0;
    add(session);
    if (item.image) {
      add(item.image->alpha_mode);
      add(item.image->colorspace_settings.name);
    }
  }
  return key;
}

/* Keep one dependency footprint for live updates, asynchronous jobs and delivery. */
static const char *dirty_blocks(const MaterialPaintData &stack,
                                const StringRef role,
                                const int tile,
                                const int block,
                                const Image *image,
                                const TilePreview *state,
                                bool &full,
                                Array<uint8_t> &dirty)
{
  using Kind = imbuf::partial_update::Changes::Kind;
  const int size = stack.resolution;
  int halo = ELEM(role, "normal", "normal_dx") ? 1 : 0;
  bool periodic = false;
  for (const PaintStackItem &item : stack.items) {
    if (item.kind == PAINT_STACK_EFFECT && STREQ(item.role, "STYLE")) {
      halo = size;
    }
    if (filter::neighborhood(filter::kind(item)) && std::isfinite(item.value[0])) {
      /* A wrapped footprint can also change the opposite edge. */
      periodic |= filter::wrap(item);
      halo = std::min(size, halo + int(std::clamp(item.value[0], 0.0f, 512.0f)));
    }
    if ((is_anchor(item) || is_image_mask(item) || generator::kind(item) != generator::Kind::None) &&
        std::isfinite(item.value[2])) {
      halo = std::min(size, halo + int(std::clamp(item.value[2], 0.0f, 32.0f)));
    }
  }
  const int side = (size + block - 1) / block;
  dirty = Array<uint8_t>(int64_t(side) * side, 0);
  ImageUser user{};
  BKE_imageuser_default(&user);
  user.tile = tile;
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  for (const PaintStackItem &item : stack.items) {
    if (!item.image) {
      continue;
    }
    if (item.image == image) {
      return "Paint output cannot be its own input";
    }
    ImBuf *source = BKE_image_pool_acquire_ibuf(item.image, &user, pool.get());
    const bool repeated = ELEM(StringRef(item.role), "PATTERN_IMAGE", "PATTERN_REFERENCE", "OUTPUT_IMAGE");
    const bool mapped = repeated || STREQ(item.role, "UV_TEXTURE");
    if (!source || (!mapped && (source->x != size || source->y != size))) {
      full = true;
      continue;
    }
    IMB_partial_update_flush(source);
    if (full) {
      continue;
    }
    const auto changes = IMB_partial_update_collect(source, state->revision);
    if (changes.kind == Kind::None) {
      continue;
    }
    if (changes.kind != Kind::Partial || halo == size) {
      full = true;
      continue;
    }
    /* A periodic filter can reach across either axis or both at a corner.
     * Clip translated copies in pixel space before rounding to whole blocks. */
    const int repeat = periodic ? 1 : 0;
    const Vector<rcti> regions = changes.modified_regions();
    if (repeated || (mapped && item.value[2] != 0)) {
      /* A projected texel can occur anywhere on the mesh, including disconnected islands. */
      full = true;
      continue;
    }
    if (mapped) {
      /* A transformed source can repeat across the entire output. Test blocks
       * in output space, including wrapped copies of any downstream halo. */
      const PaintStackItem &owner = *find(stack, item.parent_uid);
      const float angle = item.value[0];
      const int address = item.value[1] == 1 ? 1 : item.value[1] == 2 ? 2 : 0;
      const UVFill fill{{}, source->x, source->y, address, false, float2(owner.value + 2),
                        float2(owner.value), std::cos(angle), std::sin(angle)};
      if (regions.size() > 256 || dirty.size() > 65536) {
        full = true;
        continue;
      }
      for (const int64_t i : dirty.index_range()) {
        const int x = (i % side) * block;
        const int y = (i / side) * block;
        for (int v = -repeat; v <= repeat && !dirty[i]; v++) {
          for (int u = -repeat; u <= repeat && !dirty[i]; u++) {
            const rcti bounds{std::max(0, x - halo + u * size),
                              std::min(size, std::min(x + block, size) + halo + u * size),
                              std::max(0, y - halo + v * size),
                              std::min(size, std::min(y + block, size) + halo + v * size)};
            if (bounds.xmin < bounds.xmax && bounds.ymin < bounds.ymax &&
                fill.affected(bounds, size, regions))
            {
              dirty[i] = 1;
            }
          }
        }
      }
      continue;
    }
    for (const rcti &rect : regions) {
      for (int v = -repeat; v <= repeat; v++) {
        const int ymin = std::max(0, rect.ymin - halo + v * size);
        const int ymax = std::min(size, rect.ymax + halo + v * size);
        if (ymin >= ymax) {
          continue;
        }
        for (int u = -repeat; u <= repeat; u++) {
          const int xmin = std::max(0, rect.xmin - halo + u * size);
          const int xmax = std::min(size, rect.xmax + halo + u * size);
          if (xmin >= xmax) {
            continue;
          }
          for (int y = ymin / block; y <= (ymax - 1) / block; y++) {
            for (int x = xmin / block; x <= (xmax - 1) / block; x++) {
              dirty[int64_t(y) * side + x] = 1;
            }
          }
        }
      }
    }
  }
  if (full) {
    dirty.fill(1);
  }
  return nullptr;
}

static const char *refresh_tile(const MaterialPaintData &stack,
                            const StringRef role,
                            const int tile,
                            const int block,
                            const float strength,
                            Image &image,
                            ImBuf &buffer,
                            const bool create,
                            int &r_changed_blocks,
                            const bool managed)
{
  using Kind = imbuf::partial_update::Changes::Kind;
  const int size = stack.resolution;
  r_changed_blocks = 0;
  if (block < 1 || block > size || size > 8192 || buffer.x != size || buffer.y != size ||
      !buffer.float_data() || buffer.channels != 4)
  {
    return "Invalid preview dimensions";
  }
  if (const char *error = validate(stack)) {
    return error;
  }
  auto &cache = image.runtime->paint_preview;
  if (cache && managed != cache->managed) {
    return "Cannot change ownership of a paint preview";
  }
  if (!managed && !create && (!cache || image.id.us || BKE_image_is_dirty(&image) ||
                              image.source != IMA_SRC_GENERATED))
  {
    return "Only unused, unedited native previews can be refreshed";
  }
  IMB_partial_update_flush(&buffer);
  /* A diagnostic image holds one tile at a time. Live UDIMs have one buffer per tile. */
  const int slot = managed ? tile : 0;
  TilePreview *state = cache ? cache->tiles.lookup_ptr(slot) : nullptr;
  if (!create && state && IMB_partial_update_collect(&buffer, state->revision).kind != Kind::None) {
    return "Preview was edited or replaced";
  }
  std::string key = settings_key(stack, role, tile, strength);
  bool full = create || !state || state->settings != key;
  const int side = (size + block - 1) / block;
  Array<uint8_t> dirty;
  if (const char *error = dirty_blocks(stack, role, tile, block, &image, state, full, dirty)) {
    return error;
  }
  r_changed_blocks = std::count(dirty.begin(), dirty.end(), uint8_t(1));
  if (r_changed_blocks == 0) {
    return nullptr;
  }
  MutableSpan<float4> pixels(reinterpret_cast<float4 *>(buffer.float_data_for_write()),
                             int64_t(size) * size);
  if (const char *error = evaluate_impl(stack, role, tile, block, pixels, strength, dirty,
                                        managed && !color_channel(role))) {
    return error;
  }
  if (full) {
    IMB_partial_update_mark_full(&buffer);
  }
  else {
    for (const int64_t i : dirty.index_range()) {
      if (dirty[i]) {
        const int x = (i % side) * block;
        const int y = (i / side) * block;
        IMB_partial_update_mark_region(&buffer, {x, std::min(x + block, size),
                                                 y, std::min(y + block, size)});
      }
    }
  }
  IMB_partial_update_flush(&buffer);
  if (!cache) {
    cache = std::make_shared<PreviewState>();
    cache->managed = managed;
  }
  cache->needs_pack |= managed;
  state = &cache->tiles.lookup_or_add_default(slot);
  state->settings = std::move(key);
  state->revision = IMB_partial_update_changeset_id_current();
  return nullptr;
}

const char *refresh_preview(const MaterialPaintData &stack,
                            StringRef role,
                            int tile,
                            int block,
                            float strength,
                            Image &image,
                            ImBuf &buffer,
                            bool create,
                            int &r_changed_blocks)
{
  return refresh_tile(stack, role, tile, block, strength, image, buffer, create, r_changed_blocks, false);
}

static int marker(const IDProperty *props, const char *name)
{
  return props ? IDP_group_lookup_int(*props, name).value_or(0) : 0;
}

static constexpr int shader_count = int(std::size(shader_channels));
using LiveImages = std::array<Image *, shader_count>;

static const char *live_images(Material &material, LiveImages &outputs)
{
  const MaterialPaintData &stack = material.native_paint;
  if (!stack.version || !BLI_thread_is_main() || !material.nodetree || !ID_IS_EDITABLE(&material) ||
      ID_IS_OVERRIDE_LIBRARY(&material))
  {
    return nullptr;
  }
  const int token = marker(material.id.properties, live_tag);
  if (!token) {
    return nullptr;
  }
  int count = 0;
  for (const bNode &node : material.nodetree->nodes) {
    const int role = marker(node.prop, output_tag);
    if (!role || !node.is_type("ShaderNodeTexImage"_ustr)) {
      continue;
    }
    if (role < 1 || role > shader_count || outputs[role - 1] || !node.id || GS(node.id->name) != ID_IM ||
        marker(node.id->properties, output_tag) != role ||
        marker(node.id->properties, live_tag) != token)
    {
      return "Live paint connection changed";
    }
    Image *image = id_cast<Image *>(node.id);
    if (image->id.us != 1 || !ID_IS_EDITABLE(image) || ID_IS_OVERRIDE_LIBRARY(image) ||
        BKE_image_is_dirty(image) || !BKE_image_has_packedfile(image))
    {
      return "Live paint image was edited or shared";
    }
    outputs[role - 1] = image;
    count++;
  }
  if (!outputs[0] || !outputs[1] || !outputs[2]) {
    outputs[0] = nullptr;
    return count ? "Missing live paint output" : nullptr;
  }
  for (const PaintStackItem &item : stack.items) {
    if (item.image && Span<Image *>(outputs).contains(item.image)) {
      return "Live outputs cannot be paint sources";
    }
  }
  return nullptr;
}

/* Live color has the same premultiplied representation as the reference evaluator.
 * Scalar live images are straight and must be recomputed to avoid rounding changes.
 * Never modify the published image when exporting an uncommitted source edit. */
const char *evaluate_delivery(Material &material,
                              const StringRef role,
                              const int tile,
                              MutableSpan<float4> output,
                              const float strength)
{
  const MaterialPaintData &stack = material.native_paint;
  const int size = stack.resolution;
  const int block = std::min(size, 128);
  LiveImages outputs{};
  if (role != "color" || size < 1 || size > 8192 || output.size() != int64_t(size) * size ||
      validate(stack) || live_images(material, outputs) || !outputs[0])
  {
    return evaluate(stack, role, tile, block, output, strength);
  }
  Image &image = *outputs[0];
  const auto &cache = image.runtime->paint_preview;
  const TilePreview *state = cache && cache->managed ? cache->tiles.lookup_ptr(tile) : nullptr;
  if (!state || state->settings != settings_key(stack, role, tile, 4)) {
    return evaluate(stack, role, tile, block, output, strength);
  }
  ImageUser user{};
  BKE_imageuser_default(&user);
  user.tile = tile;
  ImBuf *buf = BKE_image_acquire_ibuf(&image, &user, nullptr);
  bool full = true;
  if (buf && buf->float_data() && buf->x == size && buf->y == size && buf->channels == 4) {
    IMB_partial_update_flush(buf);
    if (IMB_partial_update_collect(buf, state->revision).kind ==
        imbuf::partial_update::Changes::Kind::None)
    {
      output.copy_from({reinterpret_cast<const float4 *>(buf->float_data()), output.size()});
      full = false;
    }
  }
  BKE_image_release_ibuf(&image, buf, nullptr);
  if (full) {
    return evaluate(stack, role, tile, block, output, strength);
  }
  Array<uint8_t> dirty;
  if (const char *error = dirty_blocks(stack, role, tile, block, &image, state, full, dirty)) {
    return error;
  }
  if (!dirty.as_span().contains(1)) {
    return nullptr;
  }
  return evaluate_impl(stack, role, tile, block, output, strength, dirty);
}

static const char *refresh_live_stack(Material &material,
                                      const MaterialPaintData &stack,
                                      const bool pack)
{
  LiveImages outputs{};
  if (const char *error = live_images(material, outputs)) {
    return error;
  }
  if (!outputs[0]) {
    return nullptr;
  }
  for (int i = 0; i < shader_count; i++) {
    if (!outputs[i]) {
      continue;
    }
    Image &image = *outputs[i];
    bool changed = false;
    for (const ImageTile &tile : image.tiles) {
      ImageUser user{};
      BKE_imageuser_default(&user);
      user.tile = tile.tile_number;
      ImBuf *buf = BKE_image_acquire_ibuf(&image, &user, nullptr);
      if (!buf) {
        return "Unavailable live output tile";
      }
      int blocks = 0;
      const char *error = refresh_tile(stack, shader_channels[i].evaluation, user.tile, std::min(stack.resolution, 128),
                                       4, image, *buf, false, blocks, true);
      BKE_image_release_ibuf(&image, buf, nullptr);
      if (error) {
        return error;
      }
      changed |= blocks > 0;
    }
    if (changed) {
      DEG_id_tag_update(&image.id, ID_RECALC_SOURCE);
    }
    if (pack && image.runtime->paint_preview && image.runtime->paint_preview->needs_pack) {
      if (!BKE_image_memorypack(&image)) {
        return "Cannot pack updated live paint image";
      }
      image.runtime->paint_preview->needs_pack = false;
    }
  }
  return nullptr;
}

Image *live_output(const Material &material, const int channel)
{
  if (!material.nodetree || !material.native_paint.version ||
      !marker(material.id.properties, live_tag))
  {
    return nullptr;
  }
  for (const bNode &node : material.nodetree->nodes) {
    if (marker(node.prop, output_tag) == channel && node.id && GS(node.id->name) == ID_IM) {
      return id_cast<Image *>(node.id);
    }
  }
  return nullptr;
}

const char *refresh_layer_view(const MaterialPaintData &stack,
                               const PaintStackItem &layer,
                               const int tile,
                               LayerView &view,
                               rcti &r_changed)
{
  r_changed = {0, 0, 0, 0};
  if (const char *error = validate(stack)) {
    return error;
  }
  const int size = stack.resolution;
  const int64_t count = int64_t(size) * size;
  const TilePreview state{settings_key(stack, layer.uid, tile, 0), view.revision};
  bool full = view.pixels.size() != count || state.settings != view.settings;
  const int block = std::min(size, 128);
  Array<uint8_t> dirty;
  if (const char *error = dirty_blocks(
          stack, "coverage", tile, block, nullptr, &state, full, dirty))
  {
    return error;
  }
  if (!dirty.as_span().contains(1)) {
    return nullptr;
  }
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  int64_t budget = 2LL << 30;
  EffectCompiler compiler{stack, tile, pool.get(), budget, {}, {}};
  if (view.pixels.size() != count) {
    view.pixels.reinitialize(count);
  }
  if (const char *error = compiler.shown(layer, block, dirty, view.pixels)) {
    /* Part of the pixels may have changed. */
    view.settings.clear();
    return error;
  }
  view.settings = state.settings;
  view.revision = IMB_partial_update_changeset_id_current();
  const int side = (size + block - 1) / block;
  r_changed = {size, 0, size, 0};
  for (const int i : dirty.index_range()) {
    if (dirty[i]) {
      const int x = (i % side) * block, y = (i / side) * block;
      r_changed.xmin = std::min(r_changed.xmin, x);
      r_changed.ymin = std::min(r_changed.ymin, y);
      r_changed.xmax = std::max(r_changed.xmax, std::min(x + block, size));
      r_changed.ymax = std::max(r_changed.ymax, std::min(y + block, size));
    }
  }
  return nullptr;
}

const char *refresh_live(Material &material, const bool pack)
{
  return refresh_live_stack(material, material.native_paint, pack);
}

void refresh_animated(Main &main, const Depsgraph &depsgraph)
{
  if (!BLI_thread_is_main() || !DEG_id_type_updated(&depsgraph, ID_MA)) {
    return;
  }
  for (Material &material : main.materials) {
    if (!material.native_paint.version || !material.adt || !marker(material.id.properties, live_tag)) {
      continue;
    }
    const Material *evaluated = DEG_get_evaluated(&depsgraph, &material);
    if (evaluated && evaluated != &material) {
      refresh_live_stack(material, evaluated->native_paint, false);
    }
  }
}

void refresh_live(Main &main, const Set<Image *> &changed)
{
  if (changed.is_empty()) {
    return;
  }
  for (Material &material : main.materials) {
    if (!material.native_paint.version || !marker(material.id.properties, live_tag)) {
      continue;
    }
    for (const PaintStackItem &item : material.native_paint.items) {
      if (item.image && changed.contains(item.image)) {
        refresh_live(material);
        break;
      }
    }
  }
}

void refresh_live_after_undo(Main &main)
{
  const auto reread = [](const ID &id) {
    return (id.tag & (ID_TAG_UNDO_OLD_ID_REUSED_UNCHANGED | ID_TAG_UNDO_OLD_ID_REUSED_NOUNDO)) == 0;
  };
  for (Material &material : main.materials) {
    if (!material.native_paint.version || !marker(material.id.properties, live_tag)) {
      continue;
    }
    LiveImages outputs{};
    if (live_images(material, outputs) || !outputs[0]) {
      continue;
    }
    bool stale = reread(material.id);
    for (const Image *image : outputs) {
      stale |= image && reread(image->id);
    }
    for (const PaintStackItem &item : material.native_paint.items) {
      stale |= item.image && reread(item.image->id);
    }
    if (stale) {
      refresh_live(material);
    }
  }
}

struct Snapshot {
  std::string settings;
  std::string role;
  int tile;
  int size;
  imbuf::ChangesetID revision;
  Vector<Pass> passes;
  Vector<Array<float, 0>> floats;
  Vector<Array<uint8_t, 0>> bytes;
  Array<float4> output;
  Array<uint8_t> dirty;
  imbuf::ChangesetID destination_revision = -1;
  uint32_t destination_uid = 0;
  int64_t pixel_bytes = 0;
};

const char *snapshot_create(const MaterialPaintData &stack,
                            const StringRef role,
                            const int tile,
                            const int64_t budget,
                            std::shared_ptr<Snapshot> &result)
{
  if (const char *error = validate(stack)) {
    return error;
  }
  const int size = stack.resolution;
  if (size < 1 || size > 8192) {
    return "Invalid snapshot dimensions";
  }
  const int64_t count = int64_t(size) * size;
  /* Include a second output buffer for main-thread publication. */
  int64_t remaining = budget - count * int64_t(sizeof(float4)) * 2;
  if (remaining < 0) {
    return "Paint output exceeds the job memory budget";
  }
  auto snapshot = std::make_shared<Snapshot>();
  snapshot->size = size;
  snapshot->role = role;
  snapshot->tile = tile;
  snapshot->settings = settings_key(stack, role, tile, 0);
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  if (const char *error = compile_passes(stack, role, tile, pool.get(), snapshot->passes, &remaining)) {
    return error;
  }
  for (Pass &pass : snapshot->passes) {
    for (Plane *plane : {&pass.source, &pass.mask, &pass.pigment_image, &pass.pattern.baked, &pass.pattern.coords,
                         &pass.pattern.normals, &pass.pattern.flow, &pass.pattern.controls,
                         &pass.pattern.image.plane, &pass.coverage.image.plane, &pass.local_mask, &pass.coverage.baked, &pass.coverage.coords,
                         &pass.coverage.normals, &pass.coverage.flow, &pass.coverage.controls}) {
      if (plane->empty()) {
        continue;
      }
      int64_t elements = count;
      for (const ImageSignal *signal : {&pass.pattern.image, &pass.coverage.image}) {
        if (plane == &signal->plane) {
          elements = int64_t(signal->width) * signal->height;
        }
      }
      remaining -= elements * (plane->floats ? 16 : 4);
      if (remaining < 0) {
        return "Paint sources exceed the job memory budget";
      }
      if (plane->floats) {
        snapshot->floats.append(Array<float, 0>(Span<float>(plane->floats, elements * 4)));
        *plane = {snapshot->floats.last().data(), nullptr};
      }
      else {
        snapshot->bytes.append(Array<uint8_t, 0>(Span<uint8_t>(plane->bytes, elements * 4)));
        *plane = {nullptr, snapshot->bytes.last().data()};
      }
    }
  }
  for (const PaintStackItem &item : stack.items) {
    if (item.image) {
      ImageUser user{};
      BKE_imageuser_default(&user);
      user.tile = tile;
      ImBuf *buf = BKE_image_pool_acquire_ibuf(item.image, &user, pool.get());
      if (!buf) {
        return "Missing paint snapshot source";
      }
      IMB_partial_update_flush(buf);
    }
  }
  snapshot->revision = IMB_partial_update_changeset_id_current();
  snapshot->output.reinitialize(count);
  snapshot->pixel_bytes = budget - remaining;
  result = std::move(snapshot);
  return nullptr;
}

const char *snapshot_live(Material &material,
                          const int tile,
                          int64_t budget,
                          Vector<std::shared_ptr<Snapshot>> &jobs)
{
  LiveImages outputs{};
  if (const char *error = live_images(material, outputs)) {
    return error;
  }
  if (!outputs[0]) {
    return "Enable live paint before scheduling a refresh";
  }
  const MaterialPaintData &stack = material.native_paint;
  ImageUser user{};
  BKE_imageuser_default(&user);
  user.tile = tile;
  /* Include the decoded input tiles once. Each channel separately reserves its
   * private copies, effect intermediates, result and publication buffer. */
  Set<Image *> sources;
  for (const PaintStackItem &item : stack.items) {
    if (!item.image || !sources.add(item.image)) {
      continue;
    }
    ImBuf *buf = BKE_image_acquire_ibuf(item.image, &user, nullptr);
    if (!buf) {
      return "Cannot decode paint source";
    }
    budget -= int64_t(buf->x) * buf->y * ((buf->float_data() ? 16 : 0) + (buf->byte_data() ? 4 : 0));
    BKE_image_release_ibuf(item.image, buf, nullptr);
    if (budget < 0) {
      return "Decoded sources exceed the job memory budget";
    }
  }
  for (int i = 0; i < shader_count; i++) {
    if (!outputs[i]) {
      continue;
    }
    Image &image = *outputs[i];
    const ImageTile *target = BKE_image_get_tile(&image, tile);
    if (!target || target->tile_number != tile) {
      return "Missing live output tile";
    }
    std::shared_ptr<Snapshot> snapshot;
    if (const char *error = snapshot_create(stack, shader_channels[i].evaluation, tile, budget, snapshot)) {
      return error;
    }
    budget -= snapshot->pixel_bytes;
    snapshot->destination_uid = image.id.session_uid;
    const auto &cache = image.runtime->paint_preview;
    const TilePreview *state = cache && cache->managed ? cache->tiles.lookup_ptr(tile) : nullptr;
    if (state && state->settings == settings_key(stack, shader_channels[i].evaluation, tile, 4)) {
      bool full = false;
      if (const char *error = dirty_blocks(
              stack, shader_channels[i].evaluation, tile, 128, &image, state, full, snapshot->dirty))
      {
        return error;
      }
      snapshot->destination_revision = state->revision;
    }
    jobs.append(std::move(snapshot));
  }
  return nullptr;
}

bool publish_live(Material &material, const Span<std::shared_ptr<Snapshot>> jobs)
{
  LiveImages outputs{};
  if (live_images(material, outputs) || !outputs[0]) {
    return false;
  }
  Vector<int, shader_count> indices;
  for (int i = 0; i < shader_count; i++) {
    if (outputs[i]) {
      indices.append(i);
    }
  }
  if (jobs.size() != indices.size()) {
    return false;
  }
  /* The main thread acquires and validates all buffers before changing any of them. */
  const MaterialPaintData &stack = material.native_paint;
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool(BKE_image_pool_new(),
                                                                  BKE_image_pool_free);
  ImBuf *buffers[shader_count] = {};
  for (const int64_t i : jobs.index_range()) {
    const Snapshot &job = *jobs[i];
    Image &image = *outputs[indices[i]];
    if (job.destination_uid != image.id.session_uid || job.role != shader_channels[indices[i]].evaluation ||
        !snapshot_current(job, stack))
    {
      return false;
    }
    ImageUser user{};
    BKE_imageuser_default(&user);
    user.tile = job.tile;
    ImBuf *buffer = BKE_image_pool_acquire_ibuf(&image, &user, pool.get());
    if (!buffer || buffer->x != job.size || buffer->y != job.size || !buffer->float_data() ||
        buffer->channels != 4)
    {
      return false;
    }
    IMB_partial_update_flush(buffer);
    const auto &cache = image.runtime->paint_preview;
    const TilePreview *state = cache ? cache->tiles.lookup_ptr(job.tile) : nullptr;
    if ((cache && !cache->managed) ||
        (!job.dirty.is_empty() && (!state || state->revision != job.destination_revision)) ||
        IMB_partial_update_collect(buffer, state ? state->revision : job.revision).kind !=
            imbuf::partial_update::Changes::Kind::None)
    {
      return false;
    }
    buffers[i] = buffer;
  }
  for (const int64_t i : jobs.index_range()) {
    const Snapshot &job = *jobs[i];
    Image &image = *outputs[indices[i]];
    ImBuf &buffer = *buffers[i];
    if (job.dirty.is_empty()) {
      memcpy(buffer.float_data_for_write(), job.output.data(), job.output.as_span().size_in_bytes());
      IMB_partial_update_mark_full(&buffer);
    }
    else {
      if (!job.dirty.as_span().contains(1)) {
        continue;
      }
      constexpr int block = 128;
      const int side = (job.size + block - 1) / block;
      float *dst = buffer.float_data_for_write();
      for (const int64_t index : job.dirty.index_range()) {
        if (!job.dirty[index]) {
          continue;
        }
        const int x = index % side * block;
        const int y = index / side * block;
        const int xmax = std::min(x + block, job.size);
        const int ymax = std::min(y + block, job.size);
        for (int row = y; row < ymax; row++) {
          const int offset = row * job.size + x;
          memcpy(dst + 4 * offset, job.output.data() + offset, (xmax - x) * sizeof(float4));
        }
        IMB_partial_update_mark_region(&buffer, {x, xmax, y, ymax});
      }
    }
    IMB_partial_update_flush(&buffer);
    auto &cache = image.runtime->paint_preview;
    if (!cache) {
      cache = std::make_shared<PreviewState>();
    }
    cache->managed = true;
    cache->needs_pack = true;
    TilePreview &state = cache->tiles.lookup_or_add_default(job.tile);
    state.settings = settings_key(stack, job.role, job.tile, 4);
    state.revision = IMB_partial_update_changeset_id_current();
    DEG_id_tag_update(&image.id, ID_RECALC_SOURCE);
  }
  return true;
}

bool render_snapshot(Snapshot &snapshot, const int2 focus, const FunctionRef<bool()> stop)
{
  const int size = snapshot.size;
  constexpr int block = 128;
  const int side = (size + block - 1) / block;
  Vector<int2> order;
  for (int y = 0; y < side; y++) {
    for (int x = 0; x < side; x++) {
      if (snapshot.dirty.is_empty() || snapshot.dirty[y * side + x]) {
        order.append(int2(x, y) * block);
      }
    }
  }
  std::stable_sort(order.begin(), order.end(), [&](const int2 a, const int2 b) {
    return math::distance_squared(a + block / 2, focus) <
           math::distance_squared(b + block / 2, focus);
  });
  const bool color = color_channel(snapshot.role);
  const bool height = snapshot.role == "height";
  for (const int2 start : order) {
    if (stop()) {
      return false;
    }
    for (int y = start.y; y < std::min(start.y + block, size); y++) {
      for (int x = start.x; x < std::min(start.x + block, size); x++) {
        const int64_t pixel = int64_t(y) * size + x;
        float4 value = composite_pixel(snapshot.passes, pixel, color, height);
        if (snapshot.destination_uid && !color && value.w > 0) {
          value = float4(value.xyz() / value.w, value.w);
        }
        snapshot.output[pixel] = value;
      }
    }
  }
  return !stop();
}

bool snapshot_current(const Snapshot &snapshot, const MaterialPaintData &stack)
{
  if (validate(stack) || snapshot.settings != settings_key(stack, snapshot.role, snapshot.tile, 0)) {
    return false;
  }
  for (const PaintStackItem &item : stack.items) {
    if (!item.image) {
      continue;
    }
    ImageUser user{};
    BKE_imageuser_default(&user);
    user.tile = snapshot.tile;
    ImBuf *buffer = BKE_image_acquire_ibuf(item.image, &user, nullptr);
    if (!buffer) {
      return false;
    }
    IMB_partial_update_flush(buffer);
    const auto changes = IMB_partial_update_collect(buffer, snapshot.revision);
    BKE_image_release_ibuf(item.image, buffer, nullptr);
    if (changes.kind != imbuf::partial_update::Changes::Kind::None) {
      return false;
    }
  }
  return true;
}

Span<float4> snapshot_pixels(const Snapshot &snapshot)
{
  return snapshot.output;
}

Vector<int> tile_numbers(const MaterialPaintData &stack)
{
  Set<int> numbers;
  for (const PaintStackItem &item : stack.items) {
    if (item.image && item.image->source == IMA_SRC_TILED) {
      for (const ImageTile &tile : item.image->tiles) {
        numbers.add(tile.tile_number);
      }
    }
  }
  if (numbers.is_empty()) {
    numbers.add(1001);
  }
  Vector<int> result(numbers.begin(), numbers.end());
  std::sort(result.begin(), result.end());
  return result;
}

const char *create_canvas(Main &main,
                          const MaterialPaintData &input,
                          const char *name,
                          const bool floating,
                          const bool data,
                          const float initial[4],
                          Image *&image,
                          const Span<int> tiles)
{
  image = nullptr;
  if (input.resolution < 1 || input.resolution > 8192) {
    return "Invalid output dimensions";
  }
  Set<int> numbers;
  bool tiled = false;
  for (const PaintStackItem &item : input.items) {
    if (item.image && BKE_image_is_multiview(item.image)) {
      return "Cannot create canvases for multi-view stacks";
    }
    if (item.image && item.image->source == IMA_SRC_TILED) {
      tiled = true;
      for (const ImageTile &tile : item.image->tiles) {
        numbers.add(tile.tile_number);
      }
    }
  }
  if (!tiles.is_empty()) {
    numbers.clear();
    numbers.add_multiple(tiles);
    tiled = numbers.size() > 1 || !numbers.contains(1001);
  }
  else if (!tiled) {
    numbers.add(1001);
  }
  if (numbers.is_empty()) {
    return "No paint tiles available";
  }
  const int base_tile = *std::min_element(numbers.begin(), numbers.end());
  const int size = input.resolution;
  image = BKE_image_add_generated(&main, size, size, name, 32, floating, IMA_GENTYPE_BLANK,
                                  initial, false, data, tiled);
  if (!image) {
    return "Cannot allocate paint canvas";
  }
  if (tiled) {
    char uid[37];
    BLI_uuid_format(uid, BLI_uuid_generate_random());
    BLI_snprintf(image->filepath,
                 sizeof(image->filepath),
                 "//paint/%s.<UDIM>.%s",
                 uid,
                 floating ? "exr" : "png");
    if (base_tile != 1001) {
      BKE_image_reassign_tile(image, image->tiles.first(), base_tile);
    }
  }
  for (const int number : numbers) {
    if (number == base_tile) {
      continue;
    }
    ImageTile *tile = BKE_image_add_tile(image, number, nullptr);
    if (!tile) {
      return "Cannot create paint tile";
    }
    tile->gen_x = tile->gen_y = size;
    tile->gen_type = IMA_GENTYPE_BLANK;
    tile->gen_depth = 32;
    tile->gen_flag = floating ? IMA_GEN_FLOAT | IMA_GEN_TILE : IMA_GEN_TILE;
    std::copy_n(initial, 4, tile->gen_color);
    if (!BKE_image_fill_tile(image, tile)) {
      return "Cannot fill paint tile";
    }
  }
  return nullptr;
}

const char *bake_output(Main &main,
                        const MaterialPaintData &input,
                        const char *role,
                        const char *name,
                        Image *&image)
{
  const bool color = color_channel(role);
  const float clear[4] = {};
  if (const char *error = create_canvas(main, input, name, true, !color, clear, image)) {
    return error;
  }
  image->alpha_mode = color ? IMA_ALPHA_PREMUL : IMA_ALPHA_CHANNEL_PACKED;
  const int size = input.resolution;
  ImageUser user{};
  BKE_imageuser_default(&user);
  for (const ImageTile &tile : image->tiles) {
    const int number = tile.tile_number;
    user.tile = number;
    ImBuf *buf = BKE_image_acquire_ibuf(image, &user, nullptr);
    if (!buf || !buf->float_data() || buf->x != size || buf->y != size) {
      BKE_image_release_ibuf(image, buf, nullptr);
      return "Cannot write paint canvas";
    }
    MutableSpan<float4> pixels(reinterpret_cast<float4 *>(buf->float_data_for_write()),
                               int64_t(size) * size);
    const char *error = evaluate(input, role, number, std::min(size, 128), pixels);
    if (!error && !color) {
      /* Data planes store their straight scalar separately from coverage. */
      for (float4 &pixel : pixels) {
        if (pixel.w > 0) {
          pixel = float4(pixel.xyz() / pixel.w, pixel.w);
        }
      }
    }
    BKE_image_release_ibuf(image, buf, nullptr);
    if (error) {
      return error;
    }
  }
  return nullptr;
}

}  // namespace blender::bke::material_paint
