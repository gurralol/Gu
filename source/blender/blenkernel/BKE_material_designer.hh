/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>

#include "BKE_material_brushwork.hh"
#include "BKE_material_fields.hh"
#include "BKE_material_motifs.hh"
#include "BLI_array.hh"
#include "BLI_math_vector.hh"
#include "BLI_span.hh"
#include "BLI_task.hh"

namespace blender::bke::material_designer {

/* One register per instruction. Ports of vector operations share the same
 * register, with the scalar result in W. No pointers to the authoring graph. */
enum class Op {
  Constant, UV, Add, Subtract, Multiply, Divide, Power, Min, Max, Modulo, Fract, Abs,
  Sin, Cos, Sqrt, Floor, Ceil, Clamp, Remap, Greater, Less, Equal, NotEqual, VectorAdd,
  VectorSubtract, VectorMultiply, Cross, Dot, Normalize, Length, ScalarPort,
  Noise, Directional, Fractal, Clouds, Grunge, Cells, CellEdge, CellID, Pattern,
  Gray, Ramp, Curve, Gradient, SelectColor, Swatch, Hue, Adjust, Image, Component, Combine, SetAlpha, Blend, MaskCombine,
  HeightWeight, Crossfade, WeatherWeight, Weather, Affine, Polar, Mapped, NormalBlend, Shape, ShapeMask, Motif,
  Edge, Relief, HeightNormal, Curvature, HeightAO,
  Gaussian, Sharpen, HighPass, Cavity, DirectionalBlur, SlopeBlur,
  Warp, DirectionalWarp, VectorWarp, Displace, Swirl,
  Distance, Inside, Outside, Dilate, Erode, Outline, Bevel, Components, Flood,
  IslandRandom, IslandBounds, IslandCentroid, IslandGradient, IslandColor, Histogram, Grid,
  PaintTones, PaintMarks, PaintDetail, PaintPalette, PaintFinish, PaintFibers, PaintLight, PaintPreset, Count
};

struct Instruction {
  Op op;
  int a, b, c;
  float4 params;
};
struct Field {
  int width, height, components;
  Array<float> pixels;
  bool ids = false;

  float4 read(const int pixel) const
  {
    const float *data = &pixels[pixel * components];
    if (components == 1) {
      return float4(data[0]);
    }
    return components == 3 ? float4(float3(data), 0) : float4(data);
  }

  float4 mapped(const float2 uv, const bool repeat, const bool nearest) const
  {
    const float2 xy = uv * float2(width, height) - (nearest ? 0.0f : .5f);
    if (!std::isfinite(xy.x) || !std::isfinite(xy.y)) {
      return float4(NAN);
    }
    const float2 base = math::floor(xy);
    const float2 f = xy - base;
    const auto address = [&](float value, int size) {
      return repeat ? material_fields::wrap(int(std::fmod(value, float(size))), size) :
                      int(std::clamp(value, 0.0f, float(size - 1)));
    };
    const int x = address(base.x, width), y = address(base.y, height);
    if (nearest) {
      return read(y * width + x);
    }
    const int right = repeat ? (x + 1) % width : address(base.x + 1, width);
    const int top = repeat ? (y + 1) % height : address(base.y + 1, height);
    const auto row = [&](int j) {
      const float4 left = read(j * width + x);
      return left + (read(j * width + right) - left) * f.x;
    };
    const float4 bottom = row(y);
    return bottom + (row(top) - bottom) * f.y;
  }

