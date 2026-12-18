/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup sim
 *
 * Contacts found and projected on the device. A broad phase lists the pairs of 16-face tiles
 * whose boxes overlap, and a block tests each listed pair face by face. Each point's
 * corrections are summed as fixed point, and pinches are chosen by atomic maxima over the CPU's
 * order of hits, so the result is the same however the hits arrive. Nothing is read back.
 */

#include <algorithm>
#include <chrono>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <numeric>
#include <optional>

#include "xpbd_cuda_contact_host.hh"
#include "xpbd_cuda_contact_types.hh"

namespace blender::xpbd {
namespace {

struct Batch {
  Vector<CudaFace> faces;
  Vector<CudaFacePairGroup> groups;
  Vector<CudaTile> tiles;
  /** Broad-phase work offsets. Large groups visit a run of tiles at once. */
  int64_t max_pairs = 0;
  bool coarse = false, small = true;
  Vector<int> pair_offsets = {0};
  /** The closed faces around each point, for its normal. */
  Array<int> normal_offsets;
  Vector<int> normal_refs;
  Span<contact::Frame::Motion> external;
  Vector<CudaPointMeta> meta;
  int particles, sweeps;
  int dynamic_faces = 0, dynamic_tiles = 0;
  /** The first tile of each face range that a group uses. */
  std::map<std::pair<int, int>, int> range_tiles;

  Batch(const World &world, const FrameInputs &inputs, Span<int> attached, int sweeps, double dt)
      : particles(int(world.particles.positions.size())), sweeps(sweeps)
  {
    /* Points outside every body never touch a face, but keep their entries defined. */
    meta.resize(particles, CudaPointMeta{{}, 0.0, -1, -1});
    for (const int b : world.bodies.index_range()) {
      for (const int i : world.bodies[b].points) {
        const double3 &p = world.particles.rest[i];
        meta[i] = {{p.x, p.y, p.z},
                   inputs.bodies[b].collision.impulse_clamp * dt,
                   world.particles.pieces[i],
                   attached.is_empty() ? -1 : attached[i]};
      }
    }
  }

  IndexRange add_faces(Span<int3> tris, bool closed, int point_offset = 0)
  {
    const IndexRange range(faces.size(), tris.size());
    for (const int3 &t : tris) {
      faces.append({{point_offset + t.x, point_offset + t.y, point_offset + t.z}, closed});
    }
    return range;
  }

  static int tile_count(const IndexRange range)
  {
    return int((range.size() + cuda_contact_tile - 1) / cuda_contact_tile);
  }

  int tiles_of(const IndexRange range)
  {
    const auto [it, added] = range_tiles.try_emplace({int(range.start()), int(range.size())},
                                                     int(tiles.size()));
    if (added) {
      for (int64_t f = range.start(); f < range.one_after_last(); f += cuda_contact_tile) {
        const int count = int(std::min<int64_t>(cuda_contact_tile, range.one_after_last() - f));
        tiles.append({int(f), count, int(range.start())});
      }
    }
    return it->second;
  }

  void pair(IndexRange a,
            IndexRange b,
            int owner_a,
            int owner_b,
            bool external,
            bool self,
            double broad,
            double distance,
            double friction,
            double static_friction,
            double dt,
            int layer_order = 0)
  {
    if (a.is_empty() || b.is_empty()) {
      return;
    }
    const int tile_a = tiles_of(a), tile_b = tiles_of(b);
    groups.append({int(a.start()),
                   int(a.size()),
                   int(b.start()),
                   int(b.size()),
                   tile_a,
                   tile_count(a),
                   tile_b,
                   tile_count(b),
                   owner_a,
                   owner_b,
                   external,
                   self,
                   layer_order,
                   broad,
                   distance,
                   friction,
                   static_friction,
                   0.1 * dt});
    const int na = tile_count(a), nb = tile_count(b);
    small &= !self && na <= cuda_contact_small_tiles && nb <= cuda_contact_small_tiles;
    max_pairs += int64_t(na) * nb;
    const bool grouped = nb >= cuda_contact_coarse_threshold;
    coarse |= grouped;
    const int runs = grouped ? (tile_b + nb - 1) / cuda_contact_tile -
                                   tile_b / cuda_contact_tile + 1 :
                               nb;
    if (max_pairs <= INT_MAX) {
      pair_offsets.append(pair_offsets.last() + na * runs);
    }
  }

