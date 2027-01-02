/* SPDX-FileCopyrightText: 2023 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup overlay
 */

#pragma once

#include "BKE_image.hh"
#include "BKE_image_gpu.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_paint.hh"
#include "BKE_scene.hh"

#include "BLI_rect.hh"

#include "DEG_depsgraph_query.hh"

#include "IMB_colormanagement.hh"
#include "IMB_imbuf_types.hh"

#include "draw_cache.hh"
#include "draw_cache_impl.hh"

#include "overlay_base.hh"

namespace blender::draw::overlay {

/**
 * Display paint modes overlays.
 * Covers weight paint, vertex paint and texture paint.
 */
class Paints : Overlay {

 private:
  /* Draw selection state on top of the mesh to communicate which areas can be painted on. */
  PassSimple paint_region_ps_ = {"paint_region_ps_"};
  PassSimple::Sub *paint_region_edge_ps_ = nullptr;
  PassSimple::Sub *paint_region_face_ps_ = nullptr;
  PassSimple::Sub *paint_region_vert_ps_ = nullptr;

  PassSimple weight_ps_ = {"weight_ps_"};
  /* Used when there's not a valid pre-pass (depth <=). */
  PassSimple::Sub *weight_opaque_ps_ = nullptr;
  /* Used when there's a valid pre-pass (depth ==). */
  PassSimple::Sub *weight_masked_transparency_ps_ = nullptr;
  /* X-Ray on a mesh with loose edges, like a tetrahedral mesh: a see-through surface with the
   * inside edges and all vertices drawn on top in their weight colors. */
  PassSimple::Sub *weight_xray_surface_ps_ = nullptr;
  PassSimple::Sub *weight_inside_edges_ps_ = nullptr;
  PassSimple::Sub *weight_inside_verts_ps_ = nullptr;
  /* Black and white mask overlayed on top of mesh to preview painting influence. */
  PassSimple paint_mask_ps_ = {"paint_mask_ps_"};
  /* Stripes on the part of a painted material that its brushes skip. */
  PassSimple paint_limit_ps_ = {"paint_limit_ps_"};
  /* One channel, mask or map of painted materials instead of the shaded surface. */
  PassSimple paint_view_ps_ = {"paint_view_ps_"};

  /** Matches the modes in overlay_paint_view_frag.glsl. */
  enum class ViewMode { Color, Data, Signed, Vector, Mask, Layer, Checker, Empty };

  /** The evaluated mask of one layer and tile. Kept while it is shown. */
  struct MaskTexture {
    bke::material_paint::LayerView view;
    gpu::Texture *texture = nullptr;

    ~MaskTexture()
    {
      GPU_TEXTURE_FREE_SAFE(texture);
    }
  };
  Map<std::pair<uint32_t, int>, std::unique_ptr<MaskTexture>> masks_;
  int view_ = 0;
  /** Bound by views without an image. */
  Texture view_dummy_tx_ = {"view_dummy_tx"};

  bool show_weight_ = false;
  bool show_wires_ = false;
  bool show_paint_mask_ = false;
  bool masked_transparency_support_ = false;

 public:
  /**
   * Whether the loose edges of the object are drawn here in their weight colors, so the
   * wireframe overlay leaves them out. That is X-Ray in Solid shading in Weight Paint mode, on a
   * mesh whose inside is made of loose edges, like a tetrahedral mesh. Wireframe shading draws
   * all edges on top anyway, so it keeps its usual look.
   */
  static bool draws_loose_edges(const ObjectRef &ob_ref, const Resources &res, const State &state)
  {
    return state.is_space_v3d() && !res.is_selection() && !state.hide_overlays &&
           state.xray_enabled_and_not_wire && state.ctx_mode == CTX_MODE_PAINT_WEIGHT &&
           ob_ref.object->type == OB_MESH && ob_ref.object->mode == OB_MODE_WEIGHT_PAINT &&
           DRW_cache_mesh_loose_edges_weights_get(ob_ref.object) != nullptr;
  }

