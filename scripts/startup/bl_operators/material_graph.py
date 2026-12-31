# SPDX-License-Identifier: GPL-2.0-or-later
"""Material graph typing and compilation."""
import numpy as np


NUMERIC = {'SCALAR', 'HEIGHT', 'MASK'}


def origin(socket):
    visited = set()
    while socket.is_linked:
        port = socket.links[0].from_socket
        if port.node.bl_idname != 'NodeReroute':
            return port
        if port.node in visited:
            raise ValueError("Cycle through reroutes")
        visited.add(port.node)
        socket = port.node.inputs[0]
    return None


def connection(socket):
    src = origin(socket)
    if src:
        a, b = src.kind, socket.kind
        if not (a == b or b == 'ANY' or a in NUMERIC and b in NUMERIC | {'COLOR'}):
            raise ValueError(f"{socket.node.name} · {socket.name} needs {b.title()}, got {a.title()}")
    return src


def convert(data, a, b):
    """No implicit luminance, color space conversion, vector packing or normal decoding."""
    if a == b or b == 'ANY':
        return data
    if a in NUMERIC:
        if b in NUMERIC:
            return np.clip(data, 0, 1) if b == 'MASK' else data
        if b == 'COLOR':
            return np.concatenate((data, data, data, np.ones_like(data)), axis=-1)
    raise ValueError(f"Incompatible {a} and {b} sockets")


def _outputs(tree, selected=None):
    sinks = {}
    for node in tree.nodes:
        if node.bl_idname != 'MaterialDesignerOutput':
            continue
        name = node.channel.strip().lower()
        if selected is not None and name not in selected:
            continue
        if not name or name in sinks:
            raise ValueError(f"{node.name} needs a unique output channel")
        src = connection(node.inputs[0])
        if not src:
            raise ValueError(f"Connect a result to {name}")
        sinks[name] = src
    if selected and set(selected) - sinks.keys():
        raise ValueError("Missing output " + ", ".join(sorted(set(selected) - sinks.keys())))
    if not sinks:
        raise ValueError("Add and connect a Material Output")
    return sinks


def outputs(tree):
    return {name: port.kind for name, port in _outputs(tree).items()}
