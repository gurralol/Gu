/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <chrono>
#include <vector>

#include "BLI_math_matrix_types.hh"
#include "BLI_math_vector_types.hh"
#include "SIM_xpbd_rigid.hh"
#include "SIM_xpbd_contact.hh"

namespace blender::xpbd::rigid {
struct RigidBody;
}

namespace blender::xpbd::liquid {

/** Opt-in cumulative process timings for full-shot benchmarks. */
class Profile {
 public:
  enum Stage { Search, Density, Boundary, Mesh, Transfer, Read, Write, Count };

 private:
  using Clock = std::chrono::steady_clock;
  Clock::time_point start_;
  Stage stage_;
  static const bool enabled_;

 public:
  explicit Profile(Stage stage) : stage_(stage)
  {
    if (enabled_) {
      start_ = Clock::now();
    }
  }
  void switch_to(Stage next)
  {
    if (enabled_) {
      record();
      stage_ = next;
    }
  }
  ~Profile()
  {
    if (enabled_) {
      record();
    }
  }

 private:
  void record();
};

enum class WhitewaterType { Spray = 1, Foam = 2, Bubble = 3 };

struct WhitewaterPoint {
  int parent;
  WhitewaterType type;
  float3 offset;
  float radius;
};

struct GridSample {
  double weight = 0;
  double3 velocity = double3(0);
};

struct Patch {
  unsigned char size, edges[36];
};

struct Output {
  int3 origin, size;
  std::vector<GridSample> samples;
  std::vector<Patch> patches;
  std::vector<WhitewaterPoint> points;
};

/** Stateless display samples from interleaved world positions and velocities in scene units. */
std::vector<WhitewaterPoint> whitewater(Span<float3> particles,
                                        double spacing,
                                        double meters_per_unit);

/** Separate indices keep liquid particles out of the deformable constraint topology. */
struct Flow {
  double4x4 transform = double4x4::identity();
  double rate = 0, inherit = 0, height = 0;
  bool operator==(const Flow &) const = default;
};

Flow interpolate(const Flow &a, const Flow &b, double t);

struct Receiver {
  double drying = 0;
  int capacity = 0;
  double evaporation = 0;
  double adhesion = 0;
  bool operator==(const Receiver &) const = default;
};

struct Retention {
  int count = 0;
  double elapsed = 0;
};

struct State {
  std::vector<Retention> retained;
  int stored = 0, evaporated = 0, released = 0;
  std::vector<int> ids;
  int next_id = 0, drained = 0;
  double remainder = 0;
  bool limited = false;
  std::vector<double3> positions, velocities;
  /** Indexed by the receiving world's points, independent of the liquid particle count. */
  std::vector<float> wetness;
};

double rest_density();

struct Boundaries {
  contact::Filter filter;
  bool collide = true;
  bool floor = false;
  double height = 0, friction = 0;

  bool operator==(const Boundaries &) const = default;
};

/** Scene liquid in meters and seconds. The reference tests can supply fixed tank bounds. */
struct Tank {
  double3 lower, upper;
  double spacing;
  int iterations = 5;
  bool bounded = true;
  Boundaries boundaries;
  int live_bodies = 0;
  int capacity = 0;
  bool drain = false;
  std::vector<double3> emitter;
  void update_flow(const Flow &from, const Flow &to, double dt);
  std::vector<Receiver> receivers;
  std::vector<int> recipients, owners;
  double particle_mass() const
  {
    return density * spacing * spacing * spacing;
  }
  void exchange(MutableSpan<double3> points,
                Span<double3> previous,
                MutableSpan<double> inverse_mass,
                Span<double> dry,
                Span<float> exposure,
                double dt);
  std::vector<int> recorded_surfaces;
  double density = 1000;
  /** Dynamic viscosity in Pa s and pairwise surface tension in N/m. */
  double viscosity = 0, surface_tension = 0;
  int box_member = -1;
  double3 half_extent = double3(0.15);
  State initial, state;

  void step(const double3 &gravity,
            double dt,
            rigid::Body *box = nullptr,
            const contact::Frame *colliders = nullptr,
            Span<rigid::RigidBody *> bodies = {},
            Span<contact::MovingSurface> surfaces = {});
  /** Largest excess kernel density away from walls and the free surface. */
  double compression(double surface_height) const;
};

}  // namespace blender::xpbd::liquid