  void begin_sync(Resources &res, const State &state) final
  {
    enabled_ =
        state.is_space_v3d() && !res.is_selection() &&
        ELEM(state.ctx_mode, CTX_MODE_PAINT_WEIGHT, CTX_MODE_PAINT_VERTEX, CTX_MODE_PAINT_TEXTURE);

    /* Init in any case to release the data. */
    paint_region_ps_.init();
    weight_ps_.init();
    paint_mask_ps_.init();
    paint_limit_ps_.init();
    paint_view_ps_.init();
    view_ = enabled_ && state.ctx_mode == CTX_MODE_PAINT_TEXTURE &&
                    state.scene->toolsettings->imapaint.mode == IMAGEPAINT_MODE_MATERIAL ?
                state.scene->toolsettings->imapaint.view :
                int(IMAGEPAINT_VIEW_MATERIAL);
    if (!ELEM(view_, IMAGEPAINT_VIEW_LAYER, IMAGEPAINT_VIEW_LAYER_MASK)) {
      masks_.clear();
    }

    if (!enabled_) {
      return;
    }

    show_weight_ = state.ctx_mode == CTX_MODE_PAINT_WEIGHT;
    show_wires_ = state.overlay.paint_flag & V3D_OVERLAY_PAINT_WIRE;

    {
      auto &pass = paint_region_ps_;
      pass.bind_ubo(OVERLAY_GLOBALS_SLOT, &res.globals_buf);
      pass.bind_ubo(DRW_CLIPPING_UBO_SLOT, &res.clip_planes_buf);
      {
        auto &sub = pass.sub("Face");
        sub.state_set(DRW_STATE_WRITE_COLOR | DRW_STATE_WRITE_DEPTH | DRW_STATE_DEPTH_LESS_EQUAL |
                          DRW_STATE_BLEND_ALPHA,
                      state.clipping_plane_count);
        sub.shader_set(res.shaders->paint_region_face.get());
        sub.push_constant("ucolor", float4(1.0, 1.0, 1.0, 0.2));
        paint_region_face_ps_ = &sub;
      }
      {
        auto &sub = pass.sub("Edge");
        sub.state_set(DRW_STATE_WRITE_COLOR | DRW_STATE_WRITE_DEPTH | DRW_STATE_DEPTH_LESS_EQUAL |
                          DRW_STATE_BLEND_ALPHA,
                      state.clipping_plane_count);
        sub.shader_set(res.shaders->paint_region_edge.get());
        paint_region_edge_ps_ = &sub;
      }
      {
        auto &sub = pass.sub("Vert");
        sub.state_set(DRW_STATE_WRITE_COLOR | DRW_STATE_WRITE_DEPTH | DRW_STATE_DEPTH_LESS_EQUAL,
                      state.clipping_plane_count);
        sub.shader_set(res.shaders->paint_region_vert.get());
        paint_region_vert_ps_ = &sub;
      }
    }

    if (state.ctx_mode == CTX_MODE_PAINT_WEIGHT) {
      /* Support masked transparency in Workbench.
       * EEVEE can't be supported since depth won't match. */
      const eDrawType shading_type = eDrawType(state.v3d->shading.type);
      masked_transparency_support_ = ((shading_type == OB_SOLID) ||
                                      (shading_type >= OB_SOLID &&
                                       BKE_scene_uses_blender_workbench(state.scene))) &&
                                     !state.xray_enabled;
      const bool shadeless = shading_type == OB_WIRE;
      const bool draw_contours = state.overlay.wpaint_flag & V3D_OVERLAY_WPAINT_CONTOURS;

      auto &pass = weight_ps_;
      pass.bind_ubo(OVERLAY_GLOBALS_SLOT, &res.globals_buf);
      pass.bind_ubo(DRW_CLIPPING_UBO_SLOT, &res.clip_planes_buf);
      auto weight_subpass =
          [&](const char *name, DRWState drw_state, float opacity_factor = 1.0f) {
            auto &sub = pass.sub(name);
            sub.state_set(drw_state, state.clipping_plane_count);
            sub.shader_set(shadeless ? res.shaders->paint_weight.get() :
                                       res.shaders->paint_weight_fake_shading.get());
            sub.bind_texture("colorramp", &res.weight_ramp_tx);
            sub.push_constant("draw_contours", draw_contours);
            sub.push_constant("opacity", state.overlay.weight_paint_mode_opacity * opacity_factor);
            if (!shadeless) {
              /* Arbitrary light to give a hint of the geometry behind the weights. */
              sub.push_constant("light_dir", math::normalize(float3(0.0f, 0.5f, 0.86602f)));
            }
            return &sub;
          };
      weight_opaque_ps_ = weight_subpass(
          "Opaque", DRW_STATE_WRITE_COLOR | DRW_STATE_DEPTH_LESS_EQUAL | DRW_STATE_WRITE_DEPTH);
      weight_masked_transparency_ps_ = weight_subpass(
          "Masked Transparency",
          DRW_STATE_WRITE_COLOR | DRW_STATE_DEPTH_EQUAL | DRW_STATE_BLEND_ALPHA);

      weight_xray_surface_ps_ = nullptr;
      weight_inside_edges_ps_ = nullptr;
      weight_inside_verts_ps_ = nullptr;
      if (state.xray_enabled_and_not_wire) {
        /* Only the front of the surface, without writing depth, so the inside stays visible. */
        weight_xray_surface_ps_ = weight_subpass("Surface X-Ray",
                                                 DRW_STATE_WRITE_COLOR |
                                                     DRW_STATE_DEPTH_LESS_EQUAL |
                                                     DRW_STATE_BLEND_ALPHA | DRW_STATE_CULL_BACK,
                                                 state.xray_opacity);

        /* Loose geometry has no normals, so it is always drawn without the fake shading. */
        auto inside_subpass = [&](const char *name, gpu::Shader *shader) {
          auto &sub = pass.sub(name);
          sub.state_set(DRW_STATE_WRITE_COLOR | DRW_STATE_DEPTH_ALWAYS | DRW_STATE_BLEND_ALPHA,
                        state.clipping_plane_count);
          sub.shader_set(shader);
          sub.bind_texture("colorramp", &res.weight_ramp_tx);
          sub.push_constant("draw_contours", false);
          sub.push_constant("opacity", state.overlay.weight_paint_mode_opacity);
          return &sub;
        };
        weight_inside_edges_ps_ = inside_subpass("Inside Edges", res.shaders->paint_weight.get());
        weight_inside_verts_ps_ = inside_subpass("Inside Vertices",
                                                 res.shaders->paint_weight_point.get());
      }
    }

    if (state.ctx_mode == CTX_MODE_PAINT_TEXTURE) {
      auto &limit_pass = paint_limit_ps_;
      limit_pass.state_set(DRW_STATE_WRITE_COLOR | DRW_STATE_DEPTH_LESS_EQUAL |
                               DRW_STATE_BLEND_ALPHA,
                           state.clipping_plane_count);
      limit_pass.shader_set(res.shaders->paint_limit.get());
      limit_pass.bind_ubo(OVERLAY_GLOBALS_SLOT, &res.globals_buf);
      limit_pass.bind_ubo(DRW_CLIPPING_UBO_SLOT, &res.clip_planes_buf);
      limit_pass.push_constant("opacity", state.overlay.texture_paint_mode_opacity);

      view_dummy_tx_.ensure_2d(
          gpu::TextureFormat::UNORM_8_8_8_8, int2(1), GPU_TEXTURE_USAGE_SHADER_READ);
      auto &view_pass = paint_view_ps_;
      view_pass.state_set(view_ == IMAGEPAINT_VIEW_LAYER ?
                              (DRW_STATE_WRITE_COLOR | DRW_STATE_DEPTH_LESS_EQUAL |
                               DRW_STATE_BLEND_ALPHA) :
                              (DRW_STATE_WRITE_COLOR | DRW_STATE_DEPTH_LESS_EQUAL),
                          state.clipping_plane_count);
      view_pass.shader_set(res.shaders->paint_view.get());
      view_pass.bind_ubo(OVERLAY_GLOBALS_SLOT, &res.globals_buf);
      view_pass.bind_ubo(DRW_CLIPPING_UBO_SLOT, &res.clip_planes_buf);

      const ImagePaintSettings &paint_settings = state.scene->toolsettings->imapaint;
      show_paint_mask_ = paint_settings.stencil &&
                         (paint_settings.flag & IMAGEPAINT_PROJECT_LAYER_STENCIL);

      if (show_paint_mask_) {
        const bool mask_premult = (paint_settings.stencil->alpha_mode == IMA_ALPHA_PREMUL);
        const bool mask_inverted = (paint_settings.flag & IMAGEPAINT_PROJECT_LAYER_STENCIL_INV);
        gpu::Texture *mask_texture = BKE_image_acquire_gpu_texture(paint_settings.stencil,
                                                                   nullptr);
        DRW_manager_get()->hold_texture(mask_texture);

        auto &pass = paint_mask_ps_;
        /* The depth of EEVEE does not match exactly. */
        pass.state_set(DRW_STATE_WRITE_COLOR | DRW_STATE_DEPTH_LESS_EQUAL | DRW_STATE_BLEND_ALPHA,
                       state.clipping_plane_count);
        pass.shader_set(res.shaders->paint_texture.get());
        pass.bind_ubo(OVERLAY_GLOBALS_SLOT, &res.globals_buf);
        pass.bind_ubo(DRW_CLIPPING_UBO_SLOT, &res.clip_planes_buf);
        pass.bind_texture("mask_image", mask_texture);
        pass.push_constant("mask_image_premultiplied", mask_premult);
        pass.push_constant("mask_invert_stencil", mask_inverted);
        pass.push_constant("mask_color", float3(paint_settings.stencil_col));
        pass.push_constant("opacity", state.overlay.texture_paint_mode_opacity);
      }
    }
  }

