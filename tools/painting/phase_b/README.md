# Phase B source references

These files are outside Gu's startup and install trees. They preserve work on
Designer, the library, delivery, mesh inputs, surface tools and the paused smart
recipe reader during removal of the old Gu layer engine. They are source
references, not an importable package. They still refer to APIs that no longer
exist. Port the features to the native stack before exposing their controls.
The previous integration can be inspected at 76f46a16d5a.

Use [the artist workflow plan](../../../docs/plans/PAINTING_RESUME.md) for the
required feature inventory. [test_ports.cmake](test_ports.cmake) records the
90 remaining registrations that depend on removed APIs. Two others passed
unchanged and run again. The [feature check](../../../docs/plans/PAINTING_AUDIT.md)
lists a decision for each group. Restore functional coverage per feature
as each workflow returns. Retire migration-only assertions. The active suite
runs native functional checks and independent brush and sculpt controls.
Preserve existing native project edits and retain independent test references.