  float4 sample(const int2 pixel, const int2 extent, const bool repeat, const bool nearest) const
  {
    if (extent == int2(width, height)) {
      return read(pixel.y * width + pixel.x);
    }
    const double2 coord = (double2(pixel) + .5) * (double2(width, height) / double2(extent));
    if (nearest) {
      return read(int(coord.y) * width + int(coord.x));
    }
    const int2 base(math::floor(coord - .5));
    const float2 f(coord - .5 - double2(base));
    const auto at = [&](int x, int y) {
      x = repeat ? material_fields::wrap(x, width) : std::clamp(x, 0, width - 1);
      y = repeat ? material_fields::wrap(y, height) : std::clamp(y, 0, height - 1);
      return read(y * width + x);
    };
    const auto row = [&](int y) {
      return at(base.x, y) * (1 - f.x) + at(base.x + 1, y) * f.x;
    };
    return row(base.y) * (1 - f.y) + row(base.y + 1) * f.y;
  }
};

inline float3 normalized(const float3 value)
{
  const float length = math::length(value);
  return length < 1e-8f ? float3(NAN) : value / length;
}

inline float4 derivative(const Field &field, const Instruction &op, const int2 xy)
{
  const float4 p = op.params;
  const auto read = [&](const int dx, const int dy) {
    const auto bound = [&](int i, int size) {
      return p.y ? material_fields::wrap(i, size) : std::clamp(i, 0, size - 1);
    };
    return field.read(bound(xy.y + dy, field.height) * field.width + bound(xy.x + dx, field.width));
  };
  if (op.op == Op::HeightAO) {
    const int radius = int(p.w);
    const float center = read(0, 0).x;
    float visibility = 1;
    for (const int2 dir : {int2(1, 0), int2(1, 1), int2(0, 1), int2(-1, 1),
                           int2(-1, 0), int2(-1, -1), int2(0, -1), int2(1, -1)})
    {
      float horizon = 0;
      const float scale = p.z / math::length(float2(dir));
      for (int d = 1;; d = std::min(radius, d * 2)) {
        const float slope = (read(dir.x * d, dir.y * d).x - center) * (scale / d);
        horizon = std::max(horizon, slope);
        if (d == radius) {
          break;
        }
      }
      visibility -= .125f * horizon / std::hypot(1.0f, horizon);
    }
    return float4(std::max(0.0f, visibility));
  }
  if (op.op == Op::Curvature) {
    const auto normal = [&](int x, int y) { return normalized(read(x, y).xyz() * 2 - 1); };
    const float divergence = normal(1, 0).x - normal(-1, 0).x +
                             (normal(0, 1).y - normal(0, -1).y) * p.w;
    return float4(std::clamp(.5f + .25f * p.z * divergence, 0.0f, 1.0f));
  }
  const float x = .5f * (read(1, 0).x - read(-1, 0).x);
  const float y = .5f * (read(0, 1).x - read(0, -1).x);
  if (op.op == Op::Edge) {
    return float4(std::clamp(p.z * std::hypot(x, y), 0.0f, 1.0f));
  }
  if (op.op == Op::Relief) {
    return float4(p.z * x + p.w * y);
  }
  return float4(normalized(float3(-x * p.z, -y * p.z * p.w, 1)) * .5f + .5f, 1);
}

struct Output {
  int index, components;
  MutableSpan<float> data;
};

enum class Primitive { Rectangle, Ellipse, Polygon, Star, Capsule };

inline float distance(const Primitive kind, float x, float y, float w, float h,
                      float radius, float sides, float inner)
{
  const float size = std::min(w, h);
  if (kind == Primitive::Rectangle) {
    const float r = std::min(radius, size);
    const float a = std::abs(x) - (w - r), b = std::abs(y) - (h - r);
    return std::hypot(std::max(a, 0.0f), std::max(b, 0.0f)) + std::min(std::max(a, b), 0.0f) - r;
  }
  if (kind == Primitive::Capsule) {
    return std::hypot(x - std::clamp(x, size - w, w - size),
                      y - std::clamp(y, size - h, h - size)) - size;
  }
  const float radial = std::hypot(x / w, y / h);
  if (kind == Primitive::Ellipse) {
    const float gradient = std::hypot(x / (w * w), y / (h * h));
    return (radial - 1) * (gradient > 0 ? radial / gradient : size);
  }
  const float step = float(M_PI / sides);
  float sector = std::fmod(std::atan2(y / h, x / w) + step, 2 * step);
  const float angle = std::abs((sector < 0 ? sector + 2 * step : sector) - step);
  const float ratio = kind == Primitive::Polygon ? std::cos(step) : inner;
  const float u = radial * std::cos(angle) - 1, v = radial * std::sin(angle);
  const float du = ratio * std::cos(step) - 1, dv = ratio * std::sin(step);
  const float t = std::clamp((u * du + v * dv) / (du * du + dv * dv), 0.0f, 1.0f);
  return std::copysign(std::hypot(u - t * du, v - t * dv), u * dv - v * du) * size;
}

inline float4 execute(const Instruction &inst, const float4 a, const float4 b,
                      const float4 c, const float2 uv, const int2 pixel, material_fields::GradientCache &gradients)
{
  const float4 p = inst.params;
  const float x = a.x, y = b.x;
  switch (inst.op) {
    case Op::Motif: return float4(motif(uv, a.x, p, b));
    case Op::Shape: {
      const float dx = pixel.x + a.x, dy = pixel.y + a.y;
      return float4(distance(Primitive(int(p.x)), b.x * dx + b.y * dy, b.x * dy - b.y * dx,
                             a.z, a.w, b.z, b.w, p.y) / p.z);
    }
    case Op::ShapeMask: return float4(std::clamp(.5f - a.x * p.x, 0.0f, 1.0f));
    case Op::NormalBlend: {
      const float3 sign(1, p.y, 1);
      const float3 base = normalized((a.xyz() * 2 - 1) * sign);
      const float3 detail = normalized((b.xyz() * 2 - 1) * sign);
      const float3 mixed = material_fields::reorient(base, detail);
      const float mask = std::clamp(c.x * p.x, 0.0f, 1.0f);
      return float4(normalized(base * (1 - mask) + mixed * mask) * sign * .5f + .5f, 1);
    }
    case Op::Affine: {
      const float x = (uv.x - .5f - a.x) * b.x;
      const float y = (uv.y - .5f - a.y) * b.y;
      const float j = p.x * y - p.y * x;
      const float i = p.x * x + p.y * y - p.z * j;
      return float4(i / a.z + .5f, j / a.w + .5f, 0, 0);
    }
    case Op::Polar: {
      constexpr float tau = 6.283185307179586f;
      if (p.w) {
        const float angle = uv.x * tau;
        return float4(.5f + uv.y * std::cos(angle) * p.z / p.x,
                      .5f + uv.y * std::sin(angle) * p.z / p.y, 0, 0);
      }
      const float x = (uv.x - .5f) * p.x, y = (uv.y - .5f) * p.y;
      const float u = std::atan2(y, x) / tau;
      return float4(u - std::floor(u), std::hypot(x, y) / p.z, 0, 0);
    }
    case Op::HeightWeight: {
      const float mask = std::clamp(c.x, 0.0f, 1.0f);
      const float height = y - x + p.y;
      return float4(std::clamp(mask + mask * (1 - mask) * height * p.x, 0.0f, 1.0f));
    }
    case Op::Crossfade: {
      const float4 value = a * (1 - c.x) + b * c.x;
      if (p.x) {
        const float3 axis = value.xyz() * 2 - 1;
        const float length = math::length(axis);
        return length < 1e-8f ? float4(NAN) : float4(axis / length * .5f + .5f, 1);
      }
      return value;
    }
    case Op::WeatherWeight: return float4(std::clamp(x * p.x * b.w, 0.0f, 1.0f));
    case Op::Weather: {
      const float4 value = a + c.x * (b - a);
      return float4(value.xyz(), a.w);
    }
    case Op::Component: return float4(a[int(p.x)]);
    case Op::Combine: return float4(x, y, c.x, 1);
    case Op::SetAlpha: return float4(a.xyz(), y);
    case Op::Blend: {
      const float bottom = std::clamp(a.w, 0.0f, 1.0f);
      const float top = std::clamp(b.w, 0.0f, 1.0f) * (std::clamp(c.x, 0.0f, 1.0f) * p.y);
      const float alpha = bottom + top * (1 - bottom);
      if (!alpha) {
        return float4(0);
      }
      const float3 base = a.xyz() * bottom * (1 - top);
      const float3 rgb = !p.x ? b.xyz() * top + base :
          b.xyz() * top * (1 - bottom) + base +
          material_fields::blend(int(p.x), a.xyz(), b.xyz()) * bottom * top;
      return float4(rgb / alpha, alpha);
    }
    case Op::MaskCombine: {
      float value;
      switch (int(p.x)) {
        case 0: value = x * y; break;
        case 1: value = std::max(x, y); break;
        case 2: value = std::min(x, y); break;
        case 3: value = x + y - x * y; break;
        case 4: value = x - y; break;
        default: value = std::abs(x - y); break;
      }
      return float4(std::clamp(x + p.y * (value - x), 0.0f, 1.0f));
    }
    case Op::Gray: return float4(x, x, x, 1);
    case Op::Ramp: {
      const float t = p.y > 0 ? std::clamp((x * p.z - p.x) / p.y + .5f, 0.0f, 1.0f) :
                                float(x * p.z >= p.x);
      const float value = t * t * (3 - 2 * t);
      return float4(p.w ? 1 - value : value);
    }
    case Op::Curve: {
      const float points[] = {b.x, b.y, b.z, b.w, p.x};
      const float q = x * 4;
      const int i = int(std::clamp(q, 0.0f, 3.0f));
      const float d = points[i + 1] - points[i];
      const float t = q - i;
      const float linear = points[i] + t * d;
      if (!p.y || t <= 0 || t >= 1) {
        return float4(linear);
      }
      const auto slope = [&](const int j) {
        if (j == 0 || j == 4) {
          return d;
        }
        const float left = points[j] - points[j - 1], right = points[j + 1] - points[j];
        return left * right > 0 ? 2 * left * right / (left + right) : 0.0f;
      };
      return float4(linear + t * (1 - t) * ((1 - t) * (slope(i) - d) + t * (d - slope(i + 1))));
    }
    case Op::Gradient: {
      float t = std::clamp((x - p.x) / p.y, 0.0f, 1.0f);
      if (p.z) {
        t = t * t * (3 - 2 * t);
      }
      return b + t * (c - b);
    }
    case Op::SelectColor: return x < p.x ? b : c;
    case Op::Swatch: {
      const bool closer = math::distance_squared(a.xyz(), c.xyz()) <
                          math::distance_squared(a.xyz(), b.xyz());
      return float4(closer ? c.xyz() : b.xyz(), a.w);
    }
    case Op::Hue: {
      const float l = math::dot(a.xyz(), float3(.2126f, .7152f, .0722f));
      const float u = a.x - l, v = a.z - l;
      const float r = l + p.z * (p.x * u - p.y * v);
      const float blue = l + p.z * (p.y * u + p.x * v);
      return float4(r, (l - .2126f * r - .0722f * blue) / .7152f, blue, a.w);
    }
    case Op::Adjust: {
      float3 rgb = a.xyz() * p.x;
      if (p.y != 1) {
        rgb = (rgb - .18f) * p.y + .18f;
      }
      return float4(p.z ? math::clamp(rgb, float3(0), float3(1)) : rgb, a.w);
    }
    case Op::Pattern:
      return float4(material_fields::periodic(material_fields::Periodic(int(p.x)),
                                              uv + float2(p.z, p.w), p.y));
    case Op::CellEdge: return float4(a.y);
    case Op::CellID: return float4(a.z);
    case Op::Noise:
    case Op::Directional:
    case Op::Fractal:
    case Op::Clouds:
    case Op::Grunge:
    case Op::Cells: {
      if (!(a.x >= 0 && a.x <= 65535 && a.y >= 0 && a.y <= 65535)) {
        return float4(NAN);
      }
      const uint32_t seed = uint32_t(a.x) | (uint32_t(a.y) << 16);
      const int n = int(p.x);
      if (inst.op == Op::Cells) {
        return material_fields::cells(uv, n, seed, p.w);
      }
      float2 coord = uv;
      float value;
      if (inst.op == Op::Directional || inst.op == Op::Noise) {
        if (p.z == 1) {
          std::swap(coord.x, coord.y);
        }
        else if (p.z >= 2) {
          coord.y += p.z == 2 ? -coord.x : coord.x;
        }
        value = (inst.op == Op::Noise ? .7f : .8f) * gradients.sample(coord, n, n * int(p.y), seed);
      }
      else {
        if (inst.op == Op::Clouds) {
          coord += p.w / n * float2(gradients.sample(uv, n, n, seed + 79), gradients.sample(uv, n, n, seed + 42));
        }
        float detail = 0;
        double weight = 1, total = 0;
        for (int i = 0; i < int(p.y); i++) {
          const int scale = n << i;
          detail += float(weight) * gradients.sample(coord, scale, scale, seed + i * 101);
          total += weight;
          weight *= p.z;
        }
        value = detail / float(total);
        if (inst.op == Op::Clouds) {
          value *= 1.3f;
        }
        else if (inst.op == Op::Grunge) {
          value = p.w * (.14f - std::abs(value) + .23f * gradients.sample(uv, n * 6, n * 23, seed + 171));
        }
      }
      return float4(std::clamp(.5f + value, 0.0f, 1.0f));
    }
    case Op::Constant: return p;
    case Op::UV: return float4(uv.x * p.x + p.z, uv.y * p.y + p.w, 0, 0);
    case Op::Add: return float4(x + y);
    case Op::Subtract: return float4(x - y);
    case Op::Multiply: return float4(x * y);
    case Op::Divide: return float4(y == 0 ? NAN : x / y);
    case Op::Power: return float4((x == 0 && y < 0) || (x < 0 && std::floor(y) != y) ?
                                      NAN : std::pow(x, y));
    case Op::Min: return float4(std::min(x, y));
    case Op::Max: return float4(std::max(x, y));
    case Op::Modulo: {
      if (y == 0) {
        return float4(NAN);
      }
      const float r = std::fmod(x, y);
      return float4(r && (r < 0) != (y < 0) ? r + y : r);
    }
    case Op::Fract: return float4(x - std::floor(x));
    case Op::Abs: return float4(std::abs(x));
    case Op::Sin: return float4(std::sin(x));
    case Op::Cos: return float4(std::cos(x));
    case Op::Sqrt: return float4(x < 0 ? NAN : std::sqrt(x));
    case Op::Floor: return float4(std::floor(x));
    case Op::Ceil: return float4(std::ceil(x));
    case Op::Clamp: return float4(std::min(std::max(x, p.x), p.y));
    case Op::Remap: return float4(p.z + (x - p.x) / p.y * p.w);
    case Op::Greater: return float4(float(x > y));
    case Op::Less: return float4(float(x < y));
    case Op::Equal: return float4(float(std::abs(x - y) <= p.x));
    case Op::NotEqual: return float4(float(std::abs(x - y) > p.x));
    case Op::ScalarPort: return float4(a.w);
    default: break;
  }
  float3 v = a.xyz();
  switch (inst.op) {
    case Op::VectorAdd: v += b.xyz(); break;
    case Op::VectorSubtract: v -= b.xyz(); break;
    case Op::VectorMultiply: v *= b.xyz(); break;
    case Op::Cross: v = math::cross(v, b.xyz()); break;
    case Op::Dot: return float4(v, math::dot(v, b.xyz()));
    default: break;
  }
  const float length = math::length(v);
  return float4(inst.op == Op::Normalize && length > 0 ? v / length : v, length);
}

/* Neighborhood operations require complete inputs. The scheduler isolates them
 * so the horizontal pass uses one temporary field, regardless of filter radius. */
inline const char *neighborhood(const Instruction &op,
                                const Span<Field> fields,
                                Output &output,
                                const int64_t budget)
{
  const Field &src = fields[0];
  const float4 p = op.params;
  const bool slope = op.op == Op::SlopeBlur;
  if (output.components != src.components || !ELEM(src.components, 1, 4) ||
      !(p.z >= 0 && p.z <= 32 && p.z == std::floor(p.z)) || !std::isfinite(p.w) ||
      (slope && (fields.size() != 2 || fields[1].width != src.width ||
                 fields[1].height != src.height || fields[1].components != 1 ||
                 !ELEM(p.w, 0.0f, 1.0f, 2.0f)))) {
    return "Invalid material filter inputs";
  }
  const int radius = int(p.z);
  const bool line = slope || op.op == Op::DirectionalBlur;
  const IndexRange pixels(int64_t(src.width) * src.height);
  const auto bound = [&](int v, int size) {
    return p.y ? material_fields::wrap(v, size) : std::clamp(v, 0, size - 1);
  };
  const auto at = [&](int x, int y) {
    return bound(y, src.height) * src.width + bound(x, src.width);
  };
  Field tmp{src.width, src.height, src.components, {}};
  float weights[65];
  if (!line) {
    if (budget < src.pixels.size() * int64_t(sizeof(float))) {
      return "Insufficient working memory for separable filter";
    }
    tmp.pixels.reinitialize(src.pixels.size());
    float sum = 0;
    for (int i = -radius; i <= radius; i++) {
      const float x = i / std::max(.5f, radius / 3.0f);
      sum += weights[i + radius] = std::exp(-.5f * x * x);
    }
    for (int i = 0; i <= radius * 2; i++) {
      weights[i] /= sum;
    }
    threading::parallel_for(pixels, 2048, [&](IndexRange range) {
      for (const int64_t i : range) {
        float4 value(0);
        for (int d = -radius; d <= radius; d++) {
          value += src.read(at(i % src.width + d, i / src.width)) * weights[d + radius];
        }
        std::copy_n(&value.x, src.components, &tmp.pixels[i * src.components]);
      }
    });
  }
  const float2 angle(std::cos(p.w), std::sin(p.w));
  std::atomic<bool> invalid = false;
  threading::parallel_for(pixels, 1024, [&](IndexRange range) {
    for (const int64_t i : range) {
      const int x = i % src.width, y = i / src.width;
      const float4 center = src.read(i);
      float4 value(0);
      if (line) {
        float2 direction = angle;
        if (slope) {
          const Array<float> &map = fields[1].pixels;
          direction = .5f * float2(map[at(x + 1, y)] - map[at(x - 1, y)],
                                   map[at(x, y + 1)] - map[at(x, y - 1)]);
          direction /= std::max(1e-8f, std::hypot(direction.x, direction.y));
          if (!std::isfinite(direction.x) || !std::isfinite(direction.y)) {
            invalid = true;
            return;
          }
          if (p.w) {
            value = center;
          }
        }
        const int start = slope ? 0 : -radius;
        for (int d = start; d <= radius; d++) {
          const float2 pos = float2(x, y) + direction * d;
          const int2 low(math::floor(pos));
          const float2 f = pos - float2(low);
          const auto row = [&](int j) {
            return src.read(at(low.x, j)) * (1 - f.x) + src.read(at(low.x + 1, j)) * f.x;
          };
          const float4 sample = row(low.y) * (1 - f.y) + row(low.y + 1) * f.y;
          if (!slope || !p.w) {
            value += sample / float(radius - start + 1);
          }
          else {
            value = p.w == 1 ? math::min(value, sample) : math::max(value, sample);
          }
        }
      }
      else {
        for (int d = -radius; d <= radius; d++) {
          value += tmp.read(at(x, y + d)) * weights[d + radius];
        }
        if (ELEM(op.op, Op::HighPass, Op::Sharpen)) {
          value = op.op == Op::HighPass ? center - value : center + (center - value) * p.w;
          value.w = center.w;
        }
        else if (op.op == Op::Cavity) {
          value = float4(std::clamp((value.x - center.x) * p.w, 0.0f, 1.0f));
        }
      }
      for (int c = 0; c < src.components; c++) {
        if (!std::isfinite(value[c])) {
          invalid = true;
          return;
        }
        output.data[i * src.components + c] = value[c];
      }
    }
  });
  return invalid ? "Invalid material filter result" : nullptr;
}

inline float4 distort(const Span<Field> fields, const Instruction &op, const int2 xy, const float4 a)
{
  const Field &src = fields[0];
  const float4 p = op.params;
  const auto bound = [&](int v, int size) {
    return p.y ? material_fields::wrap(v, size) : std::clamp(v, 0, size - 1);
  };
  const auto at = [&](int x, int y) {
    return bound(y, src.height) * src.width + bound(x, src.width);
  };
  double2 pos(xy);
  if (op.op == Op::Swirl) {
    const float2 center(a.x, a.y);
    const float2 offset = float2(xy) - center;
    const float factor = std::max(1.0f - std::hypot(offset.x, offset.y) / a.z, 0.0f);
    const float theta = factor * factor * p.z;
    const float c = std::cos(theta), s = std::sin(theta);
    pos = double2(center.x + c * offset.x - s * offset.y,
                  center.y + s * offset.x + c * offset.y);
  }
  else {
    const Field &driver = fields[1];
    const auto value = [&](int x, int y) { return double(driver.read(at(x, y)).x); };
    if (op.op == Op::Warp) {
      pos += double2(value(xy.x + 1, xy.y) - value(xy.x - 1, xy.y),
                     value(xy.x, xy.y + 1) - value(xy.x, xy.y - 1)) * (.5 * p.z);
    }
    else if (op.op == Op::DirectionalWarp) {
      const double angle = double(p.w) * (M_PI / 180.0);
      pos += double2(std::cos(angle), std::sin(angle)) * (value(xy.x, xy.y) * p.z);
    }
    else {
      const float4 v = driver.read(at(xy.x, xy.y));
      const double2 scale = op.op == Op::Displace ? double2(src.width, src.height) : double2(1);
      pos += double2(v.x, v.y) * scale * double(p.z);
    }
  }
  if (!std::isfinite(pos.x) || !std::isfinite(pos.y)) {
    return float4(NAN);
  }
  /* Reduce before integer conversion, even for large signed displacement maps. */
  const auto reduce = [&](double x, int size) {
    return p.y ? std::fmod(x, double(size)) : std::clamp(x, 0.0, double(size - 1));
  };
  pos = double2(reduce(pos.x, src.width), reduce(pos.y, src.height));
  const int2 low(math::floor(pos));
  const float2 f(pos - double2(low));
  const auto row = [&](int y) {
    return src.read(at(low.x, y)) * (1 - f.x) + src.read(at(low.x + 1, y)) * f.x;
  };
  return row(low.y) * (1 - f.y) + row(low.y + 1) * f.y;
}

/* Exact squared Euclidean distances. Sweep the rows, then find the lower
 * envelope of the vertical parabolas. Process opposite polarities separately
 * to keep only one scratch image. A periodic axis uses the center copy. */
inline const char *morphology(const Instruction &op, const Field &src, Output &out, int64_t budget)
{
  const int w = src.width, h = src.height;
  const bool wrap = op.params.y != 0;
  const float threshold = op.params.z, scale = op.params.w;
  if (out.components != 1 || src.components != 1 || !std::isfinite(threshold) ||
      !(std::isfinite(scale) && scale >= 0)) {
    return "Invalid material distance inputs";
  }
  const auto inside = [&](int i) { return src.pixels[i] >= threshold; };
  const bool first = inside(0);
  bool uniform = true;
  for (int i = 1; i < w * h; i++) {
    if (inside(i) != first) {
      uniform = false;
      break;
    }
  }
  const auto result = [&](float distance) {
    switch (op.op) {
      case Op::Distance: return distance * scale;
      case Op::Inside: return std::max(0.0f, distance) * scale;
      case Op::Outside: return std::max(0.0f, -distance) * scale;
      case Op::Outline: return float(!uniform && std::abs(distance) <= scale);
      default: break;
    }
    if (uniform || !scale) {
      return float(distance > 0);
    }
    if (op.op == Op::Bevel) {
      const float t = std::clamp((distance - .5f) / scale, 0.0f, 1.0f);
      return t * t * (3 - 2 * t);
    }
    return float(op.op == Op::Erode ? distance > scale : distance >= -scale);
  };
  if (uniform) {
    out.data.fill(result(std::hypot(float(w), float(h)) * (first ? 1 : -1)));
    return nullptr;
  }
  const int lines = wrap ? 3 * h : h;
  budget -= int64_t(w) * h * sizeof(int);
  const int64_t per_lane = int64_t(lines) * (sizeof(int) + sizeof(double));
  if (budget < per_lane) {
    return "Insufficient working memory for material distance";
  }
  const int lanes = int(std::min<int64_t>({w, 32, budget / per_lane}));
  Array<int> row(w * h), sites(lanes * lines);
  Array<double> starts(lanes * lines);
  for (bool target : {true, false}) {
    threading::parallel_for(IndexRange(h), 8, [&](IndexRange rows) {
      for (int y : rows) {
        const int offset = y * w;
        int distance = w;
        for (int x = wrap ? -w : 0; x < w; x++) {
          distance = inside(offset + (x < 0 ? x + w : x)) == target ? 0 : std::min(w, distance + 1);
          if (x >= 0) {
            row[offset + x] = distance;
          }
        }
        distance = w;
        for (int x = (wrap ? 2 * w : w) - 1; x >= 0; x--) {
          distance = inside(offset + (x >= w ? x - w : x)) == target ? 0 : std::min(w, distance + 1);
          if (x < w) {
            row[offset + x] = std::min(row[offset + x], distance);
          }
        }
      }
    });
    threading::parallel_for(IndexRange(lanes), 1, [&](IndexRange workers) {
      for (int lane : workers) {
        int *site = sites.data() + lane * lines;
        double *start = starts.data() + lane * lines;
        for (int x = lane; x < w; x += lanes) {
          const auto dx = [&](int y) { return row[(y % h) * w + x]; };
          int top = -1;
          for (int y = 0; y < lines; y++) {
            const int d = dx(y);
            if (d == w) {
              continue;
            }
            double begin = -1e20;
            while (top >= 0) {
              const int j = site[top], previous = dx(j);
              begin = .5 * (y + j + double(d * d - previous * previous) / (y - j));
              if (begin > start[top]) {
                break;
              }
              top--;
            }
            site[++top] = y;
            start[top] = begin;
          }
          int k = 0;
          for (int y = 0; y < h; y++) {
            const int i = y * w + x;
            if (inside(i) == target) {
              continue;
            }
            const int query = wrap ? y + h : y;
            while (k < top && start[k + 1] <= query) {
              k++;
            }
            const int a = dx(site[k]), b = query - site[k];
            out.data[i] = result(std::sqrt(float(a * a + b * b)) * (target ? -1 : 1));
          }
        }
      }
    });
  }
  return nullptr;
}

/* Keep the minimum one-based linear index as the stable island identity.
 * Store IDs in the byte buffer as uint32, avoiding float rounding above 2^24. */
inline const char *components(const Instruction &op, const Field &src,
                              MutableSpan<Output> outputs, const int64_t budget)
{
  const int w = src.width, h = src.height;
  const uint32_t count = w * h;
  const bool flood = op.op == Op::Flood;
  if (src.components != 1 || outputs.size() != (flood ? 2 : 1) ||
      outputs[0].components != 1 || (flood && outputs[1].components != 1) ||
      !(op.params.z >= 0 && op.params.z <= 1) || !(op.params.w >= 0 && op.params.w <= 3) ||
      budget < int64_t(count + 1) * int(sizeof(uint32_t))) {
    return "Invalid island input or insufficient memory for labels";
  }
  const int seed_x = op.a, seed_y = op.b;
  if (flood && (seed_x < 0 || seed_x >= w || seed_y < 0 || seed_y >= h)) {
    return "Invalid flood seed";
  }
  const bool wrap = op.params.y != 0, diagonal = op.params.w != 0;
  Array<uint32_t> parent(count + 1);
  parent[0] = 0;
  for (uint32_t i = 1; i <= count; i++) {
    parent[i] = src.pixels[i - 1] >= op.params.z ? i : 0;
  }
  const auto root = [&](uint32_t i) {
    while (parent[i] != i) {
      parent[i] = parent[parent[i]];
      i = parent[i];
    }
    return i;
  };
  for (int y = 0; y < h; y++) {
    for (int x = 0; x < w; x++) {
      const uint32_t i = y * w + x + 1;
      if (!parent[i]) {
        continue;
      }
      const auto join = [&](int u, int v) {
        if (wrap) {
          u = material_fields::wrap(u, w);
          v = material_fields::wrap(v, h);
        }
        else if (u < 0 || u >= w || v >= h) {
          return;
        }
        const uint32_t j = v * w + u + 1;
        if (parent[j]) {
          const uint32_t a = root(i), b = root(j);
          parent[std::max(a, b)] = std::min(a, b);
        }
      };
      join(x + 1, y);
      join(x, y + 1);
      if (diagonal) {
        join(x - 1, y + 1);
        join(x + 1, y + 1);
      }
    }
  }
  const uint32_t seed = flood ? root(seed_y * w + seed_x + 1) : 0;
  for (uint32_t i = 1; i <= count; i++) {
    const uint32_t id = root(i);
    std::memcpy(&outputs[0].data[i - 1], &id, sizeof(id));
    if (flood) {
      outputs[1].data[i - 1] = float(seed && seed == id);
    }
  }
  return nullptr;
}

inline float island_random(const uint32_t id, const uint32_t seed)
{
  uint32_t x = id ^ seed;
  x ^= x >> 16;
  x *= 0x7feb352dU;
  x ^= x >> 15;
  x *= 0x846ca68bU;
  x ^= x >> 16;
  return float(x >> 8) / 16777216.0f;
}

struct IslandAxis {
  int low, high;
  double center;
};

template<typename Axis>
inline IslandAxis island_axis(Span<int> pixels, int size, bool repeat, const Axis &coord)
{
  /* Wrapped coordinates arrive sorted. Cut the circle at the largest gap,
   * breaking ties by the smallest coordinate following a gap. */
  int start = 0;
  if (repeat) {
    int previous = coord(pixels.last()) - size, gap = -1;
    for (const int index : pixels) {
      const int x = coord(index);
      if (x - previous > gap) {
        gap = x - previous;
        start = x;
      }
      previous = x;
    }
  }
  int low = 2 * size, high = 0;
  int64_t sum = 0;
  for (const int index : pixels) {
    int x = coord(index);
    x += x < start ? size : 0;
    low = std::min(low, x);
    high = std::max(high, x + 1);
    sum += x;
  }
  return {low, high, std::fmod((double(sum) / pixels.size() + .5) / size, 1.0)};
}

inline const char *islands(const Instruction &op, const Span<Field> fields, MutableSpan<Output> outputs,
                           const int64_t budget, const float4 key)
{
  const Field &src = fields[0];
  const int w = src.width, h = src.height;
  const bool bounds = op.op == Op::IslandBounds, color = op.op == Op::IslandColor;
  const bool repeat = op.params.y != 0;
  const int channels = color ? 4 : bounds || op.op == Op::IslandCentroid ? 3 : 1;
  if (!src.ids || src.components != 1 || outputs.size() != (bounds ? 3 : 1) ||
      !(key.x >= 0 && key.x <= 65535 && key.y >= 0 && key.y <= 65535) ||
      !std::isfinite(op.params.z) || !(op.params.w >= 0 && op.params.w <= 1) ||
      (fields.size() != 1 && (!color || fields.size() != 2 || fields[1].ids ||
                             fields[1].width != w || fields[1].height != h ||
                             fields[1].components != 4))) {
    return "Invalid material island inputs";
  }
  for (Output &out : outputs) {
    if (out.components != channels) {
      return "Invalid material island output";
    }
    out.data.fill(0);
  }
  const uint32_t seed = uint32_t(key.x) | (uint32_t(key.y) << 16);
  const auto id = [&](int i) {
    uint32_t value;
    std::memcpy(&value, &src.pixels[i], sizeof(value));
    return value;
  };
  if (op.op == Op::IslandRandom || (color && fields.size() == 1)) {
    threading::parallel_for(IndexRange(w * h), 2048, [&](IndexRange range) {
      for (int i : range) {
        const uint32_t label = id(i);
        if (!label) {
          continue;
        }
        for (int c = 0; c < channels; c++) {
          outputs[0].data[i * channels + c] = c == 3 ? 1 : island_random(label, seed + c * 37);
        }
      }
    });
    return nullptr;
  }
  if (budget < int64_t(w) * h * int(sizeof(int))) {
    return "Insufficient working memory for material islands";
  }
  Array<int> active(w * h);
  int count = 0;
  for (int i = 0; i < w * h; i++) {
    if (id(i)) {
      active[count++] = i;
    }
  }
  std::sort(active.begin(), active.begin() + count, [&](int a, int b) {
    return id(a) == id(b) ? a < b : id(a) < id(b);
  });
  for (int begin = 0; begin < count;) {
    const uint32_t label = id(active[begin]);
    int end = begin + 1;
    while (end < count && id(active[end]) == label) {
      end++;
    }
    MutableSpan<int> pixels = active.as_mutable_span().slice(begin, end - begin);
    begin = end;
    if (color) {
      double4 sum(0);
      for (int i : pixels) {
        sum += double4(fields[1].read(i));
      }
      const float4 mean(sum / double(pixels.size()));
      for (int i : pixels) {
        std::copy_n(&mean.x, 4, &outputs[0].data[i * 4]);
      }
      continue;
    }
    const auto x = [&](int i) { return i % w; };
    const auto y = [&](int i) { return i / w; };
    const IslandAxis v = island_axis(pixels, h, repeat, y);
    if (repeat) {
      std::sort(pixels.begin(), pixels.end(), [&](int a, int b) { return x(a) < x(b); });
    }
    const IslandAxis u = island_axis(pixels, w, repeat, x);
    const float angle = op.params.z + op.params.w * island_random(label, seed) * float(2 * M_PI);
    const float c = std::cos(angle), s = std::sin(angle);
    const float2 lo = float2(u.low, v.low) / float2(w, h);
    const float2 hi = float2(u.high, v.high) / float2(w, h);
    for (int i : pixels) {
      if (bounds) {
        for (int j = 0; j < 2; j++) {
          outputs[0].data[i * 3 + j] = lo[j];
          outputs[1].data[i * 3 + j] = hi[j];
          outputs[2].data[i * 3 + j] = hi[j] - lo[j];
        }
      }
      else if (op.op == Op::IslandCentroid) {
        outputs[0].data[i * 3] = float(u.center);
        outputs[0].data[i * 3 + 1] = float(v.center);
      }
      else {
        const double dx = (x(i) + (x(i) < u.low ? w : 0) + .5 - u.low) / (u.high - u.low) - .5;
        const double dy = (y(i) + (y(i) < v.low ? h : 0) + .5 - v.low) / (v.high - v.low) - .5;
        outputs[0].data[i] = float(.5 + (dx * c + dy * s) / (std::abs(c) + std::abs(s)));
      }
    }
  }
  return nullptr;
}

inline const char *histogram(const Instruction &op, const Field &src, MutableSpan<Output> outputs,
                             const int64_t budget)
{
  const float4 p = op.params;
  if (src.ids || src.components != 1 || outputs.size() != 2 || outputs[0].components != 1 ||
      outputs[1].components != 1 || !(p.z >= 2 && p.z <= 1024) ||
      !ELEM(p.w, 0.0f, 1.0f, 2.0f)) {
    return "Invalid material histogram";
  }
  const int bins = int(p.z);
  if (budget < int64_t(2 * bins + src.width) * int(sizeof(float))) {
    return "Insufficient working memory for material histogram";
  }
  const auto [low, high] = std::minmax_element(src.pixels.begin(), src.pixels.end());
  const double spread = *low == *high ? 1 : double(*high) - *low;
  const auto unit = [&](float v) { return (double(v) - *low) / spread; };
  const auto bin = [&](float v) { return std::min(int(unit(v) * bins), bins - 1); };
  Array<int> counts(bins, 0);
  for (float v : src.pixels) {
    counts[bin(v)]++;
  }
  Array<float> table(bins), heights(src.width, 0.0f);
  const int peak = *std::max_element(counts.begin(), counts.end());
  const int range = std::max(1, src.width * src.height - counts[0]);
  int sum = 0;
  for (int i = 0; i < bins; i++) {
    sum += counts[i];
    table[i] = float(double(sum - counts[0]) / range);
    float &column = heights[i * src.width / bins];
    column = std::max(column, float(double(counts[i]) / peak));
  }
  if (src.width > bins) {
    for (int x : heights.index_range()) {
      heights[x] = float(double(counts[x * bins / src.width]) / peak);
    }
  }
  threading::parallel_for(src.pixels.index_range(), 2048, [&](IndexRange block) {
    for (int i : block) {
      const float v = src.pixels[i];
      outputs[0].data[i] = *low == *high || p.w == 2 ? v :
                           p.w == 1 ? float(unit(v)) : table[bin(v)];
      outputs[1].data[i] = float((i / src.width + .5f) / src.height <= heights[i % src.width]);
    }
  });
  return nullptr;
}

/* Each stamp has a stable grid identity. Periodic copies compete by rank,
 * then coverage and relief, independent of the order in which they arrive. */
inline const char *distribution(Span<Instruction> program, Span<Field> fields,
                                MutableSpan<Output> outputs, int64_t budget)
{
  if (program.size() != 5 || program.last().params.x != 0) {
    return "Invalid material grid";
  }
  for (const Instruction &op : program.take_front(4)) {
    if (op.op != Op::Constant) {
      return "Expected constant grid settings";
    }
  }
  const float4 grid = program[0].params, jitter = program[1].params;
  const float4 stamp = program[2].params, key = program[3].params;
  const float4 params = program.last().params;
  const bool wrap = params.y, sampler = params.z == 1, weave = params.z == 2;
  const bool random = key.z;
  if (!(grid.x >= 1 && grid.x <= 128 && grid.y >= 1 && grid.y <= 128 &&
        grid.z >= .01f && grid.z <= 2 && grid.w >= 0 && grid.w <= 1 &&
        jitter.x >= 0 && jitter.x <= 1 && std::abs(jitter.y) <= 360 &&
        std::abs(jitter.z) <= 180 && jitter.w >= 0 && jitter.w <= 1 &&
        stamp.x >= 0 && stamp.x <= 5 && stamp.y >= 0 && stamp.y <= 1 &&
        stamp.z >= 0 && stamp.z <= 1 && stamp.w >= 1 && stamp.w <= 8 &&
        key.x >= 0 && key.x <= 65535 && key.y >= 0 && key.y <= 65535) ||
      fields.size() != (sampler ? 3 : 2) || outputs.size() != (weave ? 4 : 3)) {
    return "Invalid material grid inputs";
  }
  const int w = fields[0].width, h = fields[0].height;
  for (const Field &field : fields) {
    if (field.width != w || field.height != h || field.components != 1 || field.ids) {
      return "Expected scalar material grid fields";
    }
  }
  for (Output &out : outputs) {
    if (out.components != 1) {
      return "Expected scalar material grid outputs";
    }
    out.data.fill(0);
  }
  const int cols = int(grid.x), rows = int(grid.y), cells = cols * rows;
  if (budget < int64_t(w) * h * 4 + cells * 12) {
    return "Insufficient working memory for material grid";
  }
  const int run = int(stamp.w);
  const uint32_t seed = uint32_t(key.x) | (uint32_t(key.y) << 16);
  const double sx = double(w) / cols, sy = double(h) / rows;
  Array<int> depth(w * h, 0), rank(cells);
  const auto variation = [&](int i, int stream) {
    return double(material_fields::variation(i % cols, i / cols, seed, stream));
  };
  if (random) {
    Array<int> order(cells);
    Array<float> scores(cells);
    for (int i = 0; i < cells; i++) {
      order[i] = i;
      scores[i] = float(variation(i, 6));
    }
    std::sort(order.begin(), order.end(), [&](int a, int b) {
      return scores[a] == scores[b] ? a < b : scores[a] < scores[b];
    });
    for (int i = 0; i < cells; i++) {
      rank[order[i]] = i + 1;
    }
  }
  const auto copies = [&](double center, double radius, int size, auto fn) {
    const int first = wrap ? int(std::floor((-radius - center) / size)) + 1 : 0;
    const int last = wrap ? int(std::ceil((size + radius - center) / size)) - 1 : 0;
    for (int k = first; k <= last; k++) {
      const double origin = center + k * size;
      fn(k, float(.5 - origin), std::max(0, int(std::floor(origin - radius))),
         std::min(size, int(std::ceil(origin + radius))));
    }
  };
  MutableSpan<float> height = outputs[0].data, coverage = outputs[1].data, ids = outputs[2].data;
  const auto saturate = [](float t) { return std::clamp(t, 0.0f, 1.0f); };
  for (int i = 0; i < cells; i++) {
    const int col = i % cols, row = i / cols;
    const double cx = (col + .5 + (row % 2) * grid.w + (variation(i, 1) - .5) * jitter.x) * sx;
    const double cy = (row + .5 + (variation(i, 2) - .5) * jitter.x) * sy;
    const int px = wrap ? int(cx) % w : std::min(w - 1, int(cx));
    const int py = wrap ? int(cy) % h : std::min(h - 1, int(cy));
    if (variation(i, 3) >= fields[0].pixels[py * w + px]) {
      continue;
    }
    const double r = .5 * grid.z * (1 - variation(i, 4) * jitter.w);
    const double angle = (jitter.y + (variation(i, 5) * 2 - 1) * jitter.z) * M_PI / 180;
    const float c = float(std::cos(angle)), s = float(std::sin(angle));
    const double extent = (std::abs(std::cos(angle)) + std::abs(std::sin(angle))) * r;
    const float scale = float(std::min(sx, sy) * r);
    const int crossing = material_fields::wrap(col - row, 2 * run);
    copies(cx, sx * extent + .5, w, [&](int kx, float ox, int x0, int x1) {
      copies(cy, sy * extent + .5, h, [&](int ky, float oy, int y0, int y1) {
        const int priority = random ? rank[i] :
            (row + (4 + ky) * rows) * (8 * cols) + col + (4 + kx) * cols + 1;
        for (int y = y0; y < y1; y++) {
          const float v = (y + oy) / float(sy * r);
          for (int x = x0; x < x1; x++) {
            const int index = y * w + x;
            if (priority < depth[index]) {
              continue;
            }
            const float u = (x + ox) / float(sx * r);
            const float a = c * u + s * v, b = c * v - s * u;
            float mask, z = 1;
            if (weave || sampler) {
              mask = saturate((1 - std::max(std::abs(a), std::abs(b))) * scale + .5f);
              if (sampler) {
                mask *= saturate(fields[2].mapped(float2(a, b) * .5f + .5f, false, false).x);
              }
              else {
                const bool horizontal = crossing < run;
                const float along = horizontal ? a : b, across = horizontal ? b : a;
                const int step = horizontal ? crossing : 2 * run - 1 - crossing;
                const auto profile = [&](float t) {
                  t /= .94f;
                  return std::sqrt(std::max(0.0f, 1 - t * t));
                };
                const float phase = (2 * step + along + 1) / run - 1;
                z = std::max(.25f * profile(along),
                             (.76f + .24f * std::cos(float(M_PI) * phase)) * profile(across));
                mask *= saturate((.94f - std::min(std::abs(a), std::abs(b))) * scale + .5f);
              }
            }
            else {
              const bool scale_shape = stamp.x == 5;
              const float d = scale_shape ? std::hypot(a * (1.17f - .38f * b), b) - 1 :
                  distance(Primitive(int(stamp.x)), a, b, 1, 1, stamp.y, 6, 1);
              mask = saturate(.5f - d * scale);
              if (stamp.z) {
                z = saturate(-d / stamp.z);
              }
              if (scale_shape) {
                z *= .6f - .34f * b + .06f * std::cos(8 * a);
              }
            }
            if (mask > 0 && (priority > depth[index] || mask > coverage[index] ||
                             (mask == coverage[index] && z > height[index]))) {
              depth[index] = priority;
              coverage[index] = mask;
              height[index] = z;
              ids[index] = float(i + 1);
              if (weave) {
                outputs[3].data[index] = float(crossing >= run);
              }
            }
          }
        }
      });
    });
  }
  for (int i : coverage.index_range()) {
    coverage[i] *= saturate(fields[1].pixels[i]);
    height[i] *= coverage[i];
    if (!coverage[i]) {
      ids[i] = 0;
      if (weave) {
        outputs[3].data[i] = 0;
      }
    }
  }
  return nullptr;
}

inline const char *paint_stage(Span<Instruction> program,
                               Span<Field> fields,
                               MutableSpan<Output> outputs,
                               int64_t budget)
{
  using namespace material_paint::style;
  const auto finite_color = [](float4 v) {
    return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z) && std::isfinite(v.w);
  };
  const Op op = program.last().op;
  const float4 p = program.last().params;
  const float4 q = program.first().params;
  const int colors = ELEM(op, Op::PaintLight, Op::PaintPalette) ? 4 :
                     ELEM(op, Op::PaintMarks, Op::PaintDetail) ? 2 : 1;
  if (program.size() != 2 || program.first().op != Op::Constant || p.x != 0 ||
      fields.size() != colors + int(ELEM(op, Op::PaintFinish, Op::PaintMarks) ||
                                    (op == Op::PaintPreset && p.y == 4)) ||
      (op == Op::PaintPreset && !(p.y >= 0 && p.y <= 5 && p.y == std::floor(p.y) &&
                                  p.z >= 0 && p.z <= 1)) ||
      outputs.size() != 1 || outputs[0].components != 4 || outputs[0].index != 1 ||
      !finite_color(p) || !finite_color(q) ||
      (op == Op::PaintTones && !(p.w >= 2 && p.w <= 64)) ||
      (op == Op::PaintFibers && !(p.z >= 1 && p.z <= 64)) ||
      (op == Op::PaintMarks && !(p.z >= 2 && p.z <= 96 && std::floor(p.z) == p.z))) {
    return "Invalid material paint settings";
  }
  const int w = fields[0].width, h = fields[0].height;
  const int size = op == Op::PaintMarks ? int(p.z) : 1;
  const int cols = (w + size - 1) / size, rows = (h + size - 1) / size;
  for (const int64_t i : fields.index_range()) {
    const Field &f = fields[i];
    const bool lattice = i == colors && op == Op::PaintMarks;
    if (f.ids || f.width != (lattice ? cols : w) || f.height != (lattice ? rows : h) ||
        f.components != (i == colors && !lattice ? 1 : 4)) {
      return "Invalid material paint field";
    }
  }
  const int64_t count = op == Op::PaintMarks ? int64_t(cols) * rows : 0;
  if (budget < count * int64_t(sizeof(Mark))) {
    return "Material brushwork exceeds memory budget";
  }
  Array<Mark> marks(count);
  std::atomic<bool> invalid(false);
  const auto guide = [&](int i) { return fields[1].read(i); };
  threading::parallel_for(marks.index_range(), 256, [&](IndexRange range) {
    for (const int64_t k : range) {
      const float4 cell = fields[2].read(k);
      Mark &mark = marks[k];
      mark.tint = 0;
      if (!(cell.x >= 0 && cell.x < w && cell.y >= 0 && cell.y < h && finite_color(cell))) {
        invalid = true;
        continue;
      }
      const int x = int(cell.x), y = int(cell.y);
      const float4 color = fields[0].read(y * w + x);
      if (color.w > 0) {
        const float angle = orientation<true>(guide, w, h, x, y, p.w) + cell.z;
        mark.center = float2(x, y);
        mark.axis = float2(grid_wave(angle, true), grid_wave(angle, false));
        mark.tint = cell.w;
        mark.pigment = color.xyz() * cell.w;
      }
    }
  });
  const auto contrast = [&](float3 c) {
    return math::max(float3(0), float3(.18f) + (c - .18f) * p.y);
  };
  threading::parallel_for(IndexRange(int64_t(w) * h), 1024, [&](IndexRange range) {
    for (const int64_t i : range) {
      const int x = i % w, y = i / w;
      const float4 src = fields[0].read(i);
      float3 rgb = src.xyz();
      if (op == Op::PaintTones) {
        rgb = contrast(rgb);
        float3 total = rgb;
        float weight = 1;
        for (const int2 delta : {int2(1, 0), int2(0, 1), int2(1, 1), int2(-1, 1)}) {
          for (int sign : {1, -1}) {
            const int2 pos = int2(x, y) + sign * delta;
            if (pos.x >= 0 && pos.x < w && pos.y >= 0 && pos.y < h) {
              const float4 neighbor = fields[0].read(pos.y * w + pos.x);
              const float3 c = contrast(neighbor.xyz());
              const float a = neighbor.w * std::exp(-14 * math::distance_squared(c, rgb));
              total += c * a;
              weight += a;
            }
          }
        }
        const float3 c = total / weight;
        const float l = luminance(c);
        const float band = std::nearbyint(std::sqrt(l) * (p.w - 1)) / (p.w - 1);
        rgb += p.z * (c * (band * band / std::max(l, 1e-6f)) - rgb);
      }
      else if (op == Op::PaintDetail) {
        float4 mean(0);
        for (int dy = -1; dy <= 1; dy++) {
          for (int dx = -1; dx <= 1; dx++) {
            mean += guide(std::clamp(y + dy, 0, h - 1) * w + std::clamp(x + dx, 0, w - 1));
          }
        }
        const float detail = math::reduce_max(math::abs(guide(i) - mean / 9.0f));
        rgb += p.y * std::min(1.0f, detail * 8) * (guide(i).xyz() - rgb);
      }
      else if (op == Op::PaintMarks && src.w > 0) {
        rgb += p.y * (stamp(marks, cols, rows, size, x, y, rgb) - rgb);
      }
      else if (op == Op::PaintPalette) {
        const float l = 2 * std::sqrt(std::clamp(luminance(rgb), 0.0f, 1.0f));
        const float3 low = guide(i).xyz(), mid = fields[2].read(i).xyz();
        const float3 high = fields[3].read(i).xyz();
        rgb += p.y * (low + std::min(l, 1.0f) * (mid - low) +
                      std::max(l - 1, 0.0f) * (high - mid) - rgb);
      }
      else if (op == Op::PaintFinish) {
        const float fibers = float(std::sin(x * 1.35 + .24 * std::sin(y * .18)) * std::cos(y * 1.46));
        rgb *= 1 + .26f * p.y * (guide(i).x - .5f) + .105f * p.z * fibers;
      }
      else if (op == Op::PaintFibers) {
        const float u = x / p.z, v = y / p.z;
        const float along = u * p.w + v * q.x, across = v * p.w - u * q.x;
        const float threads = grid_wave(6.283f * across + q.y +
                                        .65f * grid_wave(along * .33f + q.z, false), true);
        const float breaks = .55f + .45f * grid_wave(.78f * along + q.w + 2.9f * across, true);
        rgb *= 1 + .32f * p.y * threads * breaks;
      }
      else if (op == Op::PaintLight) {
        const float4 bend = fields[2].read(i), light = guide(i);
        const float b = (2 * bend.x - 1) * bend.w * 3;
        rgb = rgb * (1 - std::clamp(-b, 0.0f, 1.0f) * p.w) +
              math::max(float3(1) - rgb, float3(0)) * (std::clamp(b, 0.0f, 1.0f) * p.z);
        rgb *= float3(1) - ((1 - light.x) * light.w * p.y) * (float3(1) - fields[3].read(i).xyz());
        const float shine = std::clamp((light.x - q.y) / .12f, 0.0f, 1.0f) * light.w;
        rgb += q.x * shine * math::max(float3(1) - rgb, float3(0));
      }
      else if (op == Op::PaintPreset && src.w > 0 && p.z > 0) {
        float3 target = rgb;
        if (p.y == 0) {
          target = math::clamp((rgb - .045f) / .76f, float3(0), float3(1));
        }
        else if (p.y == 1) {
          const float l = 2 * std::sqrt(std::clamp(luminance(rgb), 0.0f, 1.0f));
          const float3 low(.025f, .017f, .045f), mid(.43f, .14f, .065f), high(1, .86f, .47f);
          target = low + std::min(l, 1.0f) * (mid - low) + std::max(l - 1, 0.0f) * (high - mid);
        }
        else if (p.y == 2) {
          const auto mean = [&](int px, int py) {
            const float4 v = fields[0].read(py * w + px);
            return (v.x + v.y + v.z) / 3;
          };
          const float l = mean(x, y);
          const float edge = std::abs(l - mean(x, (y + h - 1) % h)) +
                             std::abs(l - mean((x + w - 1) % w, y));
          target += (float3(1) - rgb) * std::min(1.0f, edge * 2.7f);
        }
        else if (p.y == 3) {
          for (int c = 0; c < 3; c++) {
            const float band = std::nearbyint(6 * std::sqrt(std::max(rgb[c], 0.0f))) / 6;
            target[c] = band * band;
          }
        }
        else if (p.y == 4) {
          target *= 1 + .26f * (guide(i).x - .5f);
        }
        else {
          float3 total(0);
          float weight = 0;
          for (int t = -6; t <= 6; t++) {
            const int px = material_fields::wrap(x - t, w);
            const int py = material_fields::wrap(y - int(std::floor(t / 3.0f)), h);
            const float4 tap = fields[0].read(py * w + px);
            const float a = tap.w * (7 - std::abs(t));
            total += tap.xyz() * a;
            weight += a;
          }
          const double grain = std::sin(2 * M_PI * (x * 25.0 / w - y * 75.0 / h) + p.w);
          target = total / std::max(weight, 1e-8f) * float(1 + .087 * grain);
        }
        rgb += p.z * (target - rgb);
      }
      if (!finite_color(float4(rgb, src.w))) {
        invalid = true;
      }
      std::copy_n(&rgb.x, 3, &outputs[0].data[i * 4]);
      outputs[0].data[i * 4 + 3] = src.w;
    }
  });
  return invalid ? "Invalid material paint samples" : nullptr;
}

