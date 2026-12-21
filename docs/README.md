# Gu development

Open [the dashboard](index.html) locally to filter plans by feature and checklist status. Run `python3 docs/dashboard.py` from the repository root after changing checklists. New plans appear automatically. Add a test link in [dashboard.py](dashboard.py) for each new feature.

| Area | Where to start |
| --- | --- |
| Artist workflows | [Guides](guides/README.md) |
| Engineering | [Plans](plans/) and [validation notes](research/README.md) |
| Design | [Master scenes and renders](../Artwork/README.md) and [packaged branding](../release/branding/README.md) |
| Implementation | [Native code](../source/blender/), [UI scripts](../scripts/startup/bl_ui/) and [tests](../tests/python/) |
| Blender documentation | [Upstream documentation and API sources](../doc/) |

## Compatibility

Keep the filenames of linked brush libraries and MatCaps stable. Existing scenes, studio light settings and scripts can refer to these names directly. The `blendphys_` property and operator IDs, mesh attributes and `BLENDPHYS_` environment variables are compatibility interfaces. The sculpt catalog retains its original UUID.

Use `~/Projects/Gu` and `~/Projects/build_gu` for current local work. Older checkouts, linked worktrees and CMake caches can still rely on the previous directory aliases. Keep them until those paths have been migrated.
