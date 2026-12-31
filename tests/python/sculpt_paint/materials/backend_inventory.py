# SPDX-License-Identifier: GPL-2.0-or-later
"""Print the current node and slot dependencies, grouped by migration test. Run with Python."""
import ast
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[4]
TESTS = Path(__file__).resolve().parents[1]
# Include Designer authoring and shader output boundaries, even when they will remain.
AREAS = (
    ("16.1 native target", "stylized/stack_stress", "paint_stack material_channel_paint material_history"),
    ("16.2 layer API", "materials/layer_tree", "material_layers material_stack_v2 material_resolution"),
    ("16.4 surface sources", "materials/surface_tools_test", "material_surface_mesh material_surface_source"),
    ("17.2 dependencies", "materials/evaluation_pattern_test", "material_eval material_effects material_channels"),
    ("17.3 operations", "materials/recipe_test", "material_recipe material_parameters paint_style"),
    ("17.3 Designer inputs", "materials/designer_paint",
     "material_designer material_designer_space material_exchange material_graph material_graph_paint "
     "material_groups material_templates material_publish_graph"),
    ("18.1 shader adapter", "materials/output_test", "material_output material_flatten"),
    ("18.2 library", "materials/library_editable",
     "material_pack material_publish material_shelf material_shelf_io material_shelf_core "
     "paint_library material_delivery_sources material_examples"),
)
PATTERN = re.compile(r'\b(paint_uid|paint_role|paint_active_slot|paint_clone_slot|texture_paint_images|'
                     r'texture_paint_slots|node_tree|nodes|links)\b')


def inventory():
    owners = {}
    for area, test, modules in AREAS:
        assert (TESTS / (test + ".py")).is_file(), test
        for module in modules.split():
            assert module not in owners
            owners[module] = area, test
    for path in sorted((ROOT / "scripts/startup/bl_operators").glob("*.py")):
        if not path.name.startswith(("paint_", "material_")):
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                name = node.attr
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                name = node.value
            else:
                continue
            if PATTERN.fullmatch(name):
                assert path.stem in owners, (path, node.lineno, name)
                yield (*owners[path.stem], path.name, node.lineno, name)


if __name__ == "__main__":
    for record in sorted(set(inventory())):
        print(*record, sep="\t")