inline const char *evaluate(const Span<Instruction> program,
                            const int width,
                            const int height,
                            const MutableSpan<Output> outputs,
                            const Span<Field> fields,
                            const int64_t budget)
{
  if (width < 1 || height < 1 || width > 8192 || height > 8192 ||
      program.is_empty() || program.size() > 4096 || outputs.is_empty()) {
    return "Invalid material program dimensions";
  }
  for (const int64_t i : program.index_range()) {
    const Instruction &op = program[i];
    const float4 p = op.params;
    if (op.op == Op::Motif && !(p.x >= 1 && p.x <= 512 && p.y >= 1 && p.y <= 512 &&
                                p.z > 0 && p.w >= 0 && p.w <= int(ReliefProfile::Chip))) {
      return "Invalid material motif";
    }
    if (op.op == Op::Shape && !(p.x >= 0 && p.x <= 4 && p.z > 0)) {
      return "Invalid material shape";
    }
    if ((op.op == Op::Component && !(p.x >= 0 && p.x <= 3 && p.x == std::floor(p.x))) ||
        ((op.op == Op::Blend || op.op == Op::MaskCombine) &&
         !(p.x >= 0 && p.x <= (op.op == Op::Blend ? 8 : 5) && p.x == std::floor(p.x) &&
           p.y >= 0 && p.y <= 1))) {
      return "Invalid material component or blend mode";
    }
    if ((ELEM(op.op, Op::Image, Op::Mapped) || op.op >= Op::Edge) && !(p.x >= 0 && p.x < fields.size() && std::floor(p.x) == p.x)) {
      return "Missing material input field";
    }
    if (op.op >= Op::Edge) {
      const Field &field = fields[int(p.x)];
      if (field.width != width || field.height != height ||
          (op.op == Op::HeightAO && !(p.w >= 1 && p.w <= 128))) {
        return "Invalid material derivative input";
      }
    }
    if (op.op >= Op::Warp && op.op <= Op::Swirl &&
        (p.x != 0 || (op.op != Op::Swirl &&
                      (fields.size() != 2 || fields[1].width != width || fields[1].height != height)) ||
         (op.op == Op::Swirl && (op.a < 0 || op.a >= i || program[op.a].op != Op::Constant ||
                                 !(program[op.a].params.z > 0))))) {
      return "Invalid material distortion inputs";
    }
    if ((op.op == Op::Pattern && !(p.x >= 0 && p.x <= 3)) ||
        (op.op >= Op::Noise && op.op <= Op::Cells &&
         !(p.x >= 1 && p.x <= 512 && p.y >= 1 && p.y <= (op.op <= Op::Directional ? 32 : 8) &&
           p.z >= 0 && p.z <= (op.op <= Op::Directional ? 3 : 1) && p.w >= 0 && p.w <= 8)))
    {
      return "Invalid material noise parameters";
    }
    if (int(op.op) < 0 || op.op >= Op::Count ||
        (op.op != Op::Flood && (op.a < -1 || op.b < -1 || op.a >= i || op.b >= i)) ||
        op.c < -1 || op.c >= i ||
        ((op.op == Op::Remap || op.op == Op::Gradient) && op.params.y == 0)) {
      return "Invalid material instruction or operand";
    }
  }
  const int64_t count = int64_t(width) * height;
  for (const Output &out : outputs) {
    if (out.components < 1 || out.components > 4 || out.index < 0 ||
        out.index >= program.size() || out.data.size() != count * out.components) {
      return "Invalid material output";
    }
  }
  if (program.last().op >= Op::PaintTones) {
    return paint_stage(program, fields, outputs, budget);
  }
  if (program.last().op == Op::Grid) {
    return distribution(program, fields, outputs, budget);
  }
  if (program.last().op == Op::Histogram) {
    if (program.size() != 1 || program.last().params.x != 0) {
      return "Isolate histogram before evaluation";
    }
    return histogram(program.last(), fields[0], outputs, budget);
  }
  if (program.last().op >= Op::IslandRandom) {
    if (program.size() != 2 || program[0].op != Op::Constant || program.last().params.x != 0) {
      return "Isolate island fields before evaluation";
    }
    return islands(program.last(), fields, outputs, budget, program[0].params);
  }
  for (const Field &field : fields) {
    if (field.ids) {
      return "Integer IDs require an island operation";
    }
  }
  for (const Instruction &op : program) {
    if (ELEM(op.op, Op::Components, Op::Flood)) {
      if (program.size() != 1 || op.params.x != 0) {
        return "Isolate connected components before evaluation";
      }
      return components(op, fields[0], outputs, budget);
    }
    if (op.op >= Op::Distance || (op.op >= Op::Gaussian && op.op <= Op::SlopeBlur)) {
      if (program.size() != 1 || outputs.size() != 1 || op.params.x != 0) {
        return "Isolate neighborhood filters before evaluation";
      }
      return op.op >= Op::Distance ? morphology(op, fields[0], outputs[0], budget) :
                                    neighborhood(op, fields, outputs[0], budget);
    }
  }
  std::atomic<bool> invalid = false;
  threading::parallel_for(IndexRange(count), 2048, [&](IndexRange range) {
    material_fields::GradientCache gradients;
    Array<float4, 64> registers(program.size() + 1);
    registers[0] = float4(0);
    for (const int64_t pixel : range) {
      const int2 xy(pixel % width, pixel / width);
      const float2 uv = (float2(xy) + .5f) / float2(width, height);
      for (const int64_t i : program.index_range()) {
        const Instruction &op = program[i];
        const float4 result = op.op >= Op::Warp ? distort(fields, op, xy, registers[op.a + 1]) :
            op.op >= Op::Edge ? derivative(fields[int(op.params.x)], op, xy) :
            op.op == Op::Mapped ?
            fields[int(op.params.x)].mapped(float2(registers[op.a + 1].x, registers[op.a + 1].y),
                                             op.params.y != 0, op.params.z != 0) :
            op.op == Op::Image ?
            fields[int(op.params.x)].sample(xy, int2(width, height), op.params.y != 0, op.params.z != 0) :
            execute(op, registers[op.a + 1], registers[op.b + 1], registers[op.c + 1], uv, xy, gradients);
        if (!(std::isfinite(result.x) && std::isfinite(result.y) &&
              std::isfinite(result.z) && std::isfinite(result.w))) {
          invalid = true;
          return;
        }
        registers[i + 1] = result;
      }
      for (Output &out : outputs) {
        const float4 value = registers[out.index + 1];
        std::copy_n(&value.x, out.components, &out.data[pixel * out.components]);
      }
    }
  });
  return invalid ? "Check the domain and magnitude of material operands" : nullptr;
}

}  // namespace blender::bke::material_designer
