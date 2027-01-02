#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Usage: build.sh [ninja arguments]. Builds and installs the working copy of Gu, never the artist's.
# The install step runs check_build.py.
exec sh "$(dirname "$0")/box.sh" ninja "$@" install
