/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "xpbd_cuda_liquid.hh"

namespace water {
using V = WaterVec;

__device__ V operator+(V a, V b)
{
  return {a.x + b.x, a.y + b.y, a.z + b.z};
}
__device__ V operator-(V a, V b)
{
  return {a.x - b.x, a.y - b.y, a.z - b.z};
}
__device__ V operator*(V a, double s)
{
  return {a.x * s, a.y * s, a.z * s};
}
__device__ int index()
{
  return blockIdx.x * blockDim.x + threadIdx.x;
}

extern "C" __global__ void water_predict(WaterParams w)
{
  const int i = index();
  if (i < w.count) {
    w.previous[i] = w.p[i];
    w.p[i] = w.p[i] + (w.v[i] + w.gravity * w.dt) * w.dt;
  }
}

extern "C" __global__ void water_finish(WaterParams w)
{
  const int i = index();
  if (i < w.count) {
    w.v[i] = (w.p[i] - w.previous[i]) * (1 / w.dt);
  }
}
}  // namespace water