  /* Split the longest centroid axis at a tile boundary. Positions only
   * affect search efficiency. The device refits bounds on every motion. */
  Array<CudaTileFace> spatial_order() const
  {
    Array<double3> points(meta.size());
    for (int i = 0; i < particles; i++) {
      const auto &v = meta[i].rest;
      points[i] = double3(v.x, v.y, v.z);
    }
    int start = particles;
    for (const auto &motion : external) {
      const auto &positions = motion.to->positions;
      points.as_mutable_span().slice(start, positions.size()).copy_from(positions);
      start += positions.size();
    }
    Array<double3> centers(faces.size());
    Array<CudaTileFace> order(faces.size(), CudaTileFace{});
    for (const int i : faces.index_range()) {
      const auto &v = faces[i].v;
      centers[i] = (points[v[0]] + points[v[1]] + points[v[2]]) / 3.0;
      order[i].id = i;
    }
    const auto partition = [&](auto &recurse, const int first, const int size) -> void {
      CudaTileFace *items = order.data() + first;
      if (size <= cuda_contact_tile) {
        /* The first incident face must win an equal-depth pinch. */
        std::sort(items, items + size, [](auto &a, auto &b) { return a.id < b.id; });
        for (int i = 0; i < size; i++) {
          const auto &v = faces[items[i].id].v;
          for (int j = 0; j < size; j++) {
            const auto &w = faces[items[j].id].v;
            for (int k = 0; k < 3; k++) {
              if (v[k] == w[0] || v[k] == w[1] || v[k] == w[2]) {
                items[i].incident[k] |= 1u << j;
                items[i].adjacent |= 1u << j;
              }
            }
          }
        }
        return;
      }
      double3 lo = centers[items[0].id], hi = lo;
      for (int i = 1; i < size; i++) {
        const double3 p = centers[items[i].id];
        for (int j = 0; j < 3; j++) {
          lo[j] = std::min(lo[j], p[j]);
          hi[j] = std::max(hi[j], p[j]);
        }
      }
      const double3 extent = hi - lo;
      int axis = extent.y > extent.x ? 1 : 0;
      if (extent.z > extent[axis]) {
        axis = 2;
      }
      const int mid = ((size + cuda_contact_tile - 1) / cuda_contact_tile / 2) * cuda_contact_tile;
      std::nth_element(items, items + mid, items + size, [&](auto &a, auto &b) {
        return centers[a.id][axis] < centers[b.id][axis];
      });
      recurse(recurse, first, mid);
      recurse(recurse, first + mid, size - mid);
    };
    for (const auto &entry : range_tiles) {
      partition(partition, entry.first.first, entry.first.second);
    }
    return order;
  }

  void finish_normals()
  {
    const int vertices = int(meta.size());
    normal_offsets = Array<int>(vertices + 1, 0);
    for (const CudaFace &f : faces) {
      if (f.closed) {
        for (const int v : f.v) {
          normal_offsets[v + 1]++;
        }
      }
    }
    std::partial_sum(normal_offsets.begin(), normal_offsets.end(), normal_offsets.begin());
    Array<int> next(normal_offsets);
    normal_refs.resize(normal_offsets.last());
    for (const int i : faces.index_range()) {
      const CudaFace &f = faces[i];
      if (f.closed) {
        for (const int v : f.v) {
          normal_refs[next[v]++] = i;
        }
      }
    }
  }
};

class Contacts final : public CudaContacts {
 public:
  Contacts(CUstream stream, int processors) : stream(stream), processors(processors)
  {
    /* For tests: start with room for this many hits and tile pairs, so that searches overflow. */
    if (const char *room = getenv("XPBD_CUDA_CONTACT_ROOM")) {
      start_room = unsigned(std::max(1, atoi(room)));
    }
  }
  CUstream stream;
  /** Streaming multiprocessors, to size the searches that read their counts on the device. */
  int processors;
  CUresult status = CUDA_SUCCESS;
  CUfunction sample{}, prepare{}, normals{}, tiles{}, small_pairs{}, broad{}, find{};
  CUfunction pinch{}, pick{}, project{}, apply{};
  struct Buffer {
    CUdeviceptr ptr = 0;
    size_t size = 0;
  };
  enum Slot {
    Positions,
    Previous,
    EndpointA,
    EndpointB,
    Boxes,
    FaceNormals,
    Normals,
    TileBounds,
    ExternalBoxes,
    ExternalNormals,
    ExternalTiles,
    CoarseBounds,
    ExternalCandidates,
    Pairs,
    Counters,
    Hits,
    PinchDepths,
    PinchTies,
    Sums,
    Counts,
    Supports,
    NextSupports,
    SlotCount
  };
  std::array<Buffer, SlotCount> buffers{};
  /* The external coordinate arrays are shared across all contact batches. */
  struct ExternalPositions {
    int offset = -1, count = 0;
    std::shared_ptr<const Array<float3>> local;
    Array<double3> a, b;
    CudaColliderMotion pose{};
    bool moving = false;
  };
  Array<ExternalPositions> tails;
  int tail_particles = -1, tail_size = 0;
  /** Counters on the device: hits and tile pairs of the current search, then the most of each
   * that any search found and whether one dropped some, since #overflowed last read them. */
  enum Counter { HitCount, PairCount, MostHits, MostPairs, Dropped, CounterCount };
  /** What describes one kind of search. It rarely changes, so it is uploaded when it does. */
  enum Shape { Meta, Faces, Groups, Tiles, Order, PairOffsets, NormalOffsets, NormalRefs, ShapeCount };
  struct Topology {
    std::array<Vector<char>, ShapeCount> host;
    std::array<Buffer, ShapeCount> device;
  };
  /** By kind of search (between bodies, against colliders, self) and body. */
  std::map<std::pair<int, int>, Topology> topologies;
  const Topology *prepared = nullptr;
  /** Hits the buffer holds, and tile pairs the broad phase can list. */
  unsigned capacity = 0, pair_capacity = 0;
  /** The least room for hits and tile pairs. */
  unsigned start_room = 65536;
  int active_particles = 0;

