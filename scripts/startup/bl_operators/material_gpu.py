# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Blender compute kernels. All resources belong to the main graphics context."""
from dataclasses import dataclass
from hashlib import blake2b
from threading import current_thread, main_thread

import numpy as np

from . import material_cache

# One dispatch composites an ordered batch. Atlas planes contain coverage, mask,
# generated weight and optional sampled pattern. Rows of layerData are per-layer state.
BLEND = """
void main()
{
  ivec2 p = ivec2(gl_GlobalInvocationID.xy);
  ivec2 size = imageSize(resultImage);
  if (any(greaterThanEqual(p, size))) {
    return;
  }
  vec4 outPixel = texelFetch(backdrop, min(p, textureSize(backdrop, 0) - 1), 0);
  float previous = 1.0;
  for (int i = 0; i < textureSize(layerData, 0).y; ++i) {
    vec4 high = texelFetch(layerData, ivec2(0, i), 0);
    vec4 low = texelFetch(layerData, ivec2(1, i), 0);
    vec4 controls = texelFetch(layerData, ivec2(2, i), 0);
    vec4 pattern = texelFetch(layerData, ivec2(3, i), 0);
    vec4 field = vec4(1.0);
    if (controls.x >= 0.0) {
      field = texelFetch(fields, ivec2(p.x, p.y + int(controls.x)*size.y), 0);
    }
    float mask = controls.y > 0.0 ? 1.0 - field.y : field.y;
    float weight = clamp(high.a * field.x * mask * field.z *
                         (controls.z > 0.0 ? previous : 1.0), 0.0, 1.0);
    previous = weight;
    if (controls.w > 0.0) {
      continue;
    }
    vec3 incoming = high.rgb;
    if (pattern.x != 0.0) {
      float signal = field.w;
      if (pattern.x > 1.0) {
        vec2 uv = ((vec2(p) + uvParams.xy) * uvParams.z + 0.5) / uvParams.w;
        vec2 waves = sin(uv * pattern.y);
        signal = 0.5 + 0.5 * (pattern.x == 2.0 ? waves.x : waves.x * waves.y);
      }
      float factor = signal * pattern.z + pattern.w;
      if (low.a < 0.0) {
        weight *= factor;
      }
      else {
        incoming = mix(low.rgb, high.rgb, factor);
      }
    }
    int mode = int(abs(low.a));
    if (mode > 1) {
      vec3 base = outPixel.a > 0.0 ? outPixel.rgb / outPixel.a : vec3(0.0);
      vec3 value;
      if (mode == 2) value = base * incoming;
      else if (mode == 3) value = 1.0 - (1.0 - base) * (1.0 - incoming);
      else if (mode == 4) value = mix(2.0*base*incoming, 1.0-2.0*(1.0-base)*(1.0-incoming),
                                     greaterThanEqual(base, vec3(0.5)));
      else if (mode == 5) value = base + incoming;
      else value = base - incoming;
      incoming = mix(incoming, value, outPixel.a);
    }
    outPixel = mix(outPixel, vec4(incoming, 1.0), weight);
  }
  imageStore(resultImage, p, outPixel);
}
"""

LEVELS = """
void main()
{
  ivec2 p = ivec2(gl_GlobalInvocationID.xy);
  if (any(greaterThanEqual(p, imageSize(resultImage)))) {
    return;
  }
  vec4 source = texelFetch(fields, p, 0);
  float t = parameters.y > 0.0 ? clamp((source.x - parameters.x)/parameters.y + 0.5, 0.0, 1.0)
                               : step(parameters.x, source.x);
  float weight = t*t*(3.0 - 2.0*t);
  if (parameters.z > 0.0) weight = 1.0 - weight;
  imageStore(resultImage, p, vec4(weight * source.y * parameters.w));
}
"""

MODES = ('MIX', 'MULTIPLY', 'SCREEN', 'OVERLAY', 'ADD', 'SUBTRACT')


@dataclass
class Stats:
    dispatches: int = 0
    uploads: int = 0
    downloaded: int = 0
    uploaded: int = 0
    retries: int = 0
    fallbacks: int = 0


class Unavailable(RuntimeError):
    """Only raised at the device boundary. A caller may recompute the entire job on CPU."""


