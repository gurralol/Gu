/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include <algorithm>
#include <charconv>
#include <climits>
#include <cmath>
#include <memory>

#include <openclare.h>

#include "quad_remesh.hh"

#include "BLI_string_ref.hh"

namespace blender::ed::object::quad {

static_assert(sizeof(int3) == 3 * sizeof(uint32_t));
static_assert(sizeof(int4) == 4 * sizeof(uint32_t));
static_assert(sizeof(float3) == 3 * sizeof(float));

struct Request {
  std::atomic_bool cancel = false;
  std::unique_ptr<OpenclareHurry, decltype(&openclare_hurry_free)> hurry{openclare_hurry_new(),
                                                                      openclare_hurry_free};
};

static int32_t check_cancel(const char * /*stage*/, void *data)
{
  return static_cast<Request *>(data)->cancel.load();
}

static Result failure(std::string error)
{
  return {{}, {}, std::move(error)};
}

static Result remesh(const Surface &surface, const Options &options, Request &request)
{
  /* Match the organic comparison preset. Always serialize decimals independently
   * of the language selected in Preferences. */
  char adaptivity[32];
  const auto end = std::to_chars(adaptivity, adaptivity + sizeof(adaptivity), options.adaptivity);
  std::string settings = "quads = " + std::to_string(options.target) + "\nadaptivity = ";
  settings.append(adaptivity, end.ptr);
  settings += "\n";
  if (options.symmetry != -1) {
    if (options.symmetry < 0 || options.symmetry > 2) {
      return failure("Choose one symmetry axis");
    }
    /* Openclare checks the full surface and mirrors the positive local half. */
    settings += "symmetry = ";
    settings += "xyz"[options.symmetry];
    settings += "\n";
  }
  std::vector<float3> curves;
  std::vector<uint32_t> sizes_in;
  std::vector<uint8_t> flags;
  if (options.strength == 1.0f) {
    for (const std::vector<float3> &stroke : options.guides) {
      const size_t start = curves.size();
      for (float3 point : stroke) {
        if (options.symmetry >= 0) {
          point[options.symmetry] = std::abs(point[options.symmetry]);
        }
        if (curves.size() == start || curves.back() != point) {
          curves.push_back(point);
        }
      }
      if (curves.size() - start < 2) {
        curves.resize(start);
        continue;
      }
      const bool closed = curves.size() - start > 3 && curves[start] == curves.back();
      if (closed) {
        curves.pop_back();
      }
      sizes_in.push_back(uint32_t(curves.size() - start));
      flags.push_back(OPENCLARE_CURVE_FREE | (closed ? OPENCLARE_CURVE_CLOSED : 0));
    }
  }
  const uint32_t *groups = nullptr;
  if (options.face_sets && !surface.groups.empty()) {
    if (surface.groups.size() != surface.triangles.size()) {
      return failure("Face Sets no longer match the captured surface");
    }
    groups = reinterpret_cast<const uint32_t *>(surface.groups.data());
  }
  const std::unique_ptr<OpenclareResult, decltype(&openclare_result_free)> output(
      openclare_remesh_watched(reinterpret_cast<const float *>(surface.positions.data()),
                               surface.positions.size(),
                               reinterpret_cast<const uint32_t *>(surface.triangles.data()),
                               surface.triangles.size(),
                               nullptr,
                               0,
                               nullptr,
                               groups,
                               nullptr,
                               0,
                               curves.empty() ? nullptr :
                                                reinterpret_cast<const float *>(curves.data()),
                               sizes_in.data(),
                               flags.data(),
                               sizes_in.size(),
                               nullptr,
                               nullptr,
                               0,
                               "organic",
                               settings.c_str(),
                               check_cancel,
                               nullptr,
                               nullptr,
                               request.hurry.get(),
                               &request),
      openclare_result_free);
  if (request.cancel) {
    return failure("Quad Copy cancelled");
  }
  if (!openclare_result_ok(output.get())) {
    return failure(openclare_result_error(output.get()));
  }

  const size_t vertices = openclare_result_vertex_count(output.get());
  const size_t faces = openclare_result_face_count(output.get());
  if (!vertices || vertices > INT_MAX || !faces || faces > INT_MAX / 4 ||
      openclare_result_corner_count(output.get()) != faces * 4)
  {
    return failure("Solver did not produce a usable quad mesh");
  }
  Result result;
  result.positions.resize(vertices);
  result.faces.resize(faces);
  std::vector<uint32_t> sizes(faces);
  openclare_result_copy_positions(output.get(), reinterpret_cast<float *>(result.positions.data()));
  openclare_result_copy_faces(
      output.get(), sizes.data(), reinterpret_cast<uint32_t *>(result.faces.data()));
  if (std::any_of(sizes.begin(), sizes.end(), [](uint32_t size) { return size != 4; })) {
    return failure("Solver left non-quad faces");
  }
  return result;
}

Result solve(const Surface &surface, const Options &options, const std::stop_token stop)
{
  if (StringRef(openclare_version()) != "0.44.0") {
    return failure("This version of Quad Copy needs openclare 0.44.0");
  }
  Request request;
  /* The stage callback can stop work between stages. The hurry token also interrupts
   * the long search for integer edge lengths inside a stage. Drop partial results. */
  std::stop_callback interrupt(stop, [&]() {
    request.cancel = true;
    openclare_hurry_set(request.hurry.get());
  });
  if (std::string error = validate_input(surface, request.cancel); !error.empty()) {
    return failure(std::move(error));
  }
  Result result = remesh(surface, options, request);
  if (result.error.empty()) {
    result.error = fit_guides(options, result, request.cancel);
  }
  return result;
}

}  // namespace blender::ed::object::quad
