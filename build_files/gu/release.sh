#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copies the working build of Gu into the artist's copy. Only when asked to, with tested work, and
# only if the build matches the source and no window of the artist's copy is open.
WORK=${GU_WORK:-$HOME/Projects/build_gu_work}
COPY=${GU_COPY:-$HOME/Projects/build_gu}
SOURCE=$(cd "$(dirname "$0")/../.." && pwd)

# Programs of the working build run under the same path, but are a different file.
copy_is_open() {
  for process in /proc/[0-9]*; do
    [ "$(readlink "$process/exe" 2>/dev/null | sed 's/ (deleted)//')" = "$COPY/bin/blender" ] &&
      [ "$(stat -c %i -L "$process/exe" 2>/dev/null)" != "$(stat -c %i "$WORK/bin/blender")" ] && return 0
  done
  return 1
}

python3 -I "$SOURCE/build_files/gu/check_build.py" "$SOURCE" "$WORK" || exit 1
if copy_is_open; then echo "The artist's Gu is open, nothing was copied"; exit 1; fi
nice -n 19 rsync -a --delay-updates --exclude __pycache__ "$WORK/bin/" "$COPY/bin/" || exit 1
if copy_is_open; then echo "WARNING: the artist's Gu was opened during the copy"; exit 1; fi
cmp "$WORK/bin/blender" "$COPY/bin/blender" || exit 1
echo "Released $(date +%T)"