  /* Filters, attachments, rest areas and collider samples are fixed between
   * predictions. Retain at most one external layout and one between bodies.
   * Positions, swept bounds and actual hits must still follow every projection. */
  std::optional<Batch> between_layout, external_layout;
  Vector<int> external_bodies;

  void begin_substep() override
  {
    between_layout.reset();
    external_layout.reset();
    external_bodies.clear();
  }

  ~Contacts() override
  {
    for (const Buffer &buffer : buffers) {
      if (buffer.ptr) {
        cuMemFree(buffer.ptr);
      }
    }
    for (const auto &item : topologies) {
      for (const Buffer &buffer : item.second.device) {
        if (buffer.ptr) {
          cuMemFree(buffer.ptr);
        }
      }
    }
  }

  /** Grow \a b to hold \a bytes. Returns whether it was reallocated. */
  bool reserve(Buffer &b, size_t bytes)
  {
    bytes = std::max<size_t>(bytes, 16);
    if (status != CUDA_SUCCESS || b.size >= bytes) {
      return false;
    }
    CUdeviceptr grown = 0;
    status = cuMemAlloc(&grown, bytes);
    if (status != CUDA_SUCCESS) {
      return false;
    }
    if (b.ptr) {
      /* This waits for the work that may still use it. */
      cuMemFree(b.ptr);
    }
    b = {grown, bytes};
    return true;
  }
  CUdeviceptr reserve(Slot slot, size_t bytes)
  {
    reserve(buffers[slot], bytes);
    return buffers[slot].ptr;
  }
  /** A buffer that starts out as zeros. The kernels that use it leave it so. */
  CUdeviceptr reserve_zeroed(Slot slot, size_t bytes)
  {
    if (reserve(buffers[slot], bytes)) {
      memset(buffers[slot].ptr, 0, buffers[slot].size);
    }
    return buffers[slot].ptr;
  }
  void memset(CUdeviceptr ptr, unsigned char value, size_t bytes)
  {
    if (status == CUDA_SUCCESS && bytes) {
      status = cuMemsetD8Async(ptr, value, bytes, stream);
    }
  }
  void write(CUdeviceptr ptr, const void *data, size_t bytes)
  {
    if (status == CUDA_SUCCESS && bytes) {
      status = cuMemcpyHtoDAsync(ptr, data, bytes, stream);
    }
  }
  void sync()
  {
    const CUresult finished = cuStreamSynchronize(stream);
    if (status == CUDA_SUCCESS) {
      status = finished;
    }
  }
  /* Trim the unchanged prefix and suffix of a deforming sample. A localized
   * edit costs one contiguous transfer, even on a large mesh. */
  bool upload_range(CUdeviceptr destination, Array<double3> &stored, Span<double3> points)
  {
    int first = 0, end = int(points.size());
    if (stored.size() == end) {
      if (std::memcmp(stored.data(), points.data(), points.size_in_bytes()) == 0) {
        return false;
      }
      while (first < end && stored[first] == points[first]) {
        first++;
      }
      while (end > first && stored[end - 1] == points[end - 1]) {
        end--;
      }
    }
    else {
      stored.reinitialize(end);
    }
    stored.as_mutable_span().slice(first, end - first).copy_from(points.slice(first, end - first));
    write(destination + first * sizeof(double3),
          stored.data() + first,
          (end - first) * sizeof(double3));
    return true;
  }

