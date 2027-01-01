# Historical registrations for porting to native workflows in Phase B.
# Paths are relative to tests/python/CMakeLists.txt.

  add_blender_test(
    bl_material_paint_version_one
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/version_one.py
  )

  add_blender_test(
    bl_material_paint_scenes
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/scenes.py
  )

  add_blender_test(
    bl_material_library_inventory
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/inventory.py
  )

  add_blender_test(
    bl_material_paint_stack_v2
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/stack_v2_test.py
  )

  add_blender_test(
    bl_material_paint_conversion
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/conversion_test.py
  )

  add_blender_test(
    bl_material_paint_validation
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/validation_test.py
  )

  add_blender_test(
    bl_material_paint_evaluation
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/evaluation_test.py
  )

  add_blender_test(
    bl_material_paint_output
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/output_test.py
  )

  add_blender_test(
    bl_material_paint_evaluation_pattern
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/evaluation_pattern_test.py
  )

  add_blender_test(
    bl_material_library_pack_export
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/pack_export.py
  )

  add_blender_test(
    bl_material_library_pack_dependencies
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/pack_dependencies.py
  )

  add_blender_test(
    bl_material_library_pack_install
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/pack_install.py
  )

  add_blender_test(
    bl_material_library_shelf
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/shelf.py
  )

  add_blender_test(
    bl_material_paint_recipe
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/recipe_test.py
  )

  add_blender_test(
    bl_material_paint_anchor
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/anchor_test.py
  )

  add_blender_test(
    bl_material_paint_steel
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/steel_test.py
  )

  add_blender_test(
    bl_material_paint_recipe_reuse
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/recipe_reuse.py
  )

  add_blender_test(
    bl_material_paint_steel_delivery
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/steel_delivery.py
  )

  add_blender_test(
    bl_material_library_shelf_apply
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/shelf_apply.py
  )

  add_blender_test(
    bl_material_paint_generators
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/generators_test.py
  )

  add_blender_test(
    bl_material_paint_runtime
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/runtime_test.py
  )

  add_blender_test(
    bl_material_paint_layer_tree
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/layer_tree.py
  )

  add_blender_test(
    bl_material_paint_effects
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/effects_test.py
  )

  add_blender_test(
    bl_material_paint_mapping
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/mapping_test.py
  )

  add_blender_test(
    bl_material_paint_smart
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/smart_test.py
  )

  add_blender_test(
    bl_material_paint_bake
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/bake_test.py
  )

  add_blender_test(
    bl_material_library_views
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/catalog_views.py
  )

  add_blender_test(
    bl_material_library_quality
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/catalog_quality.py
  )

  add_blender_test(
    bl_material_library_core
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/core_actions.py
  )

  add_blender_test(
    bl_material_library_browser
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/browser_test.py
  )

  add_blender_test(
    bl_material_paint_view
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/view_test.py
  )

  add_blender_test(
    bl_material_paint_pack_failure
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/pack_failure.py
  )

  add_blender_test(
    bl_material_paint_legacy_save_failure
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/legacy_save_failure.py
  )

  add_blender_test(
    bl_material_paint_native_style
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_style.py
  )

  add_blender_test(
    bl_material_paint_native_designer
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_designer.py
  )

  add_blender_test(
    bl_material_paint_native_raster
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_raster.py
  )

  add_blender_test(
    bl_material_paint_native_surface_patterns
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_surface_patterns.py
  )

  add_blender_test(
    bl_material_paint_native_designer_recovery
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_designer_recovery.py
  )

  add_blender_test(
    bl_material_paint_native_asset_recovery
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_asset_recovery.py
  )

  add_blender_test(
    bl_material_paint_native_patterns
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_patterns.py
  )

  add_blender_test(
    bl_material_paint_native_anchor
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_anchor.py
  )

  add_blender_test(
    bl_material_paint_native_filters
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_filters.py
  )

  add_blender_test(
    bl_material_paint_native_paths
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_paths.py
  )

  add_blender_test(
    bl_material_paint_native_mask_images
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_mask_images.py
  )

  add_blender_test(
    bl_material_paint_native_history_import
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_history_import.py
  )

  add_blender_test(
    bl_material_paint_native_mesh_maps
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_mesh_maps.py
  )

  add_blender_test(
    bl_material_paint_native_breakup
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/native_breakup.py
  )

  add_blender_test(
    bl_material_paint_channels
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/channels_test.py
  )

  add_blender_test(
    bl_material_paint_flatten
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/flatten_test.py
  )

  add_blender_test(
    bl_material_paint_background_stroke
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/background_stroke.py
  )

  add_blender_test(
    bl_material_designer_prototype
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_prototype.py
  )

  add_blender_test(
    bl_material_designer_editor
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_test.py
  )

  add_blender_test(
    bl_material_designer_sources
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_sources.py
  )

  add_blender_test(
    bl_material_designer_filters
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_filters.py
  )

  add_blender_test(
    bl_material_designer_filters_graph
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_filters_graph.py
  )

  add_blender_test(
    bl_material_designer_reopen
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_reopen.py
  )

  add_blender_test(
    bl_material_designer_paint
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_paint.py
  )

  add_blender_test(
    bl_material_library_publish
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/library_publish.py
  )

  add_blender_test(
    bl_material_library_graph
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/library_graph.py
  )

  add_blender_test(
    bl_material_library_versions
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/library_versions.py
  )

  add_blender_test(
    bl_material_library_editable
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/library_editable.py
  )

  add_blender_test(
    bl_material_designer_exchange
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_exchange.py
  )

  add_blender_test(
    bl_material_designer_batch
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_batch.py
  )

  add_blender_test(
    bl_material_designer_sources_examples
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_sources_examples.py
  )

  add_blender_test(
    bl_material_designer_groups
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_groups.py
  )

  add_blender_test(
    bl_material_designer_templates
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_templates.py
  )

  add_blender_test(
    bl_material_designer_load_ui
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/designer_load_ui.py
  )

  add_blender_test(
    bl_material_paint_history
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/history_test.py
  )

  add_blender_test(
    bl_material_paint_resolution
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/resolution_test.py
  )

  add_blender_test(
    bl_material_paint_transfer
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/transfer_test.py
  )

  add_blender_test(
    bl_material_paint_surface_tools
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/surface_tools_test.py
  )

  add_blender_test(
    bl_material_paint_integrations
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/integrations_test.py
  )

  add_blender_test(
    bl_material_paint_delivery_tiles
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/delivery_tiles.py
  )

  add_blender_test(
    bl_material_paint_delivery_sets
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/delivery_sets.py
  )

  add_blender_test(
    bl_material_paint_delivery_templates
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/delivery_templates.py
  )

  add_blender_test(
    bl_material_paint_delivery_presets
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/delivery_presets.py
  )

  add_blender_test(
    bl_material_paint_delivery_sources
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/delivery_sources.py
  )

  add_blender_test(
    bl_material_paint_delivery_publish
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/delivery_publish.py
  )

  add_blender_test(
    bl_material_paint_delivery_portable
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/delivery_portable.py
  )

  add_blender_test(
    bl_material_paint_delivery_character
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/delivery_character.py
  )

  add_blender_test(
    bl_material_library_motifs
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/library_motifs.py
  )

  add_blender_test(
    bl_material_library_remote_metadata
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/remote_metadata.py
  )

  add_blender_test(
    bl_material_library_remote_adapter
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/remote_adapter.py
  )

  add_blender_test(
    bl_material_library_remote_download
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/remote_download.py
  )

  add_blender_test(
    bl_material_library_remote_lifecycle
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/remote_lifecycle.py
  )

  add_blender_test(
    bl_material_library_remote_install
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/remote_install.py
  )

  add_blender_test(
    bl_material_paint_integrations_style
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/integrations_style.py
  )

  add_blender_test(
    bl_material_paint_history_recovery
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/materials/history_recovery.py
  )

  add_blender_test(
    bl_paint_stack_udim
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/stylized/udim_test.py
  )

  add_blender_test(
    bl_paint_stack_multi
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/stylized/multi_test.py
  )

  add_blender_test(
    bl_paint_stack_portable
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/stylized/portable_test.py
  )

  add_blender_test(
    bl_paint_stack_material
    --python ${CMAKE_CURRENT_LIST_DIR}/sculpt_paint/stylized/stack_test.py
  )
