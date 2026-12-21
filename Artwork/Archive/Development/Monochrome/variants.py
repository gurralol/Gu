"""Run from Blender in background with Aligned/Gu-Midnight.blend, -- final or -- proof."""
import bpy as b, sys
from pathlib import Path
out=Path(__file__).parent
s=b.context.scene
assert b.app.background and 'Midnight' in s.name
args=sys.argv[sys.argv.index('--')+1:]
proof='proof' in args
# Neutral transfer curves. Values in display space, interpolated in scene linear.
def gray(n):
 v=n/255
 x=v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
 return (x,x,x,1.)
tones={
# fabric, lacquer, glass, trails, specular level
'OLED':([0]*6,[1,5,14,31,76,151,248,255],[0,0,3,28,102,255],[18,72,132,230],.58),
'Darker':([6,10,14,22,41,73],[10,25,48,81,138,197,252,255],[0,4,19,64,151,255],[44,102,154,255],.88),
'Dark':([26,36,49,66,100,140],[41,76,115,159,204,238,255,255],[0,14,39,99,188,255],[70,136,208,255],1.),
'Gray':([80,101,122,145,174,197],[73,127,171,209,238,250,255,255],[0,10,44,109,187,255],[145,202,234,255],.91),
'Light-Gray':([160,175,190,207,232,248],[15,33,57,99,161,201,245,255],[0,5,20,78,158,255],[33,89,164,255],.84),
'Bright':([222,232,240,247,253,255],[2,7,18,42,99,161,233,255],[0,2,11,45,138,255],[47,108,167,255],.64)}
controls=[]
for m in b.data.materials:
 if not m.node_tree:continue
 tree=m.node_tree
 for n in list(tree.nodes):
  if n.type not in {'EMISSION','BSDF_TRANSPARENT','BSDF_ANISOTROPIC','BSDF_GLOSSY'}:continue
  sock=n.inputs[0]
  if not sock.is_linked:
   v=sock.default_value
   l=.2126*v[0]+.7152*v[1]+.0722*v[2]
   sock.default_value=(l,l,l,1)
   continue
  source=sock.links[0].from_socket
  bw=tree.nodes.new('ShaderNodeRGBToBW')
  bw.location=(n.location.x-530,n.location.y+280)
  tree.links.new(source,bw.inputs[0])
  node=tree.nodes.new('ShaderNodeValToRGB')
  node.location=(n.location.x-340,n.location.y+285)
  node.label='Neutral finish'
  tree.links.new(bw.outputs[0],node.inputs[0])
  tree.links.new(node.outputs[0],sock)
  if n.type!='EMISSION':
   kind=5 if n.type=='BSDF_TRANSPARENT' else 4
   xs=[0,1]
  else:
   kind=next((k for k,p in enumerate(('Aubergine','01 • Cassis','Iris','Lilac')) if m.name.startswith(p)),6)
   xs={0:[0,.016,.029,.052,.109,.24],1:[0,.068,.123,.192,.30,.48,.76,1],2:[0,.017,.05,.142,.34,1],3:[0,.18,.42,1],6:[0,.085,.20,.43,.70,1]}[kind]
  ramp=node.color_ramp
  ramp.elements[1].position=xs[-1]
  for x in xs[1:-1]:ramp.elements.new(x)
  controls.append((m,kind,ramp))
print([(m.name,k) for m,k,_ in controls])
s.world.color=(0,0,0)
r=s.render
r.dither_intensity=0
r.image_settings.color_mode='RGB'
r.use_persistent_data=True
b.context.preferences.filepaths.save_version=0
for name,t in tones.items():
 if len(args)>1 and name not in args[1:]: continue
 s.name='Gu • '+name
 s['Artwork']=s.name
 for m,k,ramp in controls:
  if k==4: cols=[gray(0),(t[4],)*3+(1,)]
  elif k==5:cols=[gray(0),gray(255)]
  else:
   values=t[k] if k<4 else [4,27,83,166,224,255]
   cols=list(map(gray,values))
   m.diffuse_color=cols[len(cols)//2]
  for e,v in zip(ramp.elements,cols):e.color=v
 r.use_compositing=name in ('Darker','Dark','Gray')
 r.resolution_x,r.resolution_y=(800,400) if proof else (3548,1774)
 s.cycles.samples=3 if proof else 10
 r.filepath='/tmp/mono-'+name+'.png' if proof else '//Gu-'+name+'.png'
 if not proof:b.ops.wm.save_as_mainfile(filepath=str(out/('Gu-'+name+'.blend')),compress=True,relative_remap=False)
 b.ops.render.render(write_still=True)
