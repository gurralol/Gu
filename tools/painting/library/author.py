# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline author kit. Run in factory Blender with -- example, revise or validate."""
import argparse
import json
from pathlib import Path
import sys

import bpy
from bl_operators import material_designer as md, material_pack as pack, material_publish as library


def example():
    tree = md.new("Glacial Enamel")
    tree.size = .22
    texture = md.add(tree, 'FRACTAL', x=-430, y=250, Scale=7, Persistence=.55)
    color = md.add(tree, 'COMBINE', x=-180, y=250, R=.063, G=.19)
    md.link(tree, texture, 'Height', color, 'B')
    md.output(tree, color, 'Color', 'color', x=100, y=250)
    md.output(tree, texture, 'Height', 'height', x=100, y=70)
    roughness = md.add(tree, 'CONSTANT', x=-180, y=-130, Value=.35)
    md.output(tree, roughness, 'Value', 'roughness', x=100, y=-130)
    spacing = md.expose(texture, 'Scale', name='Grain', minimum=2, maximum=22,
                        group='Surface', description='Periods across the tile')
    polish = md.expose(roughness, 'Value', name='Roughness', minimum=.12, maximum=.85,
                       group='Finish', description='Higher values soften specular reflections')
    return tree, {'Frost': {spacing.uid: 18, polish.uid: .68}, 'Glaze': {spacing.uid: 4, polish.uid: .19}}


def changes(tree, assignments):
    result = {}
    for value in assignments:
        key, sep, raw = value.partition('=')
        matches = [p for p in md.parameters(tree) if key in {p.name, p.uid}]
        if len(matches) != 1 or not sep:
            raise ValueError(f"{key}: use a unique control name or ID followed by =value")
        control = matches[0]
        if control.uid in result:
            raise ValueError(f"{key}: set a control only once")
        result[control.uid] = raw if control.kind == 'ENUM' else float(raw)
    return result


def author(args):
    if args.action == 'example':
        tree, presets = example()
        settings = dict(version=1, title=tree.name, uid='enamel', presets=presets,
                        tags=('enamel', 'glaze'), record='tools/painting/library/author.py')
    else:
        source = pack.validate_pack(args.source, inspect=True)
        if len(source['items']) != 1 or source['items'][0]['type'] != 'NODETREE':
            raise ValueError("Choose a single-graph library revision to migrate")
        item, = source['items']
        tree = library.load(args.source, item['id'])
        settings = {key: item[key] for key in ('kind', 'catalog', 'title', 'tags', 'style')}
        settings.update(uid=item['id'], version=item['version']+1,
                        **{key: item['source'][key] for key in ('author', 'license', 'record')})
    for key in ('title', 'author', 'license', 'record', 'catalog', 'description'):
        if (value := getattr(args, key)) is not None:
            settings[key] = value
    if args.tags is not None:
        settings['tags'] = [v.strip() for v in args.tags.split(',')]
    settings['controls'] = changes(tree, args.set)
    report = library.validate(tree, **settings)
    print(json.dumps(report, indent=2))
    if report['errors']:
        raise ValueError("Resolve the validation errors before publishing")
    library.publish(args.destination, tree, **settings)
    print("Created local revision", args.destination)


def validate(root):
    report = pack.validate_pack(root, app_version=bpy.app.version, inspect=True)
    results = {}
    for item in report['items']:
        if item['type'] == 'NODETREE':
            graph = library.load(root, item['id'])
            if sorted(md.required_maps(graph)) != item['required_maps'] or list(md.outputs(graph)) != item['outputs']:
                raise ValueError("Graph roles differ from the manifest for " + item['id'])
            results[item['id']] = library.graphs.check_controls(graph)
    result = dict(valid=True, pack=report['id'], counts=report['counts'], graph_checks=results)
    print(json.dumps(result, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    for action in ('example', 'revise', 'validate'):
        p = commands.add_parser(action)
        if action != 'example':
            p.add_argument('source', type=Path)
        if action != 'validate':
            p.add_argument('destination', type=Path)
            for key in ('title', 'author', 'license', 'record', 'catalog', 'tags', 'description'):
                p.add_argument('--'+key)
            p.add_argument('--set', action='append', default=[], metavar='NAME=VALUE')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    if args.action == 'validate':
        validate(args.source)
    else:
        author(args)


if __name__ == '__main__':
    main()
