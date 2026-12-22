/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "../SIM_xpbd_fabric.hh"

/* Buffer shared between the host compiler and NVCC. Matrices are column-major. */
struct CudaTetrahedron {
  int vertices[4];
  double inverse_rest_determinant;
  double shear_compliance;
  double volume_compliance;
  double rest_inverse[3][3];
  double shear_lambda;
  double volume_lambda;
  double previous_bulk, damping;
  double fiber[3];
  double fiber_compliance, fiber_lambda;
  const double *target;
};

struct CudaSurfaceConstraint {
  int vertices[4];
  /* Triangle inverse rest matrix, attachment weights, or hinge relaxation time in slot 0. */
  double weights[3];
  double rest;
  double compliance;
  double lambda[3];
  blender::xpbd::Fabric fabric{};
};

/* One block owns all points of a small isolated sheet. */
constexpr int cuda_sheet_points = 800;
struct CudaSheetRows {
  CudaSurfaceConstraint *rows;
  const int *offsets;
  int colors;
  int serial;
};

struct CudaParticleSettings {
  double target[3], target_velocity[3], pin_lambda[3];
  double pin_strength, pin_damping;
  double velocity_decay;
  double floor_height, floor_friction;
  int use_floor;
};

struct CudaEmbedding {
  int point, corners[3];
  double weights[3], offset[3], placed[3];
  int rotates;
};

struct CudaVec {
  double x, y, z;
};

/* A block solves one small, independent volume in color order. */
struct CudaVolumeBatch {
  CudaVec *positions;
  const CudaVec *previous;
  const double *masses;
  struct Volume {
    CudaTetrahedron *cells;
    const int *offsets;
    double contraction, inv_dt2;
    int groups, serial, reset, padding;
  };
  Volume volumes[8];
};

struct CudaStrandRow {
  int points[3], bend;
  double rest, compliance;
  CudaVec lambda;
  /* Linearization at the start of this material pass. */
  int first, rows;
  CudaVec gradients[2][3], axes[2];
  double values[2];
};

/* A color-ordered chain's mutable rows and banded Cholesky workspace in one allocation. */
struct CudaChain {
  unsigned long long row_offset, lower_offset, solution_offset;
  int count;
};

/* At most two scalar rows per constraint, with shared points up to four constraints apart. */
constexpr int cuda_strand_width = 10;
