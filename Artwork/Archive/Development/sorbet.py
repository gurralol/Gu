import bpy as b, math, sys, random
from math import *
from mathutils import Vector
from pathlib import Path
out=Path(__file__).parent
b.ops.wm.read_factory_settings(use_empty=True)
s=b.context.scene
s.name='Gu • Sorbet'
try:s.render.engine='CYCLES'
except TypeError:raise
s.cycles.samples=12
s.cycles.use_denoising=False
s.cycles.transparent_max_bounces=24
s.render.resolution_x=2048;s.render.resolution_y=1024
s.render.resolution_percentage=100
s.view_settings.view_transform='Standard'
s.render.image_settings.file_format='PNG'
s.render.filepath='//Sorbet.png'
s.world=b.data.worlds.new('Periwinkle')
s.world.color=(.14,.11,.31)
def coll(name):
 global group
 group=b.data.collections.new(name);s.collection.children.link(group)
def finish(o,name,mat=None):
 o.name=name
 for c in list(o.users_collection):c.objects.unlink(o)
 group.objects.link(o)
 if mat:
  o.data.materials.append(mat)
  for p in o.data.polygons:p.use_smooth=True
 return o
def mesh(name,verts,faces,m):
 d=b.data.meshes.new(name);d.from_pydata(verts,[],faces);d.update()
 return finish(b.data.objects.new(name,d),name,m)
def pos(x,y,z):return ((x-887)/100,(443.5-y)/100,z/100)
spheres={}
def sphere(name,x,y,z,rx,ry,rz,m,rot=0):
 if m and m.name in spheres:
  o=finish(b.data.objects.new(name,spheres[m.name]),name);o.location=pos(x,y,z)
 else:
  b.ops.mesh.primitive_uv_sphere_add(segments=96,ring_count=64,location=pos(x,y,z))
  o=finish(b.context.object,name,m)
  if m:spheres[m.name]=o.data
 o.scale=(rx/100,ry/100,rz/100);o.rotation_euler.z=rot
 return o
def color(h):
 if type(h)!=str:return h
 return tuple(((int(h[i:i+2],16)/255+.055)/1.055)**2.4 for i in (0,2,4))+(1,)
def put(sock,v):
 if isinstance(v,b.types.NodeSocket):tree.links.new(v,sock)
 else:sock.default_value=color(v)
def node(kind,*a,**kw):
 n=tree.nodes.new('ShaderNode'+kind)
 for k,v in kw.items():setattr(n,k,v)
 for i,v in enumerate(a):
  if v!=None:put(n.inputs[i],v)
 return n
def mat(name,c):
 global tree,output,N,Z,X,Y,P
 m=b.data.materials.new(name);m.use_nodes=True;m.diffuse_color=color(c);tree=m.node_tree;tree.nodes.clear()
 output=node('OutputMaterial')
 N=node('NewGeometry').outputs['Normal'];X,Y,Z=node('SeparateXYZ',N).outputs
 P=node('TexCoord').outputs['Generated']
 return m
def op(k,x,y):return node('Math',x,y,operation=k).outputs[0]
def add(x,y):return op('ADD',x,y)
def mul(x,y):return op('MULTIPLY',x,y)
def mix(a,c,f=1,k='MIX'):return node('MixRGB',f,a,c,blend_type=k).outputs[0]
def ramp(v,stops):
 n=node('ValToRGB',v);r=n.color_ramp;r.elements.remove(r.elements[-1]);r.interpolation='EASE'
 for j,(t,c) in enumerate(stops):
  e=r.elements.new(t) if j else r.elements[0];e.position=t;e.color=color(c)
 return n.outputs[0]
def emit(c,alpha=None):
 sh=node('Emission',c).outputs[0]
 if alpha!=None:sh=node('MixShader',alpha,node('BsdfTransparent').outputs[0],sh).outputs[0]
 put(output.inputs[0],sh)
 columns={}
 def arrange(n,x):
  if n.name in visited and visited[n.name]>=x:return
  visited[n.name]=x
  for i in n.inputs:
   for l in i.links:arrange(l.from_node,x+1)
 visited={};arrange(output,0)
 for n in list(tree.nodes):
  if n.name not in visited:tree.nodes.remove(n);continue
  i=visited[n.name];n.location=(500-i*315,columns.get(i,0));columns[i]=n.location.y-440
