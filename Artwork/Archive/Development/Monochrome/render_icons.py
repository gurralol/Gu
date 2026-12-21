import bpy as b
from mathutils import Vector
from pathlib import Path
s=b.context.scene
out=Path(b.data.filepath).parent/'Icon'
out.mkdir(exist_ok=True)
theme=Path(b.data.filepath).stem
s.name=theme+' • G'
s.render.use_compositing=False
c=s.camera
g=s.objects['G • raspberry']
for o in s.objects:
 if o in (g,c,g.parent) or o.name.startswith(('Four pane','Flag','Strip')):continue
 o.hide_render=True
 if o.name in b.context.view_layer.objects: o.hide_set(True)
c.name="G • square"
bb=[g.matrix_world@Vector(v) for v in g.bound_box]
center=sum(bb,Vector())/8
c.location.x,c.location.y=center.x,center.y
c.data.ortho_scale=max(max(p[i] for p in bb)-min(p[i] for p in bb) for i in (0,1))*1.055
r=s.render
r.film_transparent=True
r.image_settings.file_format='PNG'
r.image_settings.color_mode='RGBA'
r.image_settings.color_depth='8'
r.resolution_percentage=100
r.use_border=False
r.use_persistent_data=True
b.ops.object.select_all(action='DESELECT')
g.select_set(True)
b.context.view_layer.objects.active=g
for n in [256,16,24,32,48,64,96,128,512,1024]:
 r.resolution_x=r.resolution_y=n
 r.filepath=f'//{theme}-G-{n}.png'
 s.cycles.samples=64 if n<=128 else 24
 if n==1024:
  b.context.preferences.filepaths.save_version=0
  b.ops.wm.save_as_mainfile(filepath=str(out/f'{theme}-G.blend'),compress=True,relative_remap=False)
 b.ops.render.render(write_still=True)
