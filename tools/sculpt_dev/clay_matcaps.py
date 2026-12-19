# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate the CC0 clay lighting maps with NumPy and OpenImageIO's oiiotool."""
from pathlib import Path
import subprocess
import tempfile

import numpy as np


def lighting(size):
    # PFM scanlines start at the bottom. Extend the rim through the unused corners.
    axis = (np.arange(size) + .5 - size / 2) / (.496 * size)
    x, y = np.meshgrid(axis, axis)
    radius = np.maximum(1, np.hypot(x, y))
    x, y = x / radius, y / radius
    z = np.sqrt(np.maximum(0, 1 - x*x - y*y))
    key = .36*x + .48*y + .8*z
    # Broad frontal fill, soft terminator, cool reflected light under the jaw.
    diffuse = (.008 + .066*z**1.35 + .159*np.maximum(0, .85*key + .15)**1.5)
    bounce = .011*np.maximum(0, -y)*z
    clay = diffuse[..., None] * [1, .775, .625] + bounce[..., None] * [.85, .91, 1]
    half = (.36*x + .48*y + 1.8*z) / np.sqrt(3.6)
    sheen = .062*np.maximum(0, half)**16 + .079*np.maximum(0, half)**68
    highlight = sheen[..., None] * [1, .956, .908]
    return clay, highlight


def write_map(path, passes):
    with tempfile.TemporaryDirectory() as folder:
        command = ["oiiotool", "--noautocc", "--nosoftwareattrib"]
        for name, pixels in zip(('diffuse', 'specular'), passes):
            pfm = Path(folder) / (name + '.pfm')
            h, w, _ = pixels.shape
            with pfm.open('wb') as stream:
                stream.write(f'PF\n{w} {h}\n-1.0\n'.encode())
                pixels.astype('<f4').tofile(stream)
            command += [str(pfm), '--ch', 'R,G,B,A=1', '--chnames',
                        ','.join(f'{name}.{channel}' for channel in 'RGBA')]
        subprocess.run(command + ['--chappend', '--sattrib', 'DateTime', '2026:12:19 00:00:00', '-d', 'half',
                                  '--compression', 'zip', '-o', str(path)], check=True)


if __name__ == '__main__':
    target = Path(__file__).resolve().parents[2] / 'release/datafiles/studiolights/matcap'
    brown = lighting(512)
    grey = [np.repeat((rgb @ [.2126, .7152, .0722])[..., None], 3, axis=2) for rgb in brown]
    write_map(target / 'blendphys_clay_brown.exr', brown)
    write_map(target / 'blendphys_clay_grey.exr', grey)