  void object_sync(Manager &manager,
                   const ObjectRef &ob_ref,
                   Resources & /*res*/,
                   const State &state) final
  {
    if (!enabled_) {
      return;
    }

    if (ob_ref.object->type != OB_MESH) {
      /* Only meshes are supported for now. */
      return;
    }

    switch (state.ctx_mode) {
      case CTX_MODE_PAINT_WEIGHT:
        if (ob_ref.object->mode != OB_MODE_WEIGHT_PAINT) {
          /* Not matching context mode. */
          return;
        }
        break;
      case CTX_MODE_PAINT_VERTEX:
        if (ob_ref.object->mode != OB_MODE_VERTEX_PAINT) {
          /* Not matching context mode. */
          return;
        }
        break;
      case CTX_MODE_PAINT_TEXTURE:
        if (ob_ref.object->mode != OB_MODE_TEXTURE_PAINT) {
          /* Not matching context mode. */
          return;
        }
        break;
      default:
        /* Not in paint mode. */
        return;
    }

    switch (state.ctx_mode) {
      case CTX_MODE_PAINT_WEIGHT: {
        gpu::Batch *geom = DRW_cache_mesh_surface_weights_get(ob_ref.object);
        gpu::Batch *inside_edges = weight_xray_surface_ps_ ?
                                       DRW_cache_mesh_loose_edges_weights_get(ob_ref.object) :
                                       nullptr;
        if (inside_edges) {
          ResourceHandleRange handle = manager.unique_handle(ob_ref);
          weight_xray_surface_ps_->draw(geom, handle);
          weight_inside_edges_ps_->draw(inside_edges, handle);
          if (gpu::Batch *verts = DRW_cache_mesh_verts_weights_get(ob_ref.object)) {
            weight_inside_verts_ps_->draw(verts, handle);
          }
        }
        else if (masked_transparency_support_ && ob_ref.object->dt >= OB_SOLID) {
          weight_masked_transparency_ps_->draw(geom, manager.unique_handle(ob_ref));
        }
        else {
          weight_opaque_ps_->draw(geom, manager.unique_handle(ob_ref));
        }
        break;
      }
      case CTX_MODE_PAINT_VERTEX: {
        /* Drawing of vertex paint color is done by the render engine (i.e. workbench). */
        break;
      }
      case CTX_MODE_PAINT_TEXTURE: {
        if (show_paint_mask_) {
          gpu::Batch *geom = DRW_cache_mesh_surface_texpaint_single_get(ob_ref.object);
          paint_mask_ps_.draw(geom, manager.unique_handle(ob_ref));
        }
        if (state.scene->toolsettings->imapaint.mode == IMAGEPAINT_MODE_MATERIAL) {
          if (view_ != IMAGEPAINT_VIEW_MATERIAL) {
            view_sync(manager, ob_ref, state);
          }
          limit_sync(manager, ob_ref);
        }
        break;
      }
      default:
        BLI_assert_unreachable();
        return;
    }

    /* Selection Display. */
    {
      /* NOTE(fclem): Why do we need original mesh here, only to get the flag? */
      const Mesh &mesh_orig = DRW_object_get_data_for_drawing<Mesh>(
          *DEG_get_original(ob_ref.object));
      const bool use_face_selection = (mesh_orig.editflag & ME_EDIT_PAINT_FACE_SEL);
      const bool use_vert_selection = (mesh_orig.editflag & ME_EDIT_PAINT_VERT_SEL);
      /* Texture paint mode only draws the face selection without wires or vertices as we don't
       * draw on the geometry data directly. */
      const bool in_texture_paint_mode = state.ctx_mode == CTX_MODE_PAINT_TEXTURE;

      if ((use_face_selection || show_wires_) && !in_texture_paint_mode) {
        gpu::Batch *geom = DRW_cache_mesh_paint_overlay_edges_get(ob_ref.object);
        paint_region_edge_ps_->push_constant("use_select", use_face_selection);
        paint_region_edge_ps_->draw(geom, manager.unique_handle(ob_ref));
      }
      if (use_face_selection) {
        gpu::Batch *geom = DRW_cache_mesh_paint_overlay_surface_get(ob_ref.object);
        paint_region_face_ps_->draw(geom, manager.unique_handle(ob_ref));
      }
      if (use_vert_selection && !in_texture_paint_mode) {
        gpu::Batch *geom = DRW_cache_mesh_paint_overlay_verts_get(ob_ref.object);
        paint_region_vert_ps_->draw(geom, manager.unique_handle(ob_ref));
      }
    }
  }