class Engine:
    """Cache only read-only uploads. An output must finish readback before publication."""

    def __init__(self, budget, *, automatic=False):
        self.textures = budget
        self.automatic = automatic
        self.shaders = {}
        self.stats = Stats()

    def _upload(self, data):
        import gpu
        data = np.ascontiguousarray(data, dtype=np.float32)
        key = (data.shape, blake2b(data, digest_size=16).digest())
        texture = self.textures.get(key)
        if texture is None:
            buffer = gpu.types.Buffer('FLOAT', data.size, data.ravel())
            texture = gpu.types.GPUTexture((data.shape[1], data.shape[0]), format='RGBA32F', data=buffer)
            self.textures.put(key, texture, data.nbytes)
            self.stats.uploaded += data.nbytes
            self.stats.uploads += 1
        return texture

    def _dispatch(self, code, size, textures, parameter, value):
        import gpu
        shader = self.shaders.get(code)
        if shader is None:
            info = gpu.types.GPUShaderCreateInfo()
            info.image(0, 'RGBA32F', 'FLOAT_2D', 'resultImage', qualifiers={'WRITE'})
            info.push_constant('VEC4', parameter)
            for i, name in enumerate(textures):
                info.sampler(i, 'FLOAT_2D', name)
            info.local_group_size(8, 8)
            info.compute_source(code)
            shader = self.shaders[code] = gpu.shader.create_from_info(info)
        uploads = {name: self._upload(data) for name, data in textures.items()}
        for name, image in uploads.items():
            shader.uniform_sampler(name, image)
        h, w = size
        output = gpu.types.GPUTexture((w, h), format='RGBA32F')
        shader.uniform_float(parameter, value)
        shader.image('resultImage', output)
        gpu.compute.dispatch(shader, (w+7)//8, (h+7)//8, 1)
        self.stats.dispatches += 1
        rgba = np.asarray(output.read()).reshape(h, w, 4).copy()
        self.stats.downloaded += rgba.nbytes
        if not np.isfinite(rgba).all():
            raise ValueError("Nonfinite GPU output")
        return rgba

    def _batch(self, run, rows):
        """Retry an allocation failure once at half height. Never return an incomplete image."""
        try:
            try:
                return run(slice(0, rows))
            except MemoryError:
                if rows < 2:
                    raise
                self.textures.clear()
                self.stats.retries += 1
                return np.concatenate([run(slice(0, rows//2)), run(slice(rows//2, rows))])
        except (MemoryError, RuntimeError, SystemError, ValueError, ReferenceError) as error:
            self.textures.clear()
            self.shaders.clear()
            self.stats.fallbacks += 1
            raise Unavailable(str(error) or "Graphics allocation failed") from error

    def levels(self, source, effect, validity):
        def run(rows):
            valid = None if validity is None else validity[rows]
            return self._levels(source[rows], effect, valid)

        return self._batch(run, len(source))

    def _levels(self, source, effect, validity):
        data = np.ones((*source.shape, 4), np.float32)
        data[..., 0] = source
        if validity is not None:
            data[..., 1] = validity
        params = (effect.threshold, effect.width, float(effect.invert), effect.strength)
        result = self._dispatch(LEVELS, source.shape, {'fields': data}, 'parameters', params)
        return result[..., 0].copy()

    def eligible(self, layers, samples, shape):
        # At 2K with independent coverage, transfers dominate four layers. Eight layers
        # favor 256 px compute blocks. Keep short stacks and narrow edges on the CPU.
        if self.automatic and (len(layers) < 6 or shape[0]*shape[1] < 32768):
            return False
        return (shape[2] in {1, 3} and shape[0]*len(layers) <= 8192 and
                all(not layer.isolated and layer.blend in MODES for layer in layers) and
                all(name in {'mask', 'coverage', 'effects', 'pattern'} for _, name in samples))

    def compose(self, layers, samples, shape, base, uv):
        def run(rows):
            fields = {key: data[rows] if data.shape[0] > 1 else data for key, data in samples.items()}
            area = (rows.stop-rows.start, *shape[1:])
            coords = (uv[0], uv[1]+rows.start, *uv[2:]) if uv else None
            return self._compose(layers, fields, area, None if base is None else base[rows], coords)

        rgba = self._batch(run, shape[0])
        return rgba[..., :shape[2]].copy(), rgba[..., 3:].copy()

    def _compose(self, layers, samples, shape, base, uv):
        h, w, channels = shape
        table = np.zeros((len(layers), 4, 4), np.float32)
        planes = []
        for i, layer in enumerate(layers):
            row = table[i]
            row[0, :3], row[0, 3] = layer.value, layer.opacity
            row[1, :3] = layer.low
            row[1, 3] = (MODES.index(layer.blend)+1)*(-1 if layer.as_mask else 1)
            row[2] = -1, layer.invert_mask and (layer.uid, 'mask') in samples, layer.clip, layer.locked
            # Keep thresholded motifs and large UDIM coordinates on the exact reference sampler.
            if (layer.uid, "pattern") in samples or (layer.motif and not layer.locked):
                row[3] = 1, 0, *layer.response
                if (layer.uid, "pattern") not in samples:
                    row[3, :2] = (2 if layer.motif.pattern == 'STRIPES' else 3), layer.motif.scale*2*np.pi
            plane = None
            for j, name in enumerate(('coverage', 'mask', 'effects', 'pattern')):
                data = samples.get((layer.uid, name))
                if data is None or (j == 3 and row[3, 0] > 1):
                    continue
                if plane is None:
                    plane = np.ones((h, w, 4), np.float32)
                    row[2, 0] = len(planes)
                    planes.append(plane)
                plane[..., j:j+1] = data
        atlas = np.concatenate(planes) if planes else np.ones((1, 1, 4), np.float32)
        backdrop = np.zeros((1, 1, 4), np.float32)
        if base is not None:
            if base.strides[:2] == (0, 0):
                base = base[:1, :1]
            backdrop = np.ones((*base.shape[:2], 4), np.float32)
            backdrop[..., :3] = base
        return self._dispatch(BLEND, (h, w), {'layerData': table, 'fields': atlas, 'backdrop': backdrop},
                              'uvParams', uv or (0, 0, 1, 1))


def engine(stack, cache, *, automatic=False):
    import bpy
    if bpy.app.background or current_thread() is not main_thread():
        return None
    try:
        import gpu
        if gpu.platform.backend_type_get() == 'NONE':
            return None
    except (ImportError, RuntimeError):
        return None
    budget = cache.gpu if cache is not None else material_cache.Budget(
        getattr(stack, 'cache_gpu_mib', 128)*material_cache.MIB)
    if automatic and not budget.limit:
        return None
    return Engine(budget, automatic=automatic)
