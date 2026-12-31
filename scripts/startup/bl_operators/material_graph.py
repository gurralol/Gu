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

from collections import Counter
from dataclasses import replace
from .material_nodes import Context, OPERATIONS, COMPONENTS


class Plan:
    """Topological order and last-use counts for one set of requested graph sinks."""

    def __init__(self, tree, selected=None, parents=()):
        if tree in parents:
            raise ValueError(f"Nested group cycle at {tree.name}")
        self.tree = tree
        self.sinks = _outputs(tree, selected)
        self.steps = {}
        self.readers = Counter()
        self.groups = {}
        self.roles = set()
        self.dependencies = {tree.session_uid}
        visiting = set()
        wanted = {}

        def visit(port):
            node = port.node
            self.readers[port] += 1
            if node in visiting:
                raise ValueError(f"Cycle at {node.name}")
            if node.bl_idname == "MaterialDesignerGroup":
                wanted.setdefault(node, set()).add(port.name)
            if node in self.steps:
                return
            visiting.add(node)
            inputs = {}
            for socket in node.inputs:
                parent = connection(socket)
                if parent:
                    visit(parent)
                inputs[socket] = parent
            visiting.remove(node)
            self.steps[node] = inputs
            if getattr(node, 'op', '') == 'MESH_MAP':
                self.roles.add(node.p_Role)
            if getattr(node, 'image', None):
                self.dependencies.add(node.image.session_uid)

        for result in self.sinks.values():
            visit(result)
        for node, names in wanted.items():
            if not node.child:
                raise ValueError(f"Choose a graph in {node.name}")
            child = self.groups[node] = Plan(node.child, names, (*parents, tree))
            self.roles.update(child.roles)
            self.dependencies.update(child.dependencies)

    def run(self, ctx, overrides, stats):
        readers = self.readers.copy()
        buffers = {}

        def read(src):
            readers[src] -= 1
            return buffers[src] if readers[src] else buffers.pop(src)

        for node, ports in self.steps.items():
            data = {}
            for socket, src in ports.items():
                if src:
                    value = convert(read(src), src.kind, socket.kind)
                elif socket.has_default:
                    value = np.asarray(socket.default_value, np.float32).reshape(-1)
                    value = np.broadcast_to(value, (ctx.height, ctx.width, value.size))
                else:
                    value = None
                data[socket.name] = value
            try:
                if node in self.groups:
                    result = self.groups[node].run(ctx, {}, stats)
                else:
                    spec = OPERATIONS[node.op]
                    params = {name: getattr(node, 'p_' + name) for name in spec.params}
                    image = pixels(node.image) if node.op == 'IMAGE' and node.image else None
                    result = spec.fn(replace(ctx, image=image), data, params)
            except (ValueError, ArithmeticError, MemoryError) as error:
                raise ValueError(f"{node.name} · {error}") from error
            if stats is not None:
                stats[node.name] = stats.get(node.name, 0) + 1
            for port in node.outputs:
                if port not in readers:
                    continue
                value = result[port.name]
                if port.kind != 'MATERIAL':
                    shape = (ctx.height, ctx.width, COMPONENTS[port.kind])
                    if value.shape != shape or not np.isfinite(value).all():
                        raise ValueError(f"{node.name} returned invalid {port.name} data")
                buffers[port] = value
            del result, data
        return {name: read(port) for name, port in self.sinks.items()}


def pixels(image):
    w, h = image.size
    if not w or not h or image.channels != 4:
        raise ValueError(f"Load a readable RGBA image for {image.name}")
    result = np.empty((h, w, 4), np.float32)
    image.pixels.foreach_get(result.ravel())
    return result


def required_maps(tree):
    return Plan(tree).roles


def validate(tree):
    Plan(tree)
    return True


def evaluate(tree, width=256, height=256, *, outputs=None, overrides=None, seed=0, size=1., wrap=True,
             maps=None, source=None, budget=512 << 20, stats=None):
    if isinstance(outputs, str):
        outputs = (outputs,)
    ctx = Context(width, height, seed, size, wrap, maps or {}, source=source, budget=budget)
    return Plan(tree, outputs).run(ctx, overrides or {}, stats)


def snapshot(tree, job, width, height, **kwargs):
    """Use Material Paint request/result semantics with a graph ID as the independent owner."""
    from .material_stack_v2 import Result
    if tree.session_uid != job.material_id:
        return None
    if job.tile != 1001 or job.mip < 0 or job.quality not in {'FINAL', 'PREVIEW'} or (
            job.quality == 'FINAL' and job.mip):
        raise ValueError("Choose tile 1001 and full resolution for final output")
    width, height = max(1, width >> job.mip), max(1, height >> job.mip)
    x, y, x1, y1 = job.rect or (0, 0, width, height)
    if not (0 <= x < x1 <= width and 0 <= y < y1 <= height):
        raise ValueError("Invalid graph region")
    selected = None if job.channel == 'ALL' else (job.channel,)
    plan = Plan(tree, selected)
    fields = evaluate(tree, width, height, outputs=selected, **kwargs)
    channels = {}
    for name, field in fields.items():
        if isinstance(field, dict):
            raise ValueError("Unpack material bundles before requesting flat channels")
        region = field[y:y1, x:x1]
        alpha = region[..., 3:] if field.shape[-1] == 4 else np.ones((*region.shape[:2], 1), np.float32)
        values = region[..., :3] * alpha if field.shape[-1] == 4 else region.view()
        values.flags.writeable = alpha.flags.writeable = False
        channels[name] = values, alpha
    return Result(job, channels, (), tuple(sorted(plan.dependencies)))