  void draw(Framebuffer &framebuffer, Manager &manager, View &view) final
  {
    if (!enabled_) {
      return;
    }
    GPU_framebuffer_bind(framebuffer);
    manager.submit(weight_ps_, view);
    manager.submit(paint_view_ps_, view);
    manager.submit(paint_mask_ps_, view);
    manager.submit(paint_limit_ps_, view);
    /* TODO(fclem): Draw this onto the line frame-buffer to get wide-line and anti-aliasing.
     * Just need to make sure the shaders output line data. */
    manager.submit(paint_region_ps_, view);
  }

 private:
  void view_draw(Manager &manager,
                 const ObjectRef &ob_ref,
                 gpu::Batch *batch,
                 const ViewMode mode,
                 gpu::Texture *map,
                 const int tile = 0)
  {
    auto &sub = paint_view_ps_.sub("View");
    sub.bind_texture("view_map", map);
    sub.push_constant("view_mode", int(mode));
    sub.push_constant("view_tiled", tile != 0);
    sub.push_constant("tile_offset",
                      tile ? float2((tile - 1001) % 10, (tile - 1001) / 10) : float2(0.0f));
    if (mode != ViewMode::Layer) {
      /* The surface below is antialiased and this is not. Cover its soft edge first. */
      for (const float2 offset : {float2(-1, -1), float2(1, -1), float2(-1, 1), float2(1, 1)}) {
        sub.push_constant("pixel_offset", offset);
        sub.draw(batch, manager.unique_handle(ob_ref));
      }
    }
    sub.push_constant("pixel_offset", float2(0.0f));
    sub.draw(batch, manager.unique_handle(ob_ref));
  }