def noise(vec,scale):
 n=node('TexNoise',vec);n.inputs['Scale'].default_value=scale;n.inputs['Detail'].default_value=1.5
 return n.outputs[0]
def dot(n,d):return node('VectorMath',n,d,operation='DOT_PRODUCT').outputs['Value']
def jelly(name,palette,soap=False,wave=False):
 m=mat(name,palette[-1])
 a=noise(N,2.4)
 film=ramp(add(mul(a,.72),mul(Z,.37)),[(0,'709cff'),(.23,'9affee'),(.35,'ff8ade'),(.46,'bf9aff'),(.55,'5affdc'),(.63,'fff1ac'),(.74,'ff8adb'),(.84,'96bdff'),(1,'d386ff')])
 c=ramp(Z,list(zip([0,.21,.38,.54,.79,1],palette)))
 c=mix(c,film,ramp(Z,[(0,'ffffff'),(.26,'cacaca'),(.62,'393939'),(1,'141414')]) if not wave else .5)
 c=mix(c,film,ramp(Z,[(0,'aaaaaa'),(.24,'686868'),(.55,'191919'),(1,'181818')]),'ADD')
 c=mix(c,'cafffa' if name.startswith('01') else 'ffb1e2',mul(op('POWER',op('MAXIMUM',mul(Y,-1),0),2.3),.38),'ADD')
 band=add(Z,mul(a,.16))
 glint=ramp(band,[(0,'000000'),(.23,'352345'),(.31,'ffffff'),(.41,'0c041d'),(.56,'000000'),(.71,'131220'),(.92,'000000')])
 c=mix(c,glint,.66,'ADD')
 if not wave:
  depth=ramp(band,[(0,'141420'),(.27,'000000'),(.445,'a2a2a2'),(.58,'181818'),(.70,'000000')])
  c=mix(c,'41215d',mul(depth,.70))
  c=mix(c,film,mul(op('POWER',op('MAXIMUM',mul(Y,-1),0),3),.4),'ADD')
  if name.startswith('01'):
   c=mix(c,'63ffd7',mul(op('MAXIMUM',mul(Y,-1),0),.32),'ADD')
 c=mix(c,film,mul(op('POWER',add(1,mul(Z,-1)),1.6),.48))
 c=mix(c,'ffffff',op('POWER',add(1,mul(Z,-1)),14),'ADD')
 # Curved reflection cards
 for d,p,tint,f in [((-.31,.59,.75),95,'fffaff',1.25),((.64,.52,.57),100,'fff4ff',1.5),((-.85,-.31,.41),65,'ffd1fc',1.35),((.42,-.8,.46),190,'b4ffff',.52),((.03,.96,.28),46,'ffffff',1.55),((.92,.1,.36),130,'ffdfbb',.85)]:
  v=dot(N,Vector(d).normalized())
  g=op('POWER',op('MAXIMUM',v,0),p)
  c=mix(c,tint,mul(g,f),'ADD')
  if p==95:c=mix(c,(3,3,3,1),op('POWER',g,3),'ADD')
 if soap:
  alpha=ramp(Z,[(0,'ffffff'),(.32,'cccccc'),(.56,'878787'),(.79,'434343'),(1,'151515')])
  alpha=add(alpha,mul(op('POWER',op('MAXIMUM',dot(N,Vector((-.31,.59,.75)).normalized()),0),95),.92))
  emit(c,alpha)
 else:emit(c)
 return m
