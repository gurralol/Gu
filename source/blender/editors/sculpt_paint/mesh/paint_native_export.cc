/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Portable, scene-linear channel export with no dependency on shader nodes. */

#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_material.hh"
#include "BLI_array.hh"
#include "BLI_math_vector.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_report.hh"
#include "BLI_fileops.hh"
#include "BLI_listbase.hh"
#include "BLI_path_utils.hh"
#include "BLI_set.hh"
#include "BLI_task.hh"
#include "BLI_uuid.hh"
#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"
#include "IMB_imbuf.hh"
#include "IMB_imbuf_types.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"
#include "paint_native_publish.hh"

namespace blender {
namespace {

static constexpr const char *override_roles[] = {
    "color", "metallic", "roughness", "height", "normal", "opacity", "ao", "emission"};

static const char *read_override(Image &image,
                                 const StringRef role,
                                 const int tile,
                                 const int size,
                                 MutableSpan<float4> plane)
{
  ImageUser user{};
  BKE_imageuser_default(&user);
  user.tile = image.source == IMA_SRC_TILED ? tile : 1001;
  const ImageTile *requested = BKE_image_get_tile(&image, user.tile);
  if (!requested || requested->tile_number != user.tile) {
    return "Missing paint override tile";
  }
  ImBuf *buf = BKE_image_acquire_ibuf(&image, &user, nullptr);
  if (!buf || buf->channels != 4 || (!buf->byte_data() && !buf->float_data())) {
    BKE_image_release_ibuf(&image, buf, nullptr);
    return "Cannot read paint override";
  }
  const auto texel = [&](int x, int y) {
    const int64_t p = int64_t(std::clamp(y, 0, buf->y - 1)) * buf->x + std::clamp(x, 0, buf->x - 1);
    if (buf->float_data()) {
      return float4(buf->float_data() + 4 * p);
    }
    return float4(uchar4(buf->byte_data() + 4 * p)) / 255.0f;
  };
  const bool normal = role == "normal";
  const bool color = role == "color";
  const bool premul = image.alpha_mode == IMA_ALPHA_PREMUL;
  const bool scalar = !normal && !color && role != "emission";
  const char *error = nullptr;
  for (int y = 0; y < size && !error; y++) {
    const float v = ((y + 0.5f) / size) * buf->y - 0.5f;
    const int j = int(std::floor(v));
    for (int x = 0; x < size; x++) {
      const float u = ((x + 0.5f) / size) * buf->x - 0.5f;
      const int i = int(std::floor(u));
      const float4 bottom = math::interpolate(texel(i, j), texel(i + 1, j), u - i);
      const float4 top = math::interpolate(texel(i, j + 1), texel(i + 1, j + 1), u - i);
      float4 value = math::interpolate(bottom, top, v - j);
      if (normal) {
        const float3 direction = value.xyz() * 2 - 1;
        if (math::length_squared(direction) < 1e-16f) {
          error = "Tangent normals need a nonzero direction";
          break;
        }
        value = float4(math::normalize(direction) * 0.5f + 0.5f, 1);
      }
      else if (color && !premul) {
        value = float4(value.xyz() * value.w, value.w);
      }
      else if (!color) {
        value = float4(scalar ? float3(value.x) : value.xyz(), 1);
      }
      plane[y * size + x] = value;
    }
  }
  BKE_image_release_ibuf(&image, buf, nullptr);
  return error;
}

/* Each file is packed from one immutable evaluation per referenced channel.
 * Keep just one channel plane resident alongside the result, even at 8K. */
static const char *pack_map(Main &main,
                            Material &material,
                            const PaintMaterialBases *bases,
                            Image *bake,
                            PointerRNA *props,
                            MutableSpan<float4> output)
{
  const MaterialPaintData &stack = material.native_paint;
  Vector<const char *> roles;
  if (const char *error = bke::material_paint::output_roles(stack, roles)) {
    return error;
  }
  const int size = stack.resolution;
  const int tile = RNA_int_get(props, "tile");
  const int padding = std::min(size, RNA_int_get(props, "padding"));
  const float strength = RNA_float_get(props, "normal_strength");
  const bool directx = RNA_boolean_get(props, "directx");
  const bool premul = RNA_boolean_get(props, "premul");
  const bool srgb = RNA_boolean_get(props, "srgb");
  float4 constants;
  RNA_float_get_array(props, "constants", constants);
  bool invert[4];
  RNA_boolean_get_array(props, "invert", invert);
  std::string routes[4];
  int components[4] = {};
  Set<std::string> inputs;
  bool alpha = false;
  int i = 0;
  for (const char *key : {"red", "green", "blue", "alpha"}) {
    std::string route = RNA_string_get(props, key);
    const size_t dot = route.find('.');
    if (dot != std::string::npos) {
      const size_t component = std::string("rgb").find(route.substr(dot + 1));
      if (dot + 2 != route.size() || component > 2) {
        return "Invalid export component";
      }
      components[i] = int(component);
      route.resize(dot);
    }
    routes[i] = route;
    if (route == "alpha") {
      alpha = true;
      inputs.add("color");
      inputs.add("opacity");
    }
    else if (route != "constant") {
      inputs.add(route == "coverage" ? "color" : route == "bias" ? "height" : route);
    }
    i++;
  }
  if (padding) {
    inputs.add("color");
  }
  Array<uint8_t> distance(padding ? output.size() : 0, 255);
  Array<float> coverage(alpha ? output.size() : 0);
  Array<float4> plane(output.size());
  output.fill(constants);
  int overrides[ARRAY_SIZE(override_roles)];
  RNA_int_get_array(props, "overrides", overrides);
  for (const std::string &role : inputs) {
    int uid = 0;
    for (const int index : IndexRange(ARRAY_SIZE(override_roles))) {
      if (role == override_roles[index]) {
        uid = overrides[index];
      }
    }
    const bool present = std::any_of(
        roles.begin(), roles.end(), [&](const char *name) { return name == role; });
    if (uid) {
      Image *image = id_cast<Image *>(BKE_libblock_find_session_uid(&main, ID_IM, uid));
      if (!image) {
        return "Missing paint override image";
      }
      if (const char *error = read_override(*image, role, tile, size, plane)) {
        return error;
      }
    }
    else if (bake && role == "color") {
      ImBuf *buf = BKE_image_acquire_ibuf(bake, nullptr, nullptr);
      if (!buf || !buf->float_data() || buf->x != size || buf->y != size || buf->channels != 4) {
        BKE_image_release_ibuf(bake, buf, nullptr);
        return "Invalid Cycles bake buffer";
      }
      plane.as_mutable_span().copy_from({reinterpret_cast<const float4 *>(buf->float_data()), plane.size()});
      BKE_image_release_ibuf(bake, buf, nullptr);
    }
    else if (bake && role == "opacity") {
      plane.fill(float4(1));
    }
    else if (bake) {
      return "Cycles bake exports support only color and coverage";
    }
    else if (present || role == "normal") {
      const std::string channel = directx && role == "normal" ? "normal_dx" : role;
      if (const char *error = bke::material_paint::evaluate_delivery(
              material, channel, tile, plane, strength))
      {
        return error;
      }
    }
    else if (bases && (role == "opacity" || role == "emission")) {
      plane.fill(float4(0));
    }
    else if (role == "ao" || role == "opacity" || role == "emission") {
      plane.fill(role == "emission" ? float4(0) : float4(1));
    }
    else {
      return "Missing native export channel";
    }
    const bool color = role == "color";
    const bool opacity = role == "opacity";
    const bool height = role == "height";
    if (color && (alpha || padding)) {
      for (const int64_t p : output.index_range()) {
        if (alpha) {
          coverage[p] = bases && !uid ? 1.0f : plane[p].w;
        }
        if (padding && plane[p].w > 0) {
          distance[p] = 0;
        }
      }
    }
    float3 base(0);
    if (bases) {
      if (color) {
        base = bases->color;
      }
      else if (opacity) {
        base = float3(bases->opacity);
      }
      else if (role == "roughness") {
        base = float3(bases->roughness);
      }
      else if (role == "metallic") {
        base = float3(bases->metallic);
      }
      else if (role == "emission") {
        base = bases->emission;
      }
    }
    const bool over_base = bases && !uid && (color || height || opacity || role == "roughness" ||
                                      role == "metallic" || role == "emission");
    for (int c = 0; c < 4; c++) {
      if (color && routes[c] == "coverage") {
        for (const int64_t p : output.index_range()) {
          output[p][c] = plane[p].w;
        }
        continue;
      }
      const bool bias = height && routes[c] == "bias";
      if (routes[c] != role && !(opacity && routes[c] == "alpha") && !bias) {
        continue;
      }
      for (const int64_t p : output.index_range()) {
        const float4 value = plane[p];
        /* Cycles supplies the baked RGB separately from UV occupancy. */
        float straight = value[components[c]];
        if (over_base) {
          straight += (1.0f - value.w) * base[components[c]];
        }
        else if (!bake) {
          straight = value.w > 0 ? straight / value.w : 0;
        }
        output[p][c] = bias ? straight * 0.5f + 0.5f : straight;
      }
    }
  }
  for (int c = 0; c < 4; c++) {
    if (routes[c] == "alpha") {
      for (const int64_t p : output.index_range()) {
        output[p][c] *= coverage[p];
      }
    }
    if (invert[c]) {
      for (float4 &pixel : output) {
        pixel[c] = 1 - pixel[c];
      }
    }
  }
  /* Match the delivery template's nearest-island tie order, without wrapping. */
  for (int step = 1; step <= padding; step++) {
    bool changed = false;
    for (const int64_t p : output.index_range()) {
      if (distance[p] != 255) {
        continue;
      }
      const int x = p % size, y = p / size;
      for (const int2 delta : {int2(-1, 0), int2(0, -1), int2(1, 0), int2(0, 1),
                               int2(-1, -1), int2(1, -1), int2(-1, 1), int2(1, 1)})
      {
        const int u = x + delta.x, v = y + delta.y;
        if (u >= 0 && u < size && v >= 0 && v < size && distance[v * size + u] < step) {
          output[p] = float4(output[v * size + u].xyz(), output[p].w);
          distance[p] = step;
          changed = true;
          break;
        }
      }
    }
    if (!changed) {
      break;
    }
  }
  for (float4 &pixel : output) {
    for (int c = 0; c < 3; c++) {
      float &v = pixel[c];
      if (premul) {
        v *= pixel.w;
      }
      if (srgb) {
        v = v <= 0.0031308f ? 12.92f * v : 1.055f * std::pow(v, 1.0f / 2.4f) - 0.055f;
      }
    }
    if (!std::isfinite(pixel.x) || !std::isfinite(pixel.y) || !std::isfinite(pixel.z) ||
        !std::isfinite(pixel.w))
    {
      return "Non-finite export pixel";
    }
  }
  return nullptr;
}

enum class PackFormat { PNG8, PNG16, TGA, EXR };

/* The pixels are final. No writer may convert colors or divide by alpha, because packed maps store
 * unrelated values in the four channels. */
static const char *write_map(const Span<float4> pixels,
                             const int size,
                             const PackFormat format,
                             const bool use_alpha,
                             const char *filepath)
{
  const bool bytes = ELEM(format, PackFormat::PNG8, PackFormat::TGA);
  std::unique_ptr<ImBuf, decltype(&IMB_freeImBuf)> buffer(
      IMB_allocImBuf(size, size, bytes ? ImBufFlags::ByteData : ImBufFlags::FloatData),
      IMB_freeImBuf);
  if (!buffer || !(bytes ? bool(buffer->byte_data()) : bool(buffer->float_data()))) {
    return "Not enough memory to write the texture";
  }
  if (bytes) {
    uchar4 *data = reinterpret_cast<uchar4 *>(buffer->byte_data_for_write());
    threading::parallel_for(pixels.index_range(), 4096, [&](const IndexRange range) {
      for (const int64_t i : range) {
        for (const int c : IndexRange(4)) {
          data[i][c] = uchar(std::lround(std::clamp(pixels[i][c], 0.0f, 1.0f) * 255.0f));
        }
      }
    });
  }
  else {
    MutableSpan<float4> data(reinterpret_cast<float4 *>(buffer->float_data_for_write()),
                             pixels.size());
    threading::parallel_for(pixels.index_range(), 4096, [&](const IndexRange range) {
      for (const int64_t i : range) {
        data[i] = format == PackFormat::EXR ? pixels[i] :
                                             math::clamp(pixels[i], float4(0.0f), float4(1.0f));
      }
    });
  }
  buffer->color_mode = use_alpha ? ImColorMode::RGBA : ImColorMode::RGB;
  buffer->ftype = format == PackFormat::EXR ? IMB_FTYPE_OPENEXR :
                  format == PackFormat::TGA ? IMB_FTYPE_TGA :
                                              IMB_FTYPE_PNG;
  buffer->foptions.compress = 15;
  if (format == PackFormat::PNG16) {
    buffer->foptions.flag |= PNG_16BIT;
  }
  if (!IMB_save_image(buffer.get(), filepath, bytes ? ImBufFlags::ByteData : ImBufFlags::FloatData)) {
    return "Could not write the texture. Check the folder and the free space";
  }
  return nullptr;
}

static wmOperatorStatus pack_exec(bContext *C, wmOperator *op)
{
  Main *main = CTX_data_main(C);
  const int uid = RNA_int_get(op->ptr, "material_uid");
  Material *material = id_cast<Material *>(BKE_libblock_find_session_uid(main, ID_MA, uid));
  const std::string name = RNA_string_get(op->ptr, "output");
  const std::string filepath = RNA_string_get(op->ptr, "filepath");
  if (!material || !material->native_paint.version ||
      (filepath.empty() && (name.empty() || BKE_libblock_find_name(main, ID_IM, name.c_str()))))
  {
    return OPERATOR_CANCELLED;
  }
  PaintMaterialBases bases;
  const bool use_bases = RNA_boolean_get(op->ptr, "material_channels");
  if (use_bases) {
    if (const char *error = paint_material_bases(*material, bases)) {
      BKE_report(op->reports, RPT_ERROR, error);
      return OPERATOR_CANCELLED;
    }
  }
  const int bake_uid = RNA_int_get(op->ptr, "bake_uid");
  Image *bake = bake_uid ? id_cast<Image *>(BKE_libblock_find_session_uid(main, ID_IM, bake_uid)) :
                           nullptr;
  if (bake_uid && !bake) {
    return OPERATOR_CANCELLED;
  }
  const int size = material->native_paint.resolution;
  if (size <= 0 || size > 8192) {
    return OPERATOR_CANCELLED;
  }
  if (!filepath.empty()) {
    Array<float4> pixels(int64_t(size) * size);
    const char *error = pack_map(
        *main, *material, use_bases ? &bases : nullptr, bake, op->ptr, pixels);
    if (!error) {
      error = write_map(pixels,
                        size,
                        PackFormat(RNA_enum_get(op->ptr, "format")),
                        RNA_boolean_get(op->ptr, "use_alpha"),
                        filepath.c_str());
    }
    if (error) {
      BKE_report(op->reports, RPT_ERROR, error);
      return OPERATOR_CANCELLED;
    }
    return OPERATOR_FINISHED;
  }
  const float clear[4] = {};
  Image *image = BKE_image_add_generated(
      main, size, size, name.c_str(), 32, true, IMA_GENTYPE_BLANK, clear, false, true, false);
  if (!image) {
    return OPERATOR_CANCELLED;
  }
  ImBuf *buf = BKE_image_acquire_ibuf(image, nullptr, nullptr);
  const char *error = "Cannot allocate packed export";
  if (buf && buf->float_data()) {
    MutableSpan<float4> pixels(reinterpret_cast<float4 *>(buf->float_data_for_write()),
                               int64_t(size) * size);
    error = pack_map(*main, *material, use_bases ? &bases : nullptr, bake, op->ptr, pixels);
  }
  BKE_image_release_ibuf(image, buf, nullptr);
  if (error) {
    BKE_id_free(main, image);
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  id_us_min(&image->id);
  return OPERATOR_FINISHED;
}

static const char *export_tiles(Material &material,
                                const char *folder,
                                const bool directx,
                                const float strength)
{
  const MaterialPaintData &stack = material.native_paint;
  Vector<const char *> roles;
  if (const char *error = bke::material_paint::output_roles(stack, roles)) {
    return error;
  }
  roles.append("normal");
  if (const char *error = bke::material_paint::validate(stack)) {
    return error;
  }
  for (const PaintStackItem &item : stack.items) {
    if (item.kind != PAINT_STACK_TARGET ||
        bke::material_paint::find(stack, item.parent_uid)->kind != PAINT_STACK_GROUP ||
        !STREQ(bke::material_paint::find(stack, item.parent_uid)->role, "SCULPT_MAPS")) {
      continue;
    }
    if (item.flags & bke::material_paint::Hidden) {
      return "Refresh stale sculpt maps before exporting";
    }
    for (const char *role : roles) {
      if (STREQ(role, item.role)) {
        return "Sculpt map collides with a channel";
      }
    }
    roles.append(item.role);
  }
  Set<int> numbers;
  bool tiled = false;
  for (const PaintStackItem &item : stack.items) {
    if (item.image && item.image->source == IMA_SRC_TILED) {
      tiled = true;
      for (const ImageTile &tile : item.image->tiles) {
        numbers.add(tile.tile_number);
      }
    }
  }
  if (numbers.is_empty()) {
    numbers.add(1001);
  }
  const int size = stack.resolution;
  for (const int tile : numbers) {
    for (const char *role : roles) {
      std::unique_ptr<ImBuf, decltype(&IMB_freeImBuf)> buffer(
          IMB_allocImBuf(size, size, ImBufFlags::FloatData), IMB_freeImBuf);
      if (!buffer || !buffer->float_data()) {
        return "Cannot allocate export image";
      }
      MutableSpan<float4> pixels(reinterpret_cast<float4 *>(buffer->float_data_for_write()),
                                 int64_t(size) * size);
      const char *channel = directx && STREQ(role, "normal") ? "normal_dx" : role;
      if (const char *error = bke::material_paint::evaluate_delivery(
              material, channel, tile, pixels, strength))
      {
        return error;
      }
      buffer->ftype = IMB_FTYPE_OPENEXR;
      const std::string name = std::string(role) + (tiled ? "." + std::to_string(tile) : "") +
                               ".exr";
      char file[FILE_MAX];
      BLI_path_join(file, sizeof(file), folder, name.c_str());
      if (!IMB_save_image(buffer.get(), file, ImBufFlags::FloatData)) {
        return "Could not write full precision EXR";
      }
    }
  }
  return nullptr;
}

static wmOperatorStatus export_exec(bContext *C, wmOperator *op)
{
  Object *ob = CTX_data_active_object(C);
  Material *material = ob ? BKE_object_material_get(ob, ob->actcol) : nullptr;
  if (!material || !material->native_paint.version || material->native_paint.resolution <= 0 ||
      material->native_paint.resolution > 8192)
  {
    return OPERATOR_CANCELLED;
  }
  char output[FILE_MAX];
  RNA_string_get(op->ptr, "directory", output);
  if (!output[0]) {
    BKE_report(op->reports, RPT_ERROR, "Choose a new absolute directory for paint maps");
    return OPERATOR_CANCELLED;
  }
  BLI_path_slash_rstrip(output);
  if (!BLI_path_is_abs_from_cwd(output) || strlen(output) > FILE_MAX - 140 || BLI_exists(output)) {
    BKE_report(op->reports, RPT_ERROR, "Choose a new absolute directory for paint maps");
    return OPERATOR_CANCELLED;
  }
  char uuid[64];
  BLI_uuid_format(uuid, BLI_uuid_generate_random());
  const std::string stage = std::string(output) + ".pending-" + uuid;
  if (BLI_exists(stage.c_str()) || !BLI_dir_create_recursive(stage.c_str())) {
    BKE_report(op->reports, RPT_ERROR, "Cannot create temporary output directory");
    return OPERATOR_CANCELLED;
  }
  const char *error = export_tiles(*material,
                                   stage.c_str(),
                                   RNA_boolean_get(op->ptr, "directx"),
                                   RNA_float_get(op->ptr, "normal_strength"));
  if (error || BLI_rename(stage.c_str(), output) != 0) {
    BLI_delete(stage.c_str(), true, true);
    BKE_report(op->reports, RPT_ERROR, error ? error : "Could not publish paint maps");
    return OPERATOR_CANCELLED;
  }
  BKE_reportf(op->reports, RPT_INFO, "Exported paint maps to %s", output);
  return OPERATOR_FINISHED;
}

}  // namespace

void PAINT_OT_native_pack_map(wmOperatorType *ot)
{
  ot->name = "Pack Native Paint Map";
  ot->idname = "PAINT_OT_native_pack_map";
  ot->description = "Prepare a routed paint tile for verified texture delivery";
  ot->exec = pack_exec;
  ot->flag = OPTYPE_INTERNAL;
  RNA_def_int(ot->srna, "material_uid", 0, 0, INT_MAX, "Material", "", 0, INT_MAX);
  RNA_def_int_array(ot->srna, "overrides", ARRAY_SIZE(override_roles), nullptr, 0, INT_MAX,
                    "Override Images", "Image session identifiers in texture set order", 0, INT_MAX);
  RNA_def_boolean(ot->srna, "material_channels", false, "Material Channels", "");
  RNA_def_int(ot->srna, "bake_uid", 0, 0, INT_MAX, "Bake", "Optional Cycles result", 0, INT_MAX);
  RNA_def_string(ot->srna, "output", nullptr, 63, "Output", "New image name");
  static const EnumPropertyItem formats[] = {
      {int(PackFormat::PNG8), "PNG8", 0, "PNG", ""},
      {int(PackFormat::PNG16), "PNG16", 0, "PNG 16-bit", ""},
      {int(PackFormat::TGA), "TGA", 0, "TGA", ""},
      {int(PackFormat::EXR), "EXR", 0, "EXR", ""},
      {0, nullptr, 0, nullptr, nullptr},
  };
  RNA_def_string_file_path(
      ot->srna, "filepath", nullptr, FILE_MAX, "File", "Write this file instead of a new image");
  RNA_def_enum(ot->srna, "format", formats, int(PackFormat::PNG8), "Format", "");
  RNA_def_boolean(ot->srna, "use_alpha", true, "Alpha", "Write four channels");
  RNA_def_int(ot->srna, "tile", 1001, 1001, 2000, "Tile", "", 1001, 2000);
  for (const char *name : {"red", "green", "blue", "alpha"}) {
    RNA_def_string(ot->srna, name, "constant", 128, name, "Channel route");
  }
  RNA_def_float_array(ot->srna, "constants", 4, nullptr, -FLT_MAX, FLT_MAX, "Constants", "", 0, 1);
  RNA_def_boolean_array(ot->srna, "invert", 4, nullptr, "Invert", "");
  RNA_def_int(ot->srna, "padding", 0, 0, 64, "Edge Padding", "", 0, 64);
  RNA_def_boolean(ot->srna, "premul", false, "Premultiply", "");
  RNA_def_boolean(ot->srna, "srgb", false, "Encode sRGB", "");
  RNA_def_boolean(ot->srna, "directx", false, "DirectX", "");
  RNA_def_float(ot->srna, "normal_strength", 4, 0, 128, "Strength", "", 0, 128);
}

void PAINT_OT_native_export(wmOperatorType *ot)
{
  ot->name = "Export Paint Maps";
  ot->idname = "PAINT_OT_native_export";
  ot->description = "Write full-precision premultiplied channel contributions to a new folder";
  ot->invoke = [](bContext *C, wmOperator *op, const wmEvent *) {
    return WM_operator_props_dialog_popup(C, op, 420, "Export Paint Maps", "Export EXR");
  };
  ot->exec = export_exec;
  ot->flag = OPTYPE_INTERNAL;
  RNA_def_string_dir_path(ot->srna, "directory", nullptr, FILE_MAX, "Folder", "New output folder");
  RNA_def_boolean(ot->srna, "directx", false, "DirectX", "Flip the green normal component");
  RNA_def_float(ot->srna, "normal_strength", 4, 0, 128, "Strength", "Height scale", 0, 128);
}

}  // namespace blender
