# Rebuild the local material library

The candidate contains the 120-item Core archive and four independent
themed archives. Open **Material Assets** in Texture Paint and use **Install
Material Pack** with the chosen ZIP files. Keep the unmodified archives for
repair. The 970 local IDs have no distribution approval. The ledger, source
clearance and explicit review records are separate from these build checks.

Use the matching Gu 5.3.1 checkout, installed resources and stylized brush
library. The reviewed binary hashes were `f50030167c5e` and `db331e0ce8e0`.
Use Linux system Python with Cairo and Pillow for offline cutout rendering.
Blender supplies NumPy for all material work. Start from the checkout root
with the actual Gu build in `../build_gu/bin`. Use a fresh output directory
and an isolated profile. No command below registers assets in your own profile.

```bash
set -euo pipefail
out=$(mktemp -d)
mkdir -p "$out"/Stage{2,3,4,5}
export BLENDER_USER_CONFIG="$out/profile"
lib=tools/painting/library
tests=tests/python/sculpt_paint/materials
stage="$out/Stage5"
core="$out/Stage4/Core"
gu=(../build_gu/bin/blender -b --factory-startup --offline-mode --disable-autoexec -t 4 -noaudio --python-exit-code 1)
"${gu[@]}" -P "$lib/pilot.py" -- "$out/Stage2/Pilot"
"${gu[@]}" -P "$lib/core.py" -- "$out/Assembly"
"${gu[@]}" -P "$lib/core_review.py" -- "$out/Assembly" "$out/CoreReview"
"${gu[@]}" -P "$tests/core_brush_replay.py" -- "$out/Assembly" "$out/CoreReview/brush-replay.json"
"${gu[@]}" -P "$lib/core_stage.py" -- "$out/Assembly" "$out/CoreReview" "$out/Stage3/Core"
"${gu[@]}" -P "$lib/offline.py" -- "$out/Stage3/Core" "$core"
"${gu[@]}" -P "$lib/certify.py" -- "$core.zip" "$out/Stage4/OfflineReview"
for file in "$lib"/studies/L7.*a*.txt
do
    order=$(basename "$file" .txt)
    "${gu[@]}" -P "$lib/launch_build.py" -- "$stage" "$order"
done
for file in "$lib"/studies/L7_*d*.py
do
    order=$(basename "$file" .py)
    order=${order/_/.}
    python3 "$lib/cutouts.py" "$stage" "$order"
    "${gu[@]}" -P "$lib/cutout_build.py" -- "$stage" "$order"
done
for theme in industrial nature character stylized
do
    "${gu[@]}" -P "$lib/launch_replay.py" -- "$stage" "$theme"
    "${gu[@]}" -P "$lib/launch_packs.py" -- "$stage" "$theme"
done
for theme in offline industrial nature character stylized
do
    for script in launch_sheets launch_install launch_regress
    do
        "${gu[@]}" -P "$lib/$script.py" -- "$stage" "$core" "$theme"
    done
done
"${gu[@]}" -P "$lib/launch_compare.py" -- "$stage" "$core"
"${gu[@]}" -P "$lib/launch_migrate.py" -- "$stage"
python3 "$lib/launch_storage.py" "$stage"
"${gu[@]}" -P "$tests/remote_install.py" -- "$stage/Packs/stylized.zip" "$stage/Install/Hosted.json"
"${gu[@]}" -P "$tests/launch_examples.py" -- "$stage"
for theme in industrial nature character stylized
do
    "${gu[@]}" -P "$lib/launch_probe.py" -- "$stage" "$theme"
done
python3 "$lib/launch_report.py" "$stage"
```

Check work-order sheets, actual stroke cards and full-size examples. Compare
the seven similarity groups in `studies/CROSS_PACK.md`. Stop on any new group,
unexplained regression, broken dependency or failed verification. Revisions
need fresh evidence. Blender ID serialization, generated control identifiers,
timings and renderer output can change between builds. Compare the source,
functional results and regression renders. Keep the exact original payloads
to reproduce a particular archive byte for byte.

After review, create the local evidence bundle and verify it independently.

```bash
python3 "$lib/launch_freeze.py" freeze "$stage"
python3 "$lib/launch_freeze.py" verify "$stage"
```

The verify command checks content against the local snapshot. Keep the
manifest digest separately. It establishes integrity relative to that
snapshot and conveys no authorization or proof of authorship. Preserve
older revisions and rerun the process in a fresh directory for any changes.