mint=jelly('01   Mint • liquid core',['ffeaff','eddbff','c1fffb','aeffdf','6cdeae','62b39e'])
pink=jelly('02   Strawberry • jelly',['ffddff','ffc5f1','ffade6','ff9ad8','f853a6','c33585'])
gold=jelly('03   Lemon drop',['fff893','ffad34','ffaf00','ffce04','ffe82a','ffd621'])
bubble=jelly('04   Soap • interference',['ffeaff','d3a5fd','b07bd6','9c77bd','a285e2','c999fa'],True)
pearl=jelly('05   Pearl • ribbon',['fffbff','ffe9ff','c0b9ff','c9a8ff','967bde','806ec1'],False,True)
ink=mat('Cocoa','391528');emit('341322')
coll('01  /  Mint lettering')
def tube(name,paths,m,z=0,voxel=.031):
 # tapered strokes with spherical ends
 objs=[]
 for path in paths:
  cv=b.data.curves.new(name,'CURVE');cv.dimensions='3D';cv.bevel_depth=1;cv.bevel_resolution=10;cv.resolution_u=16;cv.use_fill_caps=True
  sp=cv.splines.new('BEZIER');sp.bezier_points.add(len(path)-1)
  for pt,(x,y,r) in zip(sp.bezier_points,path):
   pt.co=pos(x,y,z);pt.radius=r/100;pt.handle_left_type=pt.handle_right_type='AUTO'
  o=finish(b.data.objects.new(name,cv),name);objs.append(o)
  for x,y,r in (path[0],path[-1]):objs.append(sphere(name,x,y,z,r,r,r,None))
 b.ops.object.select_all(action='DESELECT')
 for o in objs:o.select_set(True)
 b.context.view_layer.objects.active=objs[0]
 b.ops.object.convert(target='MESH')
 b.ops.object.join()
 o=b.context.object;o.data.remesh_voxel_size=voxel
 b.ops.object.voxel_remesh()
 mod=o.modifiers.new('Inflate • polish','SMOOTH');mod.factor=1;mod.iterations=65
 b.ops.object.modifier_apply(modifier=mod.name)
 b.ops.object.origin_set(type='ORIGIN_GEOMETRY')
 o.modifiers.new('Silk','SUBSURF').render_levels=1
 return finish(o,name,m)
G=tube('G • mint', [[(420,388,56),(350,363,69),(252,393,78),(175,470,89),(168,548,86),(211,620,74),(313,655,61),(410,631,61),(448,570,62),(437,534,54),(345,530,47)]],mint)
u=tube('u • mint',[[(566,480,68),(543,610,59),(567,646,55),(642,646,46),(718,564,49)],[(754,475,71),(731,555,68),(724,630,65)]],mint,-24)
coll('02  /  Smiley daisy')
for i in range(5):
 a=pi*.5-i*2*pi/5-.085
 sphere('Petal %02d'%(i+1),526+94*cos(a),226-94*sin(a),-145,79,69,55,pink,a)
sphere('Lemon • face',526,226,-79,60,59,46,gold)
for x in [510,542]:sphere('Eye',x,208,-35,6.1,12,4,ink,-.09)
def line(name,coords,r):
 cv=b.data.curves.new(name,'CURVE');cv.dimensions='3D';cv.bevel_depth=r/100;cv.bevel_resolution=5;cv.resolution_u=16
 sp=cv.splines.new('BEZIER');sp.bezier_points.add(len(coords)-1)
 for pt,(x,y) in zip(sp.bezier_points,coords):
  pt.co=pos(x,y,-79+46*sqrt(1-((x-526)/60)**2-((y-226)/59)**2)+1)
  pt.handle_left_type=pt.handle_right_type='AUTO'
 o=finish(b.data.objects.new(name,cv),name);o.data.materials.append(ink)
line('Smile',[(492,226),(502,244),(522,253),(543,249),(557,232)],2.3)
line('Dimple',[(487,229),(495,224)],2.2);line('Dimple',[(554,230),(562,236)],2.2)
coll('03  /  Drifting bubbles')
def star(x,y,z,r,angle):
 verts=[];faces=[]
 for h,k in [(-.39,.12),(-.32,.68),(-.18,.99),(0,1.08),(.18,.99),(.32,.68),(.39,.12)]:
  for i in range(10):
   a=angle+i*pi/5;R=k*r*(1.27 if i%2==0 else .48)
   verts.append((R*cos(a)/100,R*sin(a)/100,r*h/100))
 for j in range(6):
  for i in range(10):
   p=j*10+i;q=j*10+(i+1)%10;faces.append((p,q,q+10,p+10))
 faces.extend([tuple(reversed(range(10))),tuple(range(60,70))])
 o=mesh('Strawberry star',verts,faces,pink);o.location=pos(x,y,z)
 sub=o.modifiers.new('Puff','SUBSURF');sub.levels=3;sub.render_levels=3
def orb(x,y,r,z=50,st=0):
 sphere('Star capsule' if st else 'Soap bubble',x,y,z,r,r,r,bubble)
 if st:star(x,y,z,r*.62,st)