  bool upload_tails(CUdeviceptr p, CUdeviceptr old, const Batch &batch)
  {
    const int total = int(batch.meta.size()) - batch.particles;
    if (tail_particles != batch.particles || tail_size != total ||
        tails.size() != batch.external.size())
    {
      tails = Array<ExternalPositions>(batch.external.size());
      tail_size = total;
    }
    bool updated = false;
    int start = 0;
    for (const int index : batch.external.index_range()) {
      const auto &motion = batch.external[index];
      const auto &to = *motion.to;
      int count = int(to.positions.size());
      ExternalPositions &state = tails[index];
      const bool moving = motion.from && count >= 512;
      if (state.offset != start || state.count != count || state.moving != moving) {
        state = {};
        state.offset = start;
        state.count = count;
        state.moving = moving;
      }
      const size_t offset = size_t(start) * sizeof(double3);
      CUdeviceptr current = p + offset, previous = old + offset;
      start += count;
      if (!moving) {
        updated |= upload_range(current, state.a, motion.from ? motion.current : to.positions);
        updated |= upload_range(previous, state.b, motion.from ? motion.previous : to.positions);
        continue;
      }

      /* EndpointA can hold either local floats or world-space doubles. */
      CUdeviceptr a = reserve(EndpointA, sizeof(double3) * total) + offset;
      CUdeviceptr b = 0, local = 0;
      const auto &from = *motion.from;
      CudaColliderMotion pose{};
      pose.start = motion.start;
      pose.sparse = motion.changed.size() < count / 2;
      pose.end = motion.end;
      bool changed = false;
      if (motion.rigid && to.local_positions && from.local_positions == to.local_positions) {
        local = a;
        if (state.local != to.local_positions) {
          state.local = to.local_positions;
          state.a = {};
          write(local, state.local->data(), sizeof(float3) * count);
          changed = true;
        }
        std::memcpy(pose.from.matrix, from.object_to_world.ptr(), sizeof(pose.from.matrix));
        std::memcpy(pose.to.matrix, to.object_to_world.ptr(), sizeof(pose.to.matrix));
        pose.from.scale = from.meters_per_unit;
        pose.to.scale = to.meters_per_unit;
      }
      else {
        state.local.reset();
        b = reserve(EndpointB, sizeof(double3) * total) + offset;
        changed = upload_range(a, state.a, from.positions);
        changed |= upload_range(b, state.b, to.positions);
      }
      if (changed || std::memcmp(&state.pose, &pose, sizeof(pose)) != 0) {
        launch(sample, blocks(count, 128), 128, local, a, b, previous, current, pose, count);
        updated = true;
        state.pose = pose;
      }
    }
    BLI_assert(start == total);
    tail_particles = status == CUDA_SUCCESS ? batch.particles : -1;
    return updated;
  }

  /** The device copy of \a data, uploaded only when it differs from the last upload. */
  template<typename T>
  CUdeviceptr shape(Topology &topology, Shape kind, Span<T> data, bool *changed = nullptr)
  {
    const size_t bytes = data.size() * sizeof(T);
    Vector<char> &host = topology.host[kind];
    Buffer &device = topology.device[kind];
    if (device.ptr && size_t(host.size()) == bytes &&
        (bytes == 0 || std::memcmp(host.data(), data.data(), bytes) == 0))
    {
      return device.ptr;
    }
    if (changed) {
      *changed = true;
    }
    reserve(device, bytes);
    host.resize(int64_t(bytes));
    if (bytes) {
      std::memcpy(host.data(), data.data(), bytes);
    }
    write(device.ptr, data.data(), bytes);
    return device.ptr;
  }
  template<typename... Args> void launch(CUfunction kernel, int grid, int block, Args &...args)
  {
    if (status == CUDA_SUCCESS && grid > 0) {
      void *params[] = {static_cast<void *>(&args)...};
      status = cuLaunchKernel(kernel, grid, 1, 1, block, 1, 1, 0, stream, params, nullptr);
    }
  }
  static int blocks(const int64_t count, const int block)
  {
    return count > 0 ? int(1 + (count - 1) / block) : 0;
  }
  /** Room for half again as many hits, so that the next frame rarely runs out. */
  static unsigned grown(const unsigned long long hits)
  {
    return unsigned(std::min<unsigned long long>(hits + hits / 2 + 1024, UINT_MAX / 2));
  }

