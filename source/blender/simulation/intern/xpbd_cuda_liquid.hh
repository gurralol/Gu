/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "xpbd_cuda_rigid.hh"

struct WaterVec {
  double x, y, z;
};

struct WaterCell {
  int x, y, z;
};

struct WaterConstraint {
  WaterVec gradient;
  double density, weight, lambda;
};

struct WaterWall {
  WaterVec a, b, c, d, e, f;
  double gap;
};

struct WaterSolid {
  xpbd_gpu::Body body;
  xpbd_gpu::Contact shape;
  int wake;
};

struct WaterVertex {
  WaterVec old, p;
  double inverse, radius;
  float exposure;
  int stored, capacity;
  double elapsed, evaporation, dry;
};

struct WaterFace {
  int a, b, c;
  int flags; /* live, wet, absorbing */
};

struct WaterCounts {
  double remainder;
  int count, next_id, stored, drained, released, evaporated, limited;
};

struct WaterSample {
  double weight;
  WaterVec velocity;
};

struct WaterPatch {
  unsigned char size, edges[36];
};

struct WaterParams {
  WaterVec origin;
  WaterSample *samples;
  WaterPatch *patches;
  double unit;
  int width, height_cells, nodes, detail;
  WaterCounts *totals;
  int *ids;
  WaterVec *emitter;
  int retention_num, capacity, emitter_num, drain;
  WaterVec from[4], to[4];
  double height, inherit, births;
  WaterVertex *vertices;
  WaterFace *faces;
  int *recipient;
  int faces_num, pass;
  WaterWall *walls;
  WaterSolid *solids;
  xpbd_gpu::Plane *planes;
  int walls_num, solids_num;
  double mass;
  WaterConstraint *constraints;
  WaterVec *scratch;
  WaterCell *cells;
  int *head, *next;
  int mask;
  double spacing, rest;
  double diffusion, pull;
  double floor_height, friction;
  int use_floor;
  WaterVec *p, *v, *previous;
  WaterVec gravity;
  double dt;
  int count;
};
