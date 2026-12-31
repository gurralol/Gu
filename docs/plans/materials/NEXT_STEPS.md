# What to tackle after the Stage 5 build

This is a technical review of the local candidate. The three timed scripts
exercise software. No artist interviews, production export requests or physical
pen sessions are represented. Collect those separately before committing a
larger feature or changing category counts.

## Order of work

1. **Protect existing work across machines.** Interrupted saves, cancellation,
   full disks, missing tips, repeated slots and the stale high mesh case now
   have regression coverage. Keep the recovered blend and manifest checks in
   CI. Open a collected project in Windows with the original drive unavailable.
   Compare signed height, normal directions, transparency, sparse tiles and
   source hashes with Linux. Require successful recovery from a missing file.
   Recheck low-memory paths on another GPU. These are prerequisites for claiming
   portability. Review the [performance and recovery evidence](PRODUCTION_RESULTS.md).
2. **Measure and improve painting feedback.** Recorded Draw shows a line until
   release. Test a representative textured brush, an eraser and plain Draw
   using a physical pen and mouse. Check the first and last dab, hover, pressure,
   Ctrl, Esc and crossing between editors. Capture input-to-presentation latency
   separately from operator time. Try a temporary low-resolution stroke overlay
   only if it preserves replay, undo, old keymaps and cancellation. Keep native
   raster painting available. Surface tools and masks should identify their
   active canvas before input.
3. **Remove long waits on large work.** A complete 4K refinement took 1.14 s
   and a 20-layer 4K color pass 6.22 s. Profile changed blocks, RNA pixel
   transfers and invalidation before spending memory on larger caches. Use an
   interruptible job with revision checks before publishing a result. For
   Designer, the 256² morphology sample took 631 ms versus 9.21 ms for
   components and under 5 ms for the other four filter families
   (`Stage4/Filters/9.*.json`). These are single samples. Repeat warm timings
   by node, compare distance and bevel to reference masks, test empty and
   wrapping inputs, then decide what to accelerate. The 512² showcase graph
   exports took 128–194 ms on a separate workload. Avoid extrapolating either
   measurement to arbitrary graphs.
4. **Reduce delivery mistakes.** The first scripted prop export stopped at
   an empty template. In user testing record whether the preset is found
   without help, whether selected sets match the intended files and whether
   users distinguish preview from delivery. Step 14.4b added a direct
   preset menu to empty stacks. Check discoverability before adding controls.
   Avoid automatically overwriting a custom template.
   Compare actual target imports of the [six layouts](DELIVERY.md) before
   adding more. Track the engine version, normal convention, shader hookups,
   desired maps and any workaround in each request.
5. **Improve findability before ordering more assets.** The [catalog search
   review](LAUNCH.md#search-and-voluntary-feedback) reduced empty scripted
   searches from eight to five. Examine the remaining queries by task.
   In particular, a mask that matches the query may still be unusable when
   the artist needs a generator. Record voluntary results by asset kind and
   successful reuse. Keep the allocation unchanged in the meantime.
   Resolve review and distribution status for the current 970 first.

A change to old-file reading, stable identifiers, replay or packed results
needs its own migration tests, independent of any optional format exploration.