for vals in [(-76,-69,317,-410),(64,355,18),(312,227,14),(785,158,15),(798,282,69,25,1.74),(36,568,12),(463,766,43,80,1.86),(830,676,16),(946,595,64),(1503,395,61),(1642,545,19),(53,766,76,-200),(1315,170,28),(1680,166,135,-100,1.29),(1195,402,96,-110,1.48),(1414,632,40),(1798,675,106),(1053,208,38),(1204,697,12),(1560,48,13)]:orb(*vals)
coll('04  /  Silk tide')
for j in range(2):
 verts=[];faces=[]
 for i in range(251):
  x=-540+i*11
  for k in range(51):
   t=k/50
   y=810+43*sin(.0063*x-.95+j*2+t*.9)+j*180+280*t*t+24*sin(x*.008+2*t)
   z=140+j*120+88*sin(t*4+.4)+24*cos(x*.011+5*t)
   verts.append(pos(x,y,z))
   if i*k:
    n=len(verts)-1;faces.append((n-52,n-51,n,n-1))
 mesh('North light • %d'%j,verts,faces,pearl)
coll('05  /  Sky')
sky=mat('Periwinkle • aurora','8682db')
px,py,_=node('SeparateXYZ',P).outputs
f=add(add(mul(px,.72),mul(py,-.47)),add(.23,mul(noise(P,5),.30)))
emit(ramp(f,[(0,'383969'),(.28,'575597'),(.46,'7d75c4'),(.65,'b79aee'),(.82,'ddafff'),(1,'9aa2f0')]))
mesh('Sky • gradient',[pos(x,y,-1100) for x,y in [(-520,1100),(2150,1100),(2150,-200),(-520,-200)]],[(0,1,2,3)],sky)
haze=mat('Out of focus • glow','f4baff')
emit(mix('ffb1ed','92ffff',node('ObjectInfo').outputs['Random']),mul(op('POWER',op('MAXIMUM',Z,0),6),.20))
random.seed(11)
for i in range(50):
 r=random.uniform(6,43);sphere('Glow',random.uniform(-190,1900),random.uniform(0,875),-850,r,r,r,haze)
coll('06  /  Framing')
def camera(name,x,y,width):
 b.ops.object.camera_add(location=pos(x,y,2700));o=finish(b.context.object,name)
 o.data.type='ORTHO';o.data.ortho_scale=width/100;o.data.passepartout_alpha=1;return o
original=camera('02 • Splash | room for portrait',887,443.5,1774)
hero=camera('01 • Wordmark',463,443.5,1774)
s.camera=hero
coll("03b  /  Left bubbles")
for vals in [(-235,391,100,10,1.32),(-141,589,48),(-125,289,14),(-407,740,117),(-379,158,15),(-211,681,14),(-86,406,11),(-351,511,23)]:orb(*vals)
def parent(name,items,origin):
 o=finish(b.data.objects.new(name,None),name);o.location=origin;o.empty_display_size=.22
 b.context.view_layer.update()
 for obj in items:
  obj.parent=o;obj.matrix_parent_inverse=o.matrix_world.inverted()
group=b.data.collections['02  /  Smiley daisy']
parent('Daisy • move',list(group.objects),pos(526,226,-100))
group=b.data.collections['01  /  Mint lettering']
parent('Wordmark • move',[G,u],pos(450,510,0))
for group in [b.data.collections['03  /  Drifting bubbles'],b.data.collections['03b  /  Left bubbles']]:
 for o in group.objects:
  if o.name.startswith('Strawberry star'):
   obj=next(a for a in group.objects if a.name.startswith('Star capsule') and (a.location-o.location).length<.001)
   o.parent=obj;o.matrix_parent_inverse=obj.matrix_world.inverted()
s.cycles.use_adaptive_sampling=False
for a in b.context.screen.areas:
 if a.type=='VIEW_3D':
  v=a.spaces.active;v.region_3d.view_perspective='CAMERA';v.overlay.show_overlays=False;v.shading.color_type='MATERIAL'
b.ops.object.select_all(action='DESELECT')
if 'final' in sys.argv:
 s.cycles.samples=24
 b.ops.wm.save_as_mainfile(filepath=str(out/'Gu Sorbet.blend'),compress=True)
else:s.render.resolution_percentage=43
for cam,file in [(hero,'Sorbet'),(original,'Splash')][:2 if 'final' in sys.argv else 1]:
 s.camera=cam;s.render.filepath=str(out/(file+'.png'));b.ops.render.render(write_still=True)
