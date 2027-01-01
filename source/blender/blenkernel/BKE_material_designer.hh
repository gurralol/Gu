/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <algorithm>
#include <atomic>
#include <cmath>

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
  VectorSubtract, VectorMultiply, Cross, Dot, Normalize, Length, ScalarPort, Count
};

struct Instruction {
  Op op;
  int a, b;
  float4 params;
};
struct Output {
  int index, components;
  MutableSpan<float> data;
};

inline float4 execute(const Instruction &inst, const float4 a, const float4 b, const float2 uv)
{
  const float4 p = inst.params;
  const float x = a.x, y = b.x;
  switch (inst.op) {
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

inline const char *evaluate(const Span<Instruction> program,
                            const int width,
                            const int height,
                            const MutableSpan<Output> outputs)
{
  if (width < 1 || height < 1 || width > 8192 || height > 8192 ||
      program.is_empty() || program.size() > 4096 || outputs.is_empty()) {
    return "Invalid material program dimensions";
  }
  for (const int64_t i : program.index_range()) {
    const Instruction &op = program[i];
    if (int(op.op) < 0 || op.op >= Op::Count || op.a < -1 || op.b < -1 || op.a >= i ||
        op.b >= i || (op.op == Op::Remap && op.params.y == 0)) {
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
  std::atomic<bool> invalid = false;
  threading::parallel_for(IndexRange(count), 2048, [&](IndexRange range) {
    Array<float4, 64> registers(program.size() + 1);
    registers[0] = float4(0);
    for (const int64_t pixel : range) {
      const float2 uv = (float2(pixel % width, pixel / width) + .5f) / float2(width, height);
      for (const int64_t i : program.index_range()) {
        const Instruction &op = program[i];
        const float4 result = execute(op, registers[op.a + 1], registers[op.b + 1], uv);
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
