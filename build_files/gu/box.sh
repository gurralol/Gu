#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Usage: box.sh command...
#
# Gu has two build folders, and both are configured with the path of the artist's copy. This mounts
# the working build over that path, so that nothing reads from or writes to the artist's copy.
# Without it, ninja mixes the two: it reads old generated files from one and compiles in the other.
WORK=${GU_WORK:-$HOME/Projects/build_gu_work}
COPY=${GU_COPY:-$HOME/Projects/build_gu}
exec nice -n 19 bwrap --dev-bind / / --bind "$WORK" "$COPY" --chdir "$COPY" "$@"