  void view_image(Manager &manager,
                  const ObjectRef &ob_ref,
                  gpu::Batch *batch,
                  const ViewMode mode,
                  blender::Image &image)
  {
    const bool tiled = image.source == IMA_SRC_TILED;
    for (const ImageTile &tile : image.tiles) {
      ImageUser user;
      BKE_imageuser_default(&user);
      user.tile = tile.tile_number;
      if (gpu::Texture *map = BKE_image_acquire_gpu_texture(&image, &user)) {
        DRW_manager_get()->hold_texture(map);
        view_draw(manager, ob_ref, batch, mode, map, tiled ? tile.tile_number : 0);
      }
      if (!tiled) {
        break;
      }
    }
  }

  /** The edited material is read, because evaluated copies do not know which texels changed. */
  void view_layer(Manager &manager,
                  const ObjectRef &ob_ref,
                  gpu::Batch *batch,
                  const ViewMode mode,
                  const Material &material)
  {
    const MaterialPaintData &stack = material.native_paint;
    const PaintStackItem *layer = bke::material_paint::find(stack, stack.active_uid);
    while (layer && layer->kind != PAINT_STACK_LAYER) {
      layer = bke::material_paint::find(stack, layer->parent_uid);
    }
    if (!layer) {
      return;
    }
    const Vector<int> tiles = bke::material_paint::tile_numbers(stack);
    const bool tiled = tiles.size() > 1 || tiles.first() != 1001;
    for (const int tile : tiles) {
      std::unique_ptr<MaskTexture> &mask = masks_.lookup_or_add_cb(
          {material.id.session_uid, tile}, []() { return std::make_unique<MaskTexture>(); });
      rcti changed;
      if (bke::material_paint::refresh_layer_view(stack, *layer, tile, mask->view, changed)) {
        continue;
      }
      const int width = BLI_rcti_size_x(&changed), height = BLI_rcti_size_y(&changed);
      const int size = stack.resolution;
      if (width > 0 && mask->texture && GPU_texture_width(mask->texture) == size &&
          width < size)
      {
        /* A stroke only touches a part, which keeps large canvases responsive. */
        GPU_texture_update_sub(mask->texture,
                               GPU_DATA_FLOAT,
                               &mask->view.pixels[int64_t(changed.ymin) * size + changed.xmin],
                               changed.xmin,
                               changed.ymin,
                               0,
                               width,
                               height,
                               1,
                               size);
      }
      else if (width > 0) {
        GPU_TEXTURE_FREE_SAFE(mask->texture);
        mask->texture = GPU_texture_create_2d("paint_layer_mask",
                                              stack.resolution,
                                              stack.resolution,
                                              1,
                                              gpu::TextureFormat::SFLOAT_16,
                                              GPU_TEXTURE_USAGE_SHADER_READ,
                                              mask->view.pixels.data());
        if (mask->texture) {
          GPU_texture_filter_mode(mask->texture, true);
        }
      }
      if (mask->texture) {
        view_draw(manager, ob_ref, batch, mode, mask->texture, tiled ? tile : 0);
      }
    }
  }

