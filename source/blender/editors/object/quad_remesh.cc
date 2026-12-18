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

#include "BLI_kdtree.hh"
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

static std::vector<float> density_weights(const Surface &surface,
                                          const Options &options,
                                          const std::atomic_bool &cancel)
{
  /* The organic preset interpolates density logarithmically with 4:1 contrast.
   * Neutral paint maps to the midpoint, leaving curvature adaptation in charge. */
  std::vector<float> weights(options.density.size());
  for (size_t i = 0; i < weights.size(); i++) {
    weights[i] = 0.5f * std::log2(2.0f * std::clamp(options.density[i], 0.5f, 2.0f));
  }
  const int axis = options.symmetry;
  if (weights.empty() || axis < 0) {
    return weights;
  }
  /* Mirror the paint as well as the mesh. Keep explicit paint on the retained
   * side when strokes on both sides disagree. */
  KDTree<float3> *tree = kdtree_new<float3>(uint(weights.size()));
  for (int i = 0; i < int(weights.size()); i++) {
    kdtree_insert(tree, i, surface.positions[i]);
  }
  kdtree_balance(tree);
  for (int i = 0; i < int(weights.size()) && !cancel; i++) {
    float3 reflected = surface.positions[i];
    if (reflected[axis] >= 0.0f) {
      continue;
    }
    reflected[axis] *= -1.0f;
    const int other = kdtree_find_nearest<float3>(tree, reflected, nullptr);
    if (other != -1) {
      if (weights[other] == 0.5f) {
        weights[other] = weights[i];
      }
      weights[i] = weights[other];
    }
  }
  kdtree_free(tree);
  return weights;
}

static Result remesh(const Surface &surface,
                     const Options &options,
                     const int target,
                     const bool recovery,
                     Request &request)
{
  /* Match the organic comparison preset. Always serialize decimals independently
   * of the language selected in Preferences. */
  char adaptivity[32];
  const auto end = std::to_chars(adaptivity, adaptivity + sizeof(adaptivity), options.adaptivity);
  std::string settings = "quads = " + std::to_string(target) + "\nadaptivity = ";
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
  /* Keep the same input and target at every quality. Draft skips expensive
   * alternative layouts. The two fastest levels also bound the number of
   * states searched per component when closing edge loops. */
  const bool constrained = groups || options.symmetry != -1;
  const bool dense = surface.triangles.size() >= 100000;
  if (options.quality < 4 || recovery || (constrained && dense)) {
    settings += "draft = true\n";
  }
  if (options.quality == 1) {
    settings += "closing_work = 5000\n";
  }
  else if (options.quality == 2 || (constrained && !dense && !recovery)) {
    settings += "closing_work = 50000\n";
  }
  if (!options.density.empty() && options.density.size() != surface.positions.size()) {
    return failure("Density paint no longer matches the captured surface");
  }
  const std::vector<float> density = density_weights(surface, options, request.cancel);
  const std::unique_ptr<OpenclareResult, decltype(&openclare_result_free)> output(
      openclare_remesh_watched(reinterpret_cast<const float *>(surface.positions.data()),
                               surface.positions.size(),
                               reinterpret_cast<const uint32_t *>(surface.triangles.data()),
                               surface.triangles.size(),
                               nullptr,
                               0,
                               density.empty() ? nullptr : density.data(),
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
  if (options.target < 1) {
    return failure("Set a positive quad budget");
  }
  /* Count the final mesh, including all components and the mirrored half.
   * Leave headroom for integer rounding when re-solving an over-budget layout. */
  int target = options.target;
  Result result;
  for (int attempt = 0; attempt < 3; attempt++) {
    result = remesh(surface, options, target, false, request);
    if (!result.error.empty() || !options.strict || result.faces.size() <= size_t(options.target)) {
      break;
    }
    target = int(0.97 * target * options.target / double(result.faces.size()));
    if (attempt == 2 || target < 1) {
      return failure("Could not fit the strict quad limit. Increase the target or use Adaptive");
    }
  }
  if (!result.error.empty()) {
    return result;
  }
  for (int attempt = 0; attempt < 2; attempt++) {
    if (std::string error = fit_guides(options, result, request.cancel); !error.empty()) {
      return failure(std::move(error));
    }
    result.error = validate_output(surface, options, result, request.cancel);
    if (result.error.empty() || attempt == 1 || request.cancel) {
      break;
    }
    /* A different integer layout can resolve a folded corner. Rebuild once
     * from the original surface and subject it to the same acceptance tests. */
    result = remesh(surface, options, std::max(1, options.target * 9 / 10), true, request);
    if (!result.error.empty()) {
      return result;
    }
  }
  if (request.cancel || !result.error.empty()) {
    return failure(request.cancel ? "Quad Copy cancelled" : std::move(result.error));
  }
  return result;
}

}  // namespace blender::ed::object::quad
