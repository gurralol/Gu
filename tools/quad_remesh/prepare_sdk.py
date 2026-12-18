# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify and unpack the pinned openclare Linux x64 SDK into a local build tree."""
import argparse
import hashlib
from pathlib import Path
import tarfile

PACKAGE = "openclare-capi-0.44.0-linux-x64"
URL = f"https://github.com/marcgardent/openclare/releases/download/v0.44.0/{PACKAGE}.tar.gz"
SHA256 = "f40d9223e040863ba8c13e1b236625e35bd978d7c5653bf6d0f51ec94c92604a"


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=f"Download from {URL}")
    parser.add_argument("archive", type=Path)
    parser.add_argument("build_dir", type=Path)
    args = parser.parse_args()
    with args.archive.open("rb") as stream:
        if hashlib.sha256(stream.read()).hexdigest() != SHA256:
            parser.error("Unexpected openclare archive SHA-256")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as archive:
            archive.extractall(args.build_dir, filter="data")
    print((args.build_dir / PACKAGE).resolve())


if __name__ == "__main__":
    main()
