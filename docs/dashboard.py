# SPDX-License-Identifier: GPL-2.0-or-later
"""Refresh the offline development overview from the Gu plan checklists."""
from html import escape
from pathlib import Path
import re

DOCS = Path(__file__).resolve().parent
MOD = 'modeling/modifiers/'
PLANS = {
    'CHARACTER_TOOLS': ('Character tools', 'Character', 'sculpt_paint/physical_groom_ui.py'),
    'PHYSICS': ('Character physics', 'Simulation', MOD + 'physics_body_character.py'),
    'SCULPTING': ('Native sculpting', 'Art', 'sculpt_paint/native_sculpt.py'),
    'WINDOWS_RELEASE': ('Windows releases', 'Platform', '../../build_files/windows/portable/smoke.py'),
    'GARMENT': ('Garment creation', 'Character', 'bl_tools.py'),
    'LIQUID': ('Liquid simulation', 'Simulation', MOD + 'physics_liquid_cuda.py'),
    'REFERENCE_BOARD': ('Reference Board', 'Art', 'bl_references.py'),
    'PAINTING': ('Texture painting', 'Art', 'sculpt_paint/stylized/'),
    'SCULPT_CLAY': ('Clay brushes', 'Art', 'sculpt_paint/clay_compare.py'),
    'VOLUME_PAINT': ('Volume weights', 'Art', 'sculpt_paint/weight_paint_volume_test.py'),
    'QUAD_REMESH': ('Quad remeshing', 'Geometry', 'sculpt_paint/quad_remesh.py'),
    'TETRAHEDRALIZE_SYMMETRY': ('Tetrahedral symmetry', 'Geometry', MOD + 'tetrahedralize_symmetry.py'),
    'WORLD_SETTINGS': ('World settings', 'Simulation', MOD + 'tetrahedral_softbody_world.py'),
    'JIGGLE': ('Jiggle bones', 'Simulation', MOD + 'physics_body_jiggle_stability.py'),
    'EVALUATION_SPLIT': ('Rig evaluation', 'Character', MOD + 'tetrahedral_softbody_driver.py'),
    'CONSOLIDATION': ('Tool consolidation', 'Character', 'bl_tools.py'),
    'DLSS': ('DLSS and playblasts', 'Rendering', 'cycles_render_tests.py'),
    'WORKBENCH_PANORAMIC': ('Panoramic cameras', 'Rendering', 'workbench_render_tests.py'),
    'CUDA': ('Cycles CUDA', 'Rendering', 'cycles_render_tests.py'),
}


def generate():
    cards = []
    remaining = 0
    plans = dict(PLANS)
    for path in sorted((DOCS / 'plans').glob('*_PLAN.md')):
        key = path.stem.removesuffix('_PLAN')
        plans.setdefault(key, (key.replace('_', ' ').title(), 'Other', ''))
    for key, (title, area, test) in plans.items():
        path = DOCS / 'plans' / (key + '_PLAN.md')
        text = path.read_text()
        headings = escape(' '.join(re.findall(r'^## (.+)', text, re.M)))
        tasks = re.findall(r'^[ \t]*[-*] \[([ xX])\] (.+)', text, re.M)
        todo = [text for mark, text in tasks if mark == ' ']
        done = len(tasks) - len(todo)
        remaining += len(todo)
        state = ('Open' if done else 'Planned') if todo else ('Checked' if tasks else 'Notes')
        test_path = (DOCS.parent / 'tests/python' / test).resolve()
        if not test_path.exists():
            raise FileNotFoundError(test_path)
        target = '../' + test_path.relative_to(DOCS.parent).as_posix()
        items = ''.join('<li>' + escape(line.replace('**', '').replace('`', '')) + '</li>' for line in todo)
        details = f'<details><summary>{len(todo)} open</summary><ul>{items}</ul></details>' if todo else ''
        cards.append(f'''<article data-state="{state}" data-topics="{headings}">
<small>{area}</small><h2><a href="plans/{path.name}">{title}</a></h2>
<progress aria-label="{title}" value="{done}" max="{len(tasks) or 1}"></progress>
<footer><span>{done} / {len(tasks)} checked</span><a href="{target}">Tests ↗</a></footer>
{details}</article>''')
    page = (DOCS / 'dashboard.template.html').read_text()
    page = page.replace('<!--CARDS-->', '\n'.join(cards))
    (DOCS / 'index.html').write_text(page.replace('PLAN_COUNT', str(len(cards))).replace('TODO_COUNT', str(remaining)))


if __name__ == '__main__':
    generate()
