# SPDX-License-Identifier: GPL-2.0-or-later
"""Run graph jobs in a loaded blend file with --python-exit-code 1 -- jobs.json [report.json]."""
import json
from pathlib import Path
import sys

from bl_operators.material_exchange import batch_export

args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
try:
    if len(args) not in (1, 2):
        raise ValueError("Expected jobs.json and an optional new report path after --")
    jobs = json.loads(Path(args[0]).read_text(encoding='utf8'))
    result = batch_export(jobs)
except (ValueError, OSError) as exc:
    result = dict(ok=False, errors={'*': str(exc)}, jobs=[])

text = json.dumps(result, sort_keys=True, allow_nan=False)
print("MATERIAL_DESIGNER_REPORT="+text, flush=True)
if len(args) == 2:
    with Path(args[1]).open('x', encoding='utf8') as out:
        out.write(text+'\n')
if not result['ok']:
    raise RuntimeError("One or more Material Designer jobs failed")
