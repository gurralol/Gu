/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "xpbd_cuda_material.hh"

/* Faces index the dynamic particles followed by the shared external mesh.
 * Keep both in their original allocations throughout contact projection. */
struct CudaPositions {
  const CudaVec *points;
  const CudaVec *external;
  int particles;

#ifdef __CUDACC__
  __device__ CudaVec operator[](int i) const
  {
    return i < particles ? points[i] : external[i - particles];
  }
#endif
};

struct CudaColliderPose {
  float matrix[4][4];
  double scale;
};

struct CudaColliderMotion {
  CudaColliderPose from, to;
  double start, end;
  int sparse, padding;
};

struct CudaFace {
  int v[3];
  int closed;
  int area_weight = 1;
};

struct CudaBounds {
  CudaVec low, high;
};

/** Faces that the broad phase tests as one box. */
constexpr int cuda_contact_tile = 16;
constexpr int cuda_contact_small_tiles = 128;
constexpr int cuda_contact_coarse_threshold = 256;

/** A run of up to #cuda_contact_tile faces. */
struct CudaTile {
  int first, size, range_start;
};

/* Spatial order is independent of the face IDs used for contact priorities. */
struct CudaTileFace {
  int id;
  unsigned short incident[3];
  unsigned short adjacent;
};

struct CudaFacePairGroup {
  int first_a, size_a, first_b, size_b;
  /** The first tile of each face range, and how many tiles it has. */
  int tile_a, tiles_a, tile_b, tiles_b;
  /** For external pairs owner_b is the collider index used for pinch resolution. */
  int owner_a, owner_b;
  int external, self;
  int layer_order;
  double broad_margin, distance, friction, static_friction, push_out;
};

/* The collider tiles overlapping a padded swept cloth tile, one bit per tile. */
struct CudaCandidateRun {
  CudaBounds envelope;
  unsigned mask;
};

/** Tiles of one group whose boxes overlap, so their faces are tested pair by pair. */
struct CudaTilePair {
  int group, a, b;
};

struct CudaPointMeta {
  CudaVec rest;
  double clamp;
  int piece, attached;
};

struct CudaContact {
  int group, face_a, face_b, feature, vertex[4];
  double weights[4], clearance, denominator, friction, share;
  CudaVec normal;
  /* A negative depth denotes a pinched point. Keep the least deep face per point. */
  double pinch_depth;
  int area_weight;
  double load;
  CudaVec tangent;
};

/**
 * Corrections are summed as integers in units of 2^-40 m, so that the sum is the same in
 * whichever order the contacts arrive. Each term is limited to 1024 m.
 */
constexpr double cuda_contact_fixed_scale = 1099511627776.0;
constexpr double cuda_contact_fixed_limit = 1024.0;