  CUresult run(Batch &batch,
               Topology &topology,
               CUdeviceptr world_positions,
               CUdeviceptr world_previous,
               CUdeviceptr world_masses,
               bool deferred,
               const Array<int> *sticking_faces = nullptr)
  {
    if (batch.groups.is_empty()) {
      return CUDA_SUCCESS;
    }
    /* Each hit's place in the CPU's order must fit in 64 bits. */
    if (batch.faces.size() >= (1 << 24) || batch.groups.size() >= (1 << 12) ||
        batch.max_pairs > INT_MAX) {
      return CUDA_ERROR_NOT_SUPPORTED;
    }
    status = CUDA_SUCCESS;
    /* Opt-in diagnostic only. Synchronizing each stage perturbs normal playback. */
    static const bool profile = std::getenv("XPBD_CUDA_CONTACT_PROFILE") != nullptr;
    using Clock = std::chrono::steady_clock;
    const auto timestamp = [&]() {
      if (profile) {
        sync();
        return Clock::now();
      }
      return Clock::time_point{};
    };
    const auto start = timestamp();
    int vertices = int(batch.meta.size()), particles = batch.particles,
        faces_num = int(batch.faces.size()), tiles_num = int(batch.tiles.size()),
        groups_num = int(batch.groups.size());
    const int pairs_num = int(batch.max_pairs);
    CudaPositions p{reinterpret_cast<const CudaVec *>(world_positions), nullptr, particles};
    CudaPositions old{reinterpret_cast<const CudaVec *>(world_previous), nullptr, particles};
    const bool external = !batch.external.is_empty();
    bool updated = false;
    if (external) {
      const size_t bytes = size_t(vertices - particles) * sizeof(double3);
      CUdeviceptr current = reserve(Positions, bytes), previous = reserve(Previous, bytes);
      updated = upload_tails(current, previous, batch);
      p.external = reinterpret_cast<const CudaVec *>(current);
      old.external = reinterpret_cast<const CudaVec *>(previous);
    }
    /* The adjacency list depends only on the closed face indices and vertex count.
     * Normals themselves still follow the latest positions on the device. */
    bool rebuild =
        size_t(topology.host[NormalOffsets].size()) != (size_t(vertices) + 1) * sizeof(int);
    CUdeviceptr faces = shape(topology, Faces, batch.faces.as_span(), &rebuild);
    if (rebuild) {
      batch.finish_normals();
      shape(topology, NormalOffsets, batch.normal_offsets.as_span());
      shape(topology, NormalRefs, batch.normal_refs.as_span());
    }
    bool layout_changed = rebuild;
    CUdeviceptr tile_list = shape(topology, Tiles, batch.tiles.as_span(), &layout_changed);
    if (layout_changed) {
      const Array<CudaTileFace> order = batch.spatial_order();
      shape(topology, Order, order.as_span());
      updated = true;
    }
    CUdeviceptr order = topology.device[Order].ptr;
    CUdeviceptr meta = shape(topology, Meta, batch.meta.as_span()),
                groups = shape(topology, Groups, batch.groups.as_span(), &updated),
                pair_offsets = shape(topology, PairOffsets, batch.pair_offsets.as_span()),
                normal_offsets = topology.device[NormalOffsets].ptr,
                normal_refs = topology.device[NormalRefs].ptr;
    CUdeviceptr boxes = reserve(
        external ? ExternalBoxes : Boxes, size_t(faces_num) * sizeof(CudaBounds));
    CUdeviceptr face_n = reserve(FaceNormals, size_t(faces_num) * sizeof(CudaVec));
    CUdeviceptr point_n = reserve(
        external ? ExternalNormals : Normals, size_t(vertices) * sizeof(CudaVec));
    CUdeviceptr tile_bounds = reserve(
        external ? ExternalTiles : TileBounds, size_t(tiles_num) * sizeof(CudaBounds));
    /* Every tile pair could overlap, but few do, so the list starts smaller and grows. */
    pair_capacity = std::max(pair_capacity, start_room);
    unsigned pair_room = std::min(unsigned(pairs_num), pair_capacity);
    capacity = std::max(capacity, start_room);
    CUdeviceptr pairs = reserve(Pairs, size_t(pair_room) * sizeof(CudaTilePair));
    CUdeviceptr hits = reserve(Hits, size_t(capacity) * sizeof(CudaContact));
    CUdeviceptr counters = reserve_zeroed(Counters, CounterCount * sizeof(unsigned long long));
    CUdeviceptr hit_count = counters + HitCount * sizeof(unsigned long long),
                pair_count = counters + PairCount * sizeof(unsigned long long),
                stats = counters + MostHits * sizeof(unsigned long long);
    /* Each contact iteration moves particles, never the collider. Keep its
     * boxes, vertex normals and tile bounds across intervening internal passes.
     * Topology, replay and a new substep can each invalidate the tail. */
    const bool reuse = external && prepared == &topology && !updated && !rebuild;
    int face_count = reuse ? batch.dynamic_faces : faces_num;
    int point_count = reuse ? particles : vertices;
    int tile_count = reuse ? batch.dynamic_tiles : tiles_num;
    launch(prepare, blocks(face_count, 128), 128, p, old, faces, boxes, face_n, face_count);
    launch(normals, blocks(point_count, 128), 128,
           face_n, normal_offsets, normal_refs, point_n, point_count);
    launch(tiles, blocks(int64_t(tile_count) * cuda_contact_tile, 128), 128,
           boxes, tile_list, order, tile_bounds, tile_count);
    if (external) {
      prepared = status == CUDA_SUCCESS ? &topology : nullptr;
    }
    CUdeviceptr coarse_bounds = 0;
    if (batch.coarse) {
      const int count = blocks(tiles_num, cuda_contact_tile);
      coarse_bounds = reserve(CoarseBounds, size_t(count) * sizeof(CudaBounds));
      CUdeviceptr contiguous = 0;
      launch(tiles,
             blocks(int64_t(count) * cuda_contact_tile, 128),
             128,
             tile_bounds,
             contiguous,
             contiguous,
             coarse_bounds,
             tiles_num);
    }
    /* Bound optional storage for very large surfaces. Only external batches
     * can reuse a run: its collider samples must match the prepared layout. */
    const size_t run_bytes = size_t(batch.pair_offsets.last()) * sizeof(CudaCandidateRun);
    CUdeviceptr candidates = 0;
    int reuse_runs = 0;
    if (external && batch.coarse && run_bytes <= 16 * 1024 * 1024) {
      const bool allocated = reserve(buffers[ExternalCandidates], run_bytes);
      candidates = buffers[ExternalCandidates].ptr;
      reuse_runs = reuse && !allocated;
    }
    const int find_grid = std::min(pairs_num, processors * 8);
    const auto search = [&](const bool broad_phase) {
      /* The tile pair count follows the hit count. */
      memset(hit_count, 0, (broad_phase ? 2 : 1) * sizeof(uint64_t));
      if (broad_phase && batch.small && groups_num >= 4) {
        launch(small_pairs, groups_num, cuda_contact_small_tiles,
               tile_bounds, groups, pairs, pair_count, pair_room);
      }
      else if (broad_phase) {
        launch(broad,
               blocks(batch.pair_offsets.last(), 128),
               128,
               tile_bounds,
               coarse_bounds,
               candidates,
               reuse_runs,
               groups,
               pair_offsets,
               groups_num,
               pairs,
               pair_count,
               pair_room);
      }
      launch(find,
             find_grid,
             256,
             p,
             old,
             world_masses,
             meta,
             faces,
             order,
             boxes,
             point_n,
             groups,
             pairs,
             pair_count,
             pair_room,
             hits,
             hit_count,
             capacity);
    };
    search(true);
    /* Unless deferred, check the counts now and search again with room for what didn't fit. */
    while (!deferred && status == CUDA_SUCCESS) {
      uint64_t found[2] = {0, 0};
      status = cuMemcpyDtoHAsync(found, hit_count, sizeof(found), stream);
      sync();
      const uint64_t listed = uint32_t(found[1]);
      if (status != CUDA_SUCCESS || (found[0] <= capacity && listed <= pair_room)) {
        break;
      }
      if (found[0] >= UINT_MAX / 2) {
        return CUDA_ERROR_OUT_OF_MEMORY;
      }
      const bool rebuild_pairs = listed > pair_room;
      if (rebuild_pairs) {
        pair_capacity = grown(listed);
        pair_room = std::min(unsigned(pairs_num), pair_capacity);
        pairs = reserve(Pairs, size_t(pair_room) * sizeof(CudaTilePair));
      }
      if (found[0] > capacity) {
        capacity = grown(found[0]);
        hits = reserve(Hits, size_t(capacity) * sizeof(CudaContact));
      }
      search(rebuild_pairs);
    }
    const auto searched = timestamp();
    /* A batch is either all against colliders, each with its own pinches, or has none. */
    /* A pinched point has nonzero mass, hence belongs to exactly one body.
     * Sharing a collider slot across bodies cannot mix their point indices. */
    const size_t slots = std::max<int64_t>(1, batch.external.size()) * vertices;
    CUdeviceptr depths = reserve(PinchDepths, slots * sizeof(unsigned long long));
    CUdeviceptr ties = reserve(PinchTies, slots * sizeof(unsigned long long));
    memset(depths, 0, slots * sizeof(unsigned long long));
    memset(ties, 0xff, slots * sizeof(unsigned long long));
    const int stride_grid = std::min(blocks(capacity, 128), processors * 16);
    launch(pinch,
           stride_grid,
           128,
           hits,
           hit_count,
           capacity,
           pair_count,
           pair_room,
           groups,
           vertices,
           depths,
           stats);
    launch(pick, stride_grid, 128, hits, hit_count, capacity, groups, vertices, depths, ties);
    CUdeviceptr sums = reserve_zeroed(Sums, size_t(particles) * 3 * sizeof(unsigned long long));
    CUdeviceptr counts = reserve_zeroed(Counts, size_t(particles) * sizeof(int));
    /* Keep anchors resident. The host copy still describes the frame start
     * until the overflow check commits a successful solve. */
    CUdeviceptr supports = 0, next = 0;
    if (sticking_faces) {
      const size_t bytes = size_t(particles) * sizeof(int);
      supports = reserve(Supports, bytes);
      next = reserve(NextSupports, bytes);
      if (!active_particles) {
        if (sticking_faces->size() == particles) {
          write(supports, sticking_faces->data(), bytes);
        }
        else {
          memset(supports, 0, bytes);
        }
        active_particles = particles;
      }
      memset(next, 0, bytes);
    }
    for (int i = 0; i < batch.sweeps; i++) {
      CUdeviceptr output = i == batch.sweeps - 1 ? next : 0;
      launch(project,
             stride_grid,
             128,
             p,
             old,
             world_masses,
             hits,
             hit_count,
             capacity,
             groups,
             vertices,
             ties,
             particles,
             sums,
             counts,
             supports,
             output);
      launch(apply, blocks(particles, 128), 128, world_positions, meta, sums, counts, particles);
    }
    if (profile) {
      const auto finished = timestamp();
      using Micros = std::chrono::duration<double, std::micro>;
      std::fprintf(stderr,
                   "contact %s %.2f %.2f\n",
                   external ? "external" : (sticking_faces ? "between" : "self"),
                   Micros(searched - start).count(),
                   Micros(finished - searched).count());
    }
    if (sticking_faces) {
      std::swap(buffers[Supports], buffers[NextSupports]);
    }
    return status;
  }

