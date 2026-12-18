# SPDX-FileCopyrightText: 2023 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

set(INC
  ../include
  ../../ikplugin
  ../../makesrna
  ../../modifiers
  ../../nodes
  ../../python
  ../../shader_fx

  # RNA_prototypes.hh
  ${CMAKE_BINARY_DIR}/source/blender/makesrna
)

set(INC_SYS
)

set(SRC
  add_modifier_assets.cc
  interface_template_shape_key_tree.cc
  object_add.cc
  object_bake.cc
  object_bake_api.cc
  object_bake_simulation.cc
  object_camera.cc
  object_collection.cc
  object_constraint.cc
  object_data_transfer.cc
  object_data_transform.cc
  object_edit.cc
  object_hook.cc
  object_light_linking_ops.cc
  object_modes.cc
  object_modifier.cc
  object_multires_modifier.cc
  object_ops.cc
  object_random.cc
  object_relations.cc
  object_remesh.cc
  object_select.cc
  object_shader_fx.cc
  object_shapekey.cc
  object_transform.cc
  object_utils.cc
  object_vgroup.cc
  object_visual_geometry_to_objects.cc
  object_volume.cc
  object_warp.cc

  object_intern.hh
)

set(LIB
  PRIVATE bf::animrig
  PRIVATE bf::asset_system
  PRIVATE bf::blenfont
  PRIVATE bf::blenkernel
  PRIVATE bf::blenlib
  PRIVATE bf::blenloader
  PRIVATE bf::blentranslation
  PRIVATE bf::bmesh
  PRIVATE bf::depsgraph
  PRIVATE bf::dna
  bf_editor_mesh
  bf_editor_metaball
  bf_editor_grease_pencil
  PRIVATE bf::functions
  PRIVATE bf::geometry
  PRIVATE bf::gpu
  PRIVATE bf::imbuf
  PRIVATE bf::intern::clog
  PRIVATE bf::intern::guardedalloc
  PRIVATE bf::render
  PRIVATE bf::windowmanager
)


set(OPENCLARE_ROOT "" CACHE PATH "Optional openclare 0.44.0 C SDK for Quad Remesh and Quad Copy")
if(OPENCLARE_ROOT)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT WITH_INSTALL_PORTABLE)
    message(FATAL_ERROR "The Quad Remesh solver currently requires a portable Linux build")
  endif()
  set(OPENCLARE_LIB "${OPENCLARE_ROOT}/lib/libopenclare_capi.so")
  if(NOT EXISTS "${OPENCLARE_LIB}" OR NOT EXISTS "${OPENCLARE_ROOT}/include/openclare.h")
    message(FATAL_ERROR "Use tools/quad_remesh/prepare_sdk.py to prepare OPENCLARE_ROOT")
  endif()
  add_library(openclare_capi SHARED IMPORTED GLOBAL)
  set_target_properties(openclare_capi PROPERTIES
    IMPORTED_LOCATION "${OPENCLARE_LIB}"
    IMPORTED_NO_SONAME TRUE
  )
  set_source_files_properties(quad_remesh.cc PROPERTIES
    INCLUDE_DIRECTORIES "${OPENCLARE_ROOT}/include"
  )
  set_source_files_properties(object_ops.cc PROPERTIES COMPILE_DEFINITIONS WITH_OPENCLARE)
  list(APPEND SRC
    quad_capture.cc
    quad_copy.cc
    quad_guides.cc
    quad_job.hh
    quad_modifier.cc
    quad_modifier.hh
    quad_overlay.cc
    quad_overlay.hh
    quad_panel.cc
    quad_panel.hh
    quad_preview.hh
    quad_remesh.cc
    quad_remesh.hh
    quad_validate.cc
  )
  list(APPEND LIB PRIVATE openclare_capi)
  install(FILES "${OPENCLARE_LIB}" DESTINATION lib)
  install(FILES "${OPENCLARE_ROOT}/LICENSE" DESTINATION license RENAME openclare.txt)
endif()

if(WITH_PYTHON)
  add_definitions(-DWITH_PYTHON)
endif()

if(WITH_EXPERIMENTAL_FEATURES)
  add_definitions(-DWITH_SIMULATION_DATABLOCK)
endif()

blender_add_lib(bf_editor_object "${SRC}" "${INC}" "${INC_SYS}" "${LIB}")

# RNA_prototypes.hh
add_dependencies(bf_editor_object bf_rna)