  void view_sync(Manager &manager, const ObjectRef &ob_ref, const State &state)
  {
    using namespace bke::material_paint;
    Object *ob = ob_ref.object;
    const Mesh &mesh = DRW_object_get_data_for_drawing<Mesh>(*ob);
    if (mesh.active_uv_map_name().is_empty()) {
      return;
    }
    Span<gpu::Batch *> batches;
    for (const int slot : IndexRange(ob->totcol)) {
      Material *material = BKE_object_material_get_eval(ob, slot + 1);
      if (!material || !material->native_paint.version) {
        continue;
      }
      if (batches.is_empty()) {
        batches = DRW_cache_mesh_surface_texpaint_get(ob);
      }
      if (slot >= batches.size() || !batches[slot]) {
        continue;
      }
      gpu::Batch *batch = batches[slot];
      if (view_ == IMAGEPAINT_VIEW_CHECKER) {
        view_draw(manager, ob_ref, batch, ViewMode::Checker, view_dummy_tx_);
        continue;
      }
      if (ELEM(view_, IMAGEPAINT_VIEW_LAYER, IMAGEPAINT_VIEW_LAYER_MASK)) {
        view_layer(manager,
                   ob_ref,
                   batch,
                   view_ == IMAGEPAINT_VIEW_LAYER ? ViewMode::Layer : ViewMode::Mask,
                   *DEG_get_original(material));
        continue;
      }
      blender::Image *image = nullptr;
      ViewMode mode = ViewMode::Data;
      if (view_ >= IMAGEPAINT_VIEW_MAPS) {
        const int map = view_ - IMAGEPAINT_VIEW_MAPS;
        if (map >= int(std::size(mesh_map_roles))) {
          continue;
        }
        const MaterialPaintData &stack = DEG_get_original(material)->native_paint;
        for (const PaintStackItem &item : stack.items) {
          if (item.kind == PAINT_STACK_TARGET && STREQ(item.role, mesh_map_roles[map])) {
            const PaintStackItem *group = find(stack, item.parent_uid);
            if (group && STREQ(group->role, "GRAPH_MAPS")) {
              image = item.image;
            }
          }
        }
        mode = ViewMode::Vector;
      }
      else if (view_ <= int(std::size(shader_channels))) {
        const StringRef role = shader_channels[view_ - 1].role;
        image = live_output(*DEG_get_original(material), view_);
        mode = color_channel(role)  ? ViewMode::Color :
               vector_channel(role) ? ViewMode::Vector :
               role == "height"     ? ViewMode::Signed :
                                      ViewMode::Data;
      }
      /* The evaluated material is not updated by every change to the layers or connections, so the
       * image was looked up in the edited one. */
      image = image ? DEG_get_evaluated(state.depsgraph, image) : nullptr;
      if (image) {
        view_image(manager, ob_ref, batch, mode, *image);
      }
      else {
        view_draw(manager, ob_ref, batch, ViewMode::Empty, view_dummy_tx_);
      }
    }
  }