  CUresult overflowed(bool &result, Array<int> &sticking_faces) override
  {
    result = false;
    const CUdeviceptr counters = buffers[Counters].ptr;
    if (!counters) {
      return CUDA_SUCCESS;
    }
    status = CUDA_SUCCESS;
    uint64_t read[3] = {0, 0, 0};
    const CUdeviceptr stats = counters + MostHits * sizeof(uint64_t);
    status = cuMemcpyDtoHAsync(read, stats, sizeof(read), stream);
    Array<int> completed(active_particles);
    if (active_particles && status == CUDA_SUCCESS) {
      status = cuMemcpyDtoHAsync(completed.data(),
                                 buffers[Supports].ptr,
                                 size_t(active_particles) * sizeof(int),
                                 stream);
    }
    active_particles = 0;
    sync();
    memset(stats, 0, sizeof(read));
    if (status != CUDA_SUCCESS) {
      return status;
    }
    result = read[2] != 0;
    if (!result) {
      sticking_faces = std::move(completed);
    }
    if (read[0] >= UINT_MAX / 2 || read[1] >= UINT_MAX / 2) {
      return CUDA_ERROR_OUT_OF_MEMORY;
    }
    if (read[0] > capacity / 4 * 3) {
      capacity = grown(read[0]);
    }
    if (read[1] > pair_capacity / 4 * 3) {
      pair_capacity = grown(read[1]);
    }
    return status;
  }

