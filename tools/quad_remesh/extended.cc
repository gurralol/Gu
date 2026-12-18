/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Standalone comparison harness for triangle-only fixture OBJ files. */
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

#include "MEM_guardedalloc.h"
#include "quadriflow_capi.hpp"
#include "quadriflow_guides.hh"

int main(int argc, char **argv)
{
  if (argc != 4) {
    return 2;
  }
  std::ifstream in(argv[1]);
  std::vector<float> positions;
  std::vector<int> triangles;
  std::string kind;
  while (in >> kind) {
    if (kind == "v") {
      float x, y, z;
      if (!(in >> x >> y >> z)) {
        return 2;
      }
      positions.insert(positions.end(), {x, y, z});
    }
    else if (kind == "f") {
      for (int j = 0; j < 3; j++) {
        int v;
        if (!(in >> v) || v < 1 || v > int(positions.size() / 3)) {
          return 2;
        }
        triangles.push_back(v - 1);
      }
    }
    else {
      return 2;
    }
  }

  QuadriflowRemeshData data{};
  data.verts = positions.data();
  data.totverts = int(positions.size() / 3);
  data.faces = triangles.data();
  data.totfaces = int(triangles.size() / 3);
  data.target_faces = std::atoi(argv[3]);
  data.preserve_boundary = true;
  QuadriflowOrganicSettings settings{};
  settings.adaptivity = 0.65f;
  settings.alignment = 0.8f;
  std::vector<float> controls[5];
  qflow_guides::Field guides(0), groups(0);
  if (std::getenv("BP_QUAD_FIELDS")) {
    float radius, strength;
    int stroke_count, use_groups;
    const auto read = [](auto *values, size_t n = 1) {
      if (std::fread(values, sizeof(*values), n, stdin) != n) {
        std::exit(2);
      }
    };
    read(&settings.adaptivity);
    read(&settings.alignment);
    read(&radius);
    read(&strength);
    read(&stroke_count);
    read(&use_groups);
    for (int i = 0; i < 5; ++i) {
      auto &values = controls[i];
      values.resize(data.totverts * (i % 2 == 0 ? 1 : 3));
      read(values.data(), values.size());
    }
    settings.density = controls[0].data();
    settings.guide_directions = controls[1].data();
    settings.guide_weights = controls[2].data();
    settings.group_directions = controls[3].data();
    settings.group_weights = controls[4].data();
    if (stroke_count > 0) {
      std::vector<qflow_guides::Stroke> strokes(stroke_count);
      for (auto &stroke : strokes) {
        int count;
        read(&count);
        read(&stroke.strength);
        stroke.points.resize(count);
        read(stroke.points.data(), count);
      }
      guides = qflow_guides::strokes(positions, triangles, strokes, radius);
      settings.guide_directions = guides.directions.data();
      settings.guide_weights = guides.weights.data();
    }
    if (use_groups) {
      std::vector<int> sets(data.totfaces);
      read(sets.data(), sets.size());
      groups = qflow_guides::groups(positions, triangles, sets, strength);
      settings.group_directions = groups.directions.data();
      settings.group_weights = groups.weights.data();
    }
  }
  QFLOW_organic_remesh(&data, &settings, [](void *, float, int *) {}, nullptr);
  if (!data.out_faces) {
    std::cerr << "QuadriFlow failed or produced invalid topology\n";
    return 1;
  }
  std::ofstream out(argv[2]);
  out << std::setprecision(9);
  for (int i = 0; i < data.out_totverts; i++) {
    const float *p = data.out_verts + 3 * i;
    out << "v " << p[0] << " " << p[1] << " " << p[2] << "\n";
  }
  for (int i = 0; i < data.out_totfaces; i++) {
    const int *f = data.out_faces + 4 * i;
    out << "f " << f[0] + 1 << " " << f[1] + 1 << " " << f[2] + 1 << " " << f[3] + 1 << "\n";
  }
  MEM_delete(data.out_faces);
  MEM_delete(data.out_verts);
  out.close();
  std::cout << data.out_totfaces << " quads\n";
  return out.fail();
}
