# Repeatable qualification for each content wave

Use a fresh output directory and disposable preferences for every attempt.
Archive results against a checkout revision, binary hash, installed script
revision, OS, CPU, GPU and driver. Record whether tests used checkout scripts.
Do not update reference renders as a side effect of verification.

## Application

Build and install Gu from the matching checkout. From the repository root in
a configured Linux checkout, with a display for the live tests, run the following.
Set `stage` to an existing Stage 5 examples folder. Keep the V1 fixtures read-only.

```bash
set -euo pipefail
build=../build_gu
stage="$HOME/Documents/ChatGPT/Gu/Materials/Stage5"
tests=tests/python/sculpt_paint/materials
output=$(mktemp -d)
export BLENDER_USER_RESOURCES="$output/profile"
mkdir -p "$BLENDER_USER_RESOURCES" "$output/Live"
cmake --build "$build" --target install --parallel 8
filter='^bl_(sculpt|weight_paint|vertex_paint|grease_pencil|texture_paint|stylized_paint|paint_stack|surface_patterns|material_paint_|material_designer_|material_library_)'
ctest --test-dir "$build" --no-tests=error -N -R "$filter"
ctest --test-dir "$build" --no-tests=error -j 4 -R "$filter" --output-on-failure
python3 -m unittest discover -s tools/painting/library
python3 tests/python/sculpt_paint/stylized/foreground_tests.py "$build/bin/blender"
gu=("$build/bin/blender" --offline-mode --factory-startup --disable-autoexec -t 4 -noaudio --python-exit-code 1)
"${gu[@]}" -b -P "$tests/version_one.py" -- --verify "$stage/../V1"
"${gu[@]}" -b -P "$tests/production_examples.py" -- "$stage"
"${gu[@]}" -b -P "$tests/production_exercises.py" -- "$output/Exercises"
"${gu[@]}" -b -P "$tests/resolution_test.py" -- large
for case in workspace history transfer resolution designer_templates
do
  "${gu[@]}" --enable-event-simulate -p 0 0 1280 940 -P "$tests/${case}_live.py" -- "$output/Live" | tee "$output/$case.log"
  grep PASS "$output/$case.log"
done
for backend in vulkan opengl
do
  "${gu[@]}" --enable-event-simulate --gpu-backend "$backend" -P "$tests/gpu_live.py" | tee "$output/$backend.log"
  grep 'PASS material compute' "$output/$backend.log"
done
```

Record skipped devices separately. Inspect logs for exceptions even if the
process returned success. Compare with [Stage 5 results](PRODUCTION_RESULTS.md)
and repeat the [timing and memory matrix](RUNTIME.md) on matched hardware.
Run a physical pen and mouse session and the three timed artist tasks. Record
time to first visible result, missteps, recovery and completion independently
from scripted execution. Reopen a moved portable project on another OS.
Report actual engine imports separately from decoded output checks.

## Library

1. Preserve all earlier ZIPs, frozen manifests, pins and packed scenes.
   Verify the *existing* snapshot before rebuilding. The following commands
   read the prior evidence and write a new allocation in the scratch directory.
   Compare released IDs to the ledger. Revise the plan before changing targets.

   ```bash
   lib=tools/painting/library
   python3 "$lib/launch_freeze.py" verify "$stage"
   python3 "$lib/growth.py" "$output/allocation.csv"
   ```
2. Follow the [complete offline rebuild](../../../tools/painting/library/studies/REBUILD.md)
   in a **separate shell and fresh directory**. Retain the raw native assets,
   reviewed references, dependency closure and original rights records.
   For an expanded catalog revise the versioned work orders, category totals
   and fixtures before using the five-pack recipe.
3. Rerun pilot repair and migration, Core v1 → v2 → v1 → v2, private edits,
   alternate install orders, loopback and offline restart. Reopen the packed
   migration scene without a library. Rebuild the pinned graph sources against
   each supported schema. Record differences, deprecations, replacements and
   the last compatible build. Keep the existing schema test until all earlier
   versions have a documented reader or conversion.
4. Regenerate contact sheets, render all themes twice using Cycles and Eevee,
   review similarity flags, then measure unique bytes, reuse, cold install,
   indexing and warm search. After the new snapshot exists, run
   `python3 "$lib/pilot_revisions.py" "$stage"` and
   `python3 "$lib/search_review.py" "$stage"` on the **new** tree. Keep
   these reports alongside the snapshot. Review query gaps with volunteers
   before changing the allocation. Preserve earlier evidence separately.
5. For 1,500, 3,000, 5,000 and 7,600, count distinct approved IDs at each
   review. Report local, approved and released totals separately. Preserve
   original content, attribution, independent review records and license
   evidence for every dependency. Block release on unresolved input, rights,
   migration, corruption or review failures. Freeze only the intended set,
   verify the archive and retain its digest separately. A verified local
   package alone has no distribution clearance.