  CUresult solve(const World &world,
                 const FrameInputs &inputs,
                 const contact::Frame &frame,
                 Span<int> attached,
                 Span<int> bodies,
                 double dt,
                 CUdeviceptr positions,
                 CUdeviceptr previous,
                 CUdeviceptr masses,
                 bool deferred) override
  {
    if (bodies.is_empty()) {
      if (between_layout) {
        return run(*between_layout, topologies[{0, -1}], positions, previous, masses, deferred,
                   &world.sticking_faces);
      }
      Batch &batch = between_layout.emplace(world, inputs, attached, contact::between_sweeps, dt);
      Array<IndexRange> ranges(world.bodies.size());
      double margin = 0;
      for (const int b : world.bodies.index_range()) {
        const auto &s = world.bodies[b].surface;
        const bool closed = !s.outward_faces.is_empty();
        ranges[b] = batch.add_faces(closed ? s.outward_faces.as_span() : s.object_faces.as_span(),
                                    closed);
        const Array<int> weights = contact::face_area_weights(s.object_faces, world.particles.rest);
        for (const int i : weights.index_range()) {
          batch.faces[ranges[b].start() + i].area_weight = weights[i];
        }
        margin = std::max(margin, inputs.bodies[b].collision.distance);
      }
      const auto held = [&](int b, int other) {
        return !attached.is_empty() &&
               std::all_of(batch.faces.begin() + ranges[b].start(),
                           batch.faces.begin() + ranges[b].one_after_last(),
                           [&](const CudaFace &f) {
                             return attached[f.v[0]] == other && attached[f.v[1]] == other &&
                                    attached[f.v[2]] == other;
                           });
      };
      for (const int a : world.bodies.index_range()) {
        for (int b = a + 1; b < world.bodies.size(); b++) {
          if (ranges[a].is_empty() || ranges[b].is_empty() || held(a, b) || held(b, a)) {
            continue;
          }
          const auto &ca = inputs.bodies[a].collision, &cb = inputs.bodies[b].collision;
          if (!contact::accepts(ca.filter, cb.filter)) {
            continue;
          }
          batch.pair(ranges[a],
                     ranges[b],
                     a,
                     b,
                     false,
                     false,
                     margin,
                     std::max(ca.distance, cb.distance),
                     contact::mix_friction(ca.self_friction, cb.self_friction),
                     contact::mix_friction(ca.static_friction, cb.static_friction),
                     dt,
                     contact::layer_order(ca.filter, cb.filter));
        }
      }
      return run(batch, topologies[{0, -1}], positions, previous, masses, deferred,
                 &world.sticking_faces);
    }
    const int body = bodies.first();
    const auto &surface = world.bodies[body].surface;
    const auto &settings = inputs.bodies[body].collision;
    if (!surface.object_faces.is_empty() && !frame.motions().is_empty()) {
      Topology &topology = topologies[{1, bodies.size() == 1 ? body : -1}];
      if (external_layout && bodies == external_bodies.as_span()) {
        return run(*external_layout, topology, positions, previous, masses, deferred);
      }
      external_bodies.clear();
      Batch &batch = external_layout.emplace(world, inputs, Span<int>{}, 1, dt);
      batch.external = frame.motions();
      Vector<IndexRange> ranges;
      for (const int index : bodies) {
        const auto &s = world.bodies[index].surface;
        const bool closed = !s.outward_faces.is_empty();
        ranges.append(batch.add_faces(
            closed ? s.outward_faces.as_span() : s.object_faces.as_span(), closed));
      }
      for (const IndexRange range : ranges) {
        batch.tiles_of(range);
      }
      batch.dynamic_faces = int(batch.faces.size());
      batch.dynamic_tiles = int(batch.tiles.size());
      for (const int j : batch.external.index_range()) {
        const auto &motion = batch.external[j];
        const auto &c = *motion.to;
        const IndexRange b = batch.add_faces(
            motion.outward ? motion.outward->as_span() : c.faces->as_span(),
            bool(motion.outward),
            int(batch.meta.size()));
        batch.meta.append_n_times(CudaPointMeta{{}, 0, -1, -1}, c.positions.size());
        for (const int i : bodies.index_range()) {
          const auto &collision = inputs.bodies[bodies[i]].collision;
          if (!contact::accepts(collision.filter, c.filter)) {
            continue;
          }
          const double dist = collision.distance + c.thickness;
          batch.pair(
              ranges[i], b, -1, j, true, false, dist, dist, c.friction, 1.25 * c.friction, dt);
        }
      }
      /* Preserve the per-body limits of the packed contact ordering key. */
      if (bodies.size() > 1 && (batch.groups.size() >= (1 << 12) ||
                                batch.faces.size() >= (1 << 24) || batch.max_pairs > INT_MAX))
      {
        for (const int index : bodies) {
          const CUresult result = solve(world, inputs, frame, attached, {&index, 1}, dt,
                                        positions, previous, masses, deferred);
          if (result != CUDA_SUCCESS) {
            return result;
          }
        }
        return CUDA_SUCCESS;
      }
      /* The fast return must never bypass the following self search. */
      if (surface.self_faces.is_empty()) {
        external_bodies.extend(bodies);
      }
      const CUresult result = run(batch, topology, positions, previous, masses, deferred);
      if (result != CUDA_SUCCESS || bodies.size() > 1) {
        return result;
      }
    }
    if (!surface.self_faces.is_empty()) {
      Batch batch(world, inputs, {}, 1, dt);
      for (const int i : world.bodies[body].points) {
        batch.meta[i].clamp = settings.self_impulse_clamp * dt;
      }
      const IndexRange a = batch.add_faces(surface.self_faces, false);
      batch.pair(a,
                 a,
                 -1,
                 -1,
                 false,
                 true,
                 settings.self_distance,
                 settings.self_distance,
                 settings.self_friction,
                 settings.static_friction,
                 dt);
      return run(batch, topologies[{2, body}], positions, previous, masses, deferred);
    }
    return CUDA_SUCCESS;
  }
};

}  // namespace

std::unique_ptr<CudaContacts> create_cuda_contacts(CUmodule module,
                                                   CUstream stream,
                                                   CUresult &status)
{
  CUdevice device = 0;
  int processors = 0;
  status = cuCtxGetDevice(&device);
  if (status == CUDA_SUCCESS) {
    status = cuDeviceGetAttribute(&processors, CU_DEVICE_ATTRIBUTE_MULTIPROCESSOR_COUNT, device);
  }
  if (status != CUDA_SUCCESS) {
    return nullptr;
  }
  auto c = std::make_unique<Contacts>(stream, std::max(processors, 1));
  for (auto [kernel, name] : {std::pair{&c->sample, "xpbd_contact_motion"},
                              {&c->prepare, "xpbd_contact_prepare"},
                              {&c->normals, "xpbd_contact_normals"},
                              {&c->tiles, "xpbd_contact_tiles"},
                              {&c->small_pairs, "xpbd_contact_small_pairs"},
                              {&c->broad, "xpbd_contact_broad"},
                              {&c->find, "xpbd_contact_find"},
                              {&c->pinch, "xpbd_contact_pinch"},
                              {&c->pick, "xpbd_contact_pick"},
                              {&c->project, "xpbd_contact_project"},
                              {&c->apply, "xpbd_contact_apply"}})
  {
    status = cuModuleGetFunction(kernel, module, name);
    if (status != CUDA_SUCCESS) {
      return nullptr;
    }
  }
  return c;
}

}  // namespace blender::xpbd