  void limit_sync(Manager &manager, const ObjectRef &ob_ref)
  {
    Object *ob = ob_ref.object;
    const Mesh &mesh = DRW_object_get_data_for_drawing<Mesh>(*ob);
    if (mesh.active_uv_map_name().is_empty()) {
      return;
    }
    Span<gpu::Batch *> batches;
    for (const int slot : IndexRange(ob->totcol)) {
      const Material *material = BKE_object_material_get_eval(ob, slot + 1);
      if (!material || !material->native_paint.version || !material->native_paint.limit_image ||
          (material->native_paint.flags & MATERIAL_PAINT_LIMIT_HIDE))
      {
        continue;
      }
      if (batches.is_empty()) {
        batches = DRW_cache_mesh_surface_texpaint_get(ob);
      }
      if (slot >= batches.size() || !batches[slot]) {
        continue;
      }
      const MaterialPaintData &stack = material->native_paint;
      const bool tiled = stack.limit_image->source == IMA_SRC_TILED;
      for (const ImageTile &tile : stack.limit_image->tiles) {
        ImageUser user;
        BKE_imageuser_default(&user);
        user.tile = tile.tile_number;
        gpu::Texture *map = BKE_image_acquire_gpu_texture(stack.limit_image, &user);
        if (!map) {
          continue;
        }
        DRW_manager_get()->hold_texture(map);
        /* Brushes compare the stored bytes, but the texture is linear. */
        ImBuf *ibuf = BKE_image_acquire_ibuf(stack.limit_image, &user, nullptr);
        const bool srgb = ibuf && !ibuf->float_data() &&
                          !IMB_colormanagement_space_name_is_data(
                              stack.limit_image->colorspace_settings.name);
        BKE_image_release_ibuf(stack.limit_image, ibuf, nullptr);

        auto &sub = paint_limit_ps_.sub("Limit");
        sub.bind_texture("limit_map", map);
        sub.push_constant("limit_range", float2(stack.limit_range));
        sub.push_constant("limit_channel", stack.limit_channel);
        sub.push_constant("limit_invert", bool(stack.flags & MATERIAL_PAINT_LIMIT_INVERT));
        sub.push_constant("limit_tiled", tiled);
        sub.push_constant("limit_srgb", srgb);
        sub.push_constant("tile_offset",
                          float2((tile.tile_number - 1001) % 10, (tile.tile_number - 1001) / 10));
        sub.draw(batches[slot], manager.unique_handle(ob_ref));
        if (!tiled) {
          break;
        }
      }
    }
  }
};

}  // namespace blender::draw::overlay
