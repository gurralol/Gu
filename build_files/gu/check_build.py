#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""
Check that a build has the shaders and saved data fields of the source.

A build that mixes generated files of two build folders compiles and starts, but crashes when it
needs a shader it lacks, or loses data on saving. Runs as the last step of an install.

    check_build.py SOURCE_DIR BUILD_DIR [--program FILE]
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DEFINITION = re.compile(rb'^[ \t]*(?:GPU_SHADER_CREATE_INFO|CREATE_INFO_VARIANT)\(\s*(\w+)\s*[,)]', re.M)
COMMENT = re.compile(rb'/\*.*?\*/|//[^\n]*', re.S)
MACRO = re.compile(rb'^[ \t]*#[ \t]*define\b(?:[^\n]*\\\n)*[^\n]*', re.M)
DNA = re.compile(rb'DNAstr\[\]\s*=\s*\{(.*?)\}', re.S)
# Placeholders for shaders that are put together while the program runs.
RUNTIME = {b"OCIO_Display", b"gpu_shader_python"}
OBJECT = "source/blender/gpu/CMakeFiles/bf_gpu.dir/intern/gpu_shader_create_info.cc.o"


def shader_names(source, build):
    """Shaders defined in the files that this build registers. Names made by macros are left out."""
    files = set()
    for listing in (build/"source/blender").rglob("glsl_*_infos_list.hh"):
        for name in re.findall(r'#include "(.+)\.info"', listing.read_text()):
            for base in (listing.parent, *listing.parent.glob("intern")):
                path = source/base.relative_to(build)/name
                if path.is_file():
                    files.add(path)
    names = set()
    for path in files:
        names.update(DEFINITION.findall(MACRO.sub(b'', COMMENT.sub(b'', path.read_bytes()))))
    return names - RUNTIME


def missing_shaders(source, build):
    names = shader_names(source, build)
    if len(names) < 100:
        return [f"only {len(names)} shaders found in the source, so this check needs an update"]
    registered = (build/OBJECT).read_bytes()
    return [f"shader {name.decode()} is missing" for name in sorted(names)
            if b'\0' + name + b'\0' not in registered]


def source_dna(source, build):
    """Layout of the saved data, generated from the source as it is now."""
    with tempfile.TemporaryDirectory() as folder:
        out = [f"{folder}/{i}" for i in range(5)]
        subprocess.run([build/"bin/makesdna", *out, f"{source}/source/blender/makesdna/"],
                       check=True, stdout=subprocess.DEVNULL)
        values = DNA.search(Path(out[0]).read_bytes()).group(1)
    return bytes(int(value) & 255 for value in re.findall(rb'-?\d+', values))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("build", type=Path)
    parser.add_argument("--program", type=Path, help="Check this program instead of the one in the build")
    args = parser.parse_args()
    source, build = args.source.resolve(), args.build.resolve()

    problems = missing_shaders(source, build)
    if source_dna(source, build) not in (args.program or build/"bin/blender").read_bytes():
        problems.append("the saved data fields (DNA) differ from the source")
    if problems:
        print("This build does not match the source. Do not install or release it:", file=sys.stderr)
        print(*(f"  {problem}" for problem in problems[:20]), sep="\n", file=sys.stderr)
        print("Build again with build_files/gu/build.sh, after `box.sh ninja -t clean` if files are mixed.",
              file=sys.stderr)
        return 1
    print("The build matches the source: shaders and saved data fields")
    return 0


if __name__ == "__main__":
    sys.exit(main())
