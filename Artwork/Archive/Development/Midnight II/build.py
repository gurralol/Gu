"""Gu Midnight II • build on a background copy of the original Gu Midnight.blend, Blender 5.3."""
import bpy as b, sys, random, numpy as np
from pathlib import Path
from math import *
from mathutils import Vector
out=Path(__file__).parent
options=sys.argv[sys.argv.index('--')+1:]
s=b.context.scene
assert b.app.background and s.name=='Gu • Midnight'
s.name='Gu • Midnight II'
g,u,root,hero,splash=[s.objects[n] for n in ('G • raspberry','u • raspberry','Wordmark • move','01 • Wordmark','02 • Splash | room for portrait')]
for o in list(s.objects):
 if o not in (g,u,root,hero,splash): b.data.objects.remove(o,do_unlink=True)
for old in list(b.data.collections):
 if not old.all_objects: b.data.collections.remove(old)
for o in (g,u):o.data.materials.clear()
s.world=b.data.worlds.new('Midnight • unlit surround')
s.world.color=(0,0,0)
s.render.filepath='//Gu Midnight II.png'
s.render.resolution_x=3548;s.render.resolution_y=1774
s.render.resolution_percentage=100
s.cycles.samples=12;s.cycles.preview_samples=6
s.cycles.max_bounces=2;s.cycles.glossy_bounces=1;s.cycles.transparent_max_bounces=20
s.cycles.use_denoising=False;s.cycles.use_adaptive_sampling=False
s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGB'
s.render.image_settings.color_depth='8';s.render.dither_intensity=1.1
s.render.film_transparent=False;s.camera=splash
s.render.use_compositing=True
s.view_settings.view_transform='Standard'
s.view_settings.exposure=0
s.view_settings.gamma=1
root.location.y+=.154;root.scale.x=.971;root.scale.y=.996
splash.name='02 • Midnight splash';hero.name='01 • Centered title'
hero.location.y=0.;hero.data.ortho_scale=17.74
splash.data.passepartout_alpha=1
def coll(name):
 global group
 group=b.data.collections.new(name);s.collection.children.link(group)
 return group
def attach(o,name,m=None,shine=False):
 o.name=name
 for c in list(o.users_collection):c.objects.unlink(o)
 group.objects.link(o)
 if m:
  o.data.materials.append(m)
  if o.type=='MESH':o.data.polygons.foreach_set('use_smooth',np.ones(len(o.data.polygons),dtype=bool))
 o.visible_glossy=shine;o.visible_shadow=False
 return o
def mesh(name,v,f,m,shine=False):
 d=b.data.meshes.new(name);d.from_pydata(v,[],f);d.update()
 return attach(b.data.objects.new(name,d),name,m,shine)
def pos(x,y,z=0):return ((x-887)*.01,(443.5-y)*.01,z*.01)
bases={}
def ball(name,x,y,z,r,m,stretch=1):
 if m in bases:
  o=attach(b.data.objects.new(name,bases[m]),name)
 else:
  b.ops.mesh.primitive_uv_sphere_add(segments=128,ring_count=80)
  o=attach(b.context.object,name,m);bases[m]=o.data
 o.location=pos(x,y,z);o.scale=(r*.01,r*.01*stretch,r*.01)
 return o
def color(h):
 if type(h)!=str:return h
 return tuple(((int(h[i:i+2],16)/255+.055)/1.055)**2.4 for i in (0,2,4))+(1,)
def put(sock,v):
 if isinstance(v,b.types.NodeSocket):tree.links.new(v,sock)
 else:sock.default_value=color(v)
def node(kind,*args,**kw):
 n=tree.nodes.new('ShaderNode'+kind)
 for k,v in kw.items():setattr(n,k,v)
 for i,v in enumerate(args):
  if v is not None:put(n.inputs[i],v)
 return n
def mat(name,c):
 global tree,output,N,X,Y,Z,P,geo
 m=b.data.materials.new(name);m.diffuse_color=color(c);tree=m.node_tree;tree.nodes.clear()
 output=node('OutputMaterial')
 geo=node('NewGeometry');N=geo.outputs['Normal']
 X,Y,Z=node('SeparateXYZ',N).outputs
 P=node('TexCoord').outputs['Generated']
 return m
def op(k,x,y=None):return node('Math',x,y,operation=k).outputs[0]
def add(x,*ys):
 for y in ys:x=op('ADD',x,y)
 return x
def mul(x,*ys):
 for y in ys:x=op('MULTIPLY',x,y)
 return x
def sub(x,y):return op('SUBTRACT',x,y)
def inv(x):return sub(1,x)
def ab(x):return op('ABSOLUTE',x)
def sq(x):return mul(x,x)
def pw(x,q):return op('POWER',op('MAXIMUM',x,0),q)
def smooth(v,x0,x1):return node('MapRange',v,x0,x1,0.,1.,interpolation_type='SMOOTHSTEP').outputs[0]
def expn(x):return op('EXPONENT',mul(x,-1))
def gauss(x,c,w):return expn(sq(mul(sub(x,c),1/w)))
def mix(a,c,f=1,k='MIX'):return node('MixRGB',f,a,c,blend_type=k).outputs[0]
def light(c,k,h):return mix(c,h,k,'ADD')
def scale(c,k):return mix('000000',c,k)
def ramp(v,stops,label='',mode='EASE'):
 n=node('ValToRGB',v,label=label);r=n.color_ramp;r.elements.remove(r.elements[-1]);r.interpolation=mode
 for j,(t,c) in enumerate(stops):
  e=r.elements.new(t) if j else r.elements[0];e.position=t;e.color=color(c)
 return n.outputs[0]
def noise(vec,scale,detail=2):
 n=node('TexNoise',vec);n.inputs['Scale'].default_value=scale;n.inputs['Detail'].default_value=detail
 return n.outputs[0]
def dot(n,d):return node('VectorMath',n,d,operation='DOT_PRODUCT').outputs['Value']
def spot(x,y,z,p):return pw(dot(N,Vector((x,y,z)).normalized()),p)
def vec(x,y,z):return node('CombineXYZ',x,y,z).outputs[0]
def attr(name):
 return node('Attribute',attribute_name=name,label=name).outputs['Fac']
def emit(c,trans=None,gloss=None,back=False):
 sh=node('Emission',c).outputs[0]
 if trans is not None:sh=node('AddShader',node('BsdfTransparent',trans).outputs[0],sh).outputs[0]
 if gloss is not None:sh=node('AddShader',sh,node('BsdfAnisotropic',gloss,0.).outputs[0]).outputs[0]
 if back:sh=node('MixShader',geo.outputs['Backfacing'],sh,node('BsdfTransparent').outputs[0]).outputs[0]
 put(output.inputs[0],sh)
 columns={};visited={}
 def arrange(n,x):
  if visited.get(n.name,-1)>=x:return
  visited[n.name]=x
  for i in n.inputs:
   for l in i.links:arrange(l.from_node,x+1)
 arrange(output,0)
 for n in list(tree.nodes):
  if n.name not in visited:tree.nodes.remove(n);continue
  i=visited[n.name];n.location=(500-i*300,columns.get(i,0));columns[i]=n.location.y-430
def oval(x,y,cx,cy,a,h,angle=0,bow=0):
 t=radians(angle);dx=sub(x,cx);dy=sub(y,cy)
 xx=mul(add(mul(dx,cos(t)),mul(dy,sin(t))),1/a)
 yy=mul(add(mul(dx,-sin(t)),mul(dy,cos(t)),mul(sq(xx),-bow)),1/h)
 return add(sq(xx),sq(yy))
def board():
 x,y,_=node('SeparateXYZ',geo.outputs['Position']).outputs
 return add(mul(x,100),887),add(mul(y,-100),443.5)
def panel(name,x,y,z,w,h,m):
 return mesh(name,[pos(x+i*w*.5,y+j*h*.5,z) for i,j in [(-1,1),(1,1),(1,-1),(-1,-1)]],[(0,1,2,3)],m)

# Chiffon cyclorama • fine folds inside broad spill patterns
coll('06   /   Violet silk')
sky=mat('Aubergine • folded light','27222f')
x,y=board()
a=add(mul(x,.00095),mul(y,.00155))
velvet=noise(vec(mul(x,.00055),a,.32),2.3)
c=ramp(velvet,[(.12,'17151e'),(.37,'221e29'),(.56,'28232f'),(.87,'3c2d45')],'Charcoal velvet')
flow=add(y,mul(sub(noise(vec(mul(x,.0035),mul(y,.006),.28),1,1.35),.5),66))
def fold(c,cx,cy,angle,w,h,bow,intensity):
 q=oval(x,flow,cx,cy,w,h,angle,bow)
 c=light(c,expn(mul(q,.17)),scale('714e99',intensity*.28))
 c=light(c,expn(q),scale('a269ce',intensity*.28))
 q2=oval(x,flow,cx,cy-7,w*.8,h*.25,angle,bow*.66)
 return light(c,expn(q2),scale('ca89f4',intensity*.19))
for args in [(31,6,-36,101,28,-5,.56),(680,9,-30,105,19,-7,.41),(70,693,22,157,22,-3,.72),
 (508,810,-24,208,38,12,.30),(671,702,-29,115,22,4,.32),(1062,633,-24,250,27,12,.49),
 (1666,447,-32,241,24,-8,.6),(1475,782,-22,235,44,-7,.31),(1308,80,-24,300,38,5,.095),
 (982,276,-30,189,25,7,.06),(355,836,-12,136,18,14,.32),(733,871,-67,82,27,6,.29),(1610,435,-31,160,63,46,.13),(150,700,25,100,11,1,.16),(912,626,-21,156,15,12,.19),(849,722,-14,92,42,-18,.13),(1163,151,-37,189,17,40,.11),(1320,185,-37,322,67,86,.07),(1401,474,-24,172,26,34,.083),(-168,501,24,201,36,13,.29)]:
 c=fold(c,*args)
c=light(c,expn(oval(x,y,476,518,560,326,-13)),'251932')
emit(c)
panel('Silk sweep',840,430,-1400,3000,1500,sky)

# Studio • physically reflected rectangular panels. Camera rays pass through.
coll('05   /   Reflection studio')
def reflector(name,ang,width,height,rot,tint,cross=False):
 d=Vector(ang).normalized()
 across=Vector((0,0,1)).cross(d).normalized();up=across.cross(d).normalized()
 U=cos(rot)*across+sin(rot)*up;V=-sin(rot)*across+cos(rot)*up
 m=mat(name,tint if type(tint)==str else 'fffaff')
 emit(tint)
 for w,h in ([(-1,-1),(-1,1),(1,1),(1,-1)] if cross else [(0,0)]):
  center=d*64+Vector((-3,0,0))+(w*U*width+h*V*height)*.267
  size=.221 if cross else .5
  card=mesh(name,[tuple(center+(U*i*width+V*j*height)*size) for i,j in ((-1,-1),(-1,1),(1,1),(1,-1))],[(0,1,2,3)],m,True)
  card.visible_camera=False;card.visible_diffuse=False;card.visible_transmission=False
  card.display_type='WIRE';card.hide_select=True
def reflection(nx,ny):
 nz=sqrt(1-nx*nx-ny*ny);return (2*nx*nz,2*ny*nz,2*nz*nz-1)
reflector('Four pane • lilac',reflection(.345,.70),21,15,.53,(.94,.37,.76,1),True)
reflector('Flag • left',reflection(-.585,.155),23,18,-1.47,(.18,.076,.125,1),True)
reflector('Strip • overhead',reflection(-.13,.91),29,1.9,-.08,(1.8,.74,1.32,1))
reflector('Strip • return',reflection(.855,.31),18,2.1,-.22,(.45,.31,1.24,1))
reflector('Strip • rose',reflection(.748,-.52),16,1.3,-.24,(1.3,.29,.45,1))
# Thin film • each highlight wraps around the normal of the curved surface
coll('03   /   Interference glass')
film=mat('Iris • blown glass','9d65bc')
rad=pw(add(sq(X),sq(Y)),.5)
r=add(rad,mul(sub(noise(N,2),.5),.009))
c=ramp(r,[(0,'36213e'),(.48,'442951'),(.65,'523964'),(.81,'663b82'),(.882,'b856a0'),
         (.912,'63296e'),(.938,'a953a1'),(.96,'d573bb'),(.977,'a9579f'),(.993,'f6a6e2'),(1,'ffe8fa')],'Soap • rim')
hue=ramp(noise(N,2.4),[(.11,'ff7088'),(.28,'ff4180'),(.39,'a957f3'),(.48,'5047ff'),(.59,'ff52c2'),(.7,'ffc261'),(.86,'9243ff')],'Thin film')
c=mix(c,hue,mul(.27,gauss(r,.86,.14)))
c=light(c,mul(.51,gauss(r,.92,.032)),hue)
c=light(c,mul(.46,gauss(r,.981,.013)),hue)
c=light(c,spot(.1,-.77,.61,6),'4c446a')
def lobe(c,x,y,w,h,ang,bow,tint,k,halo):
 q=oval(X,Y,x,y,w,h,-ang,bow)
 c=light(c,expn(mul(q,.24)),scale(halo,.32))
 c=light(c,expn(mul(q,1.32)),scale(tint,k*.76))
 return c
for args in [
 (-.412,.636,.205,.048,-32,-.022,(3.7,2.6,1.66,1),1.,'f69251'),
 (.647,-.502,.166,.036,-49,.017,(3.4,1.65,.5,1),1.,'ff854a'),
 (-.628,-.459,.107,.026,52,.015,(2.,1.16,.41,1),.98,'ce485c'),
 (.16,.866,.219,.023,7,-.024,(.28,.78,2.,1),1.,'3958e4'),
 (.727,.295,.145,.029,68,-.017,(.35,.96,2.6,1),1.,'4249e3'),
 (-.292,-.764,.16,.031,27,.014,(.27,.64,2.,1),.97,'4175c0'),
 (-.252,-.86,.254,.03,15,.04,(2.,1.1,.38,1),1.,'d85185'),
 (.383,-.725,.147,.022,-27,.012,(.82,.26,1.35,1),.9,'8432ae'),
 (-.87,.21,.172,.022,-71,.016,(2.25,.25,1.29,1),1.,'d92ab3'),
 (.57,.737,.15,.014,32,-.006,(1.9,.45,.14,1),.87,'b33b45'),
 (-.61,.723,.39,.027,-42,-.082,(2.8,2.26,2.62,1),1.,'d74eb4')]:
 c=lobe(c,*args)
c=light(c,mul(gauss(r,.963,.017),pw(add(mul(X,-.59),mul(Y,.81)),5)),(4.5,2.2,3.8,1))
c=light(c,mul(gauss(r,.964,.014),pw(add(mul(X,.76),mul(Y,-.66)),5)),(2.4,.74,1.2,1))
# Clear center, individual attenuation through the shell
t=scale('efe6ff',mul(inv(smooth(r,.46,.91)),.67))
# Projection of the window in a spherical reflector, including pane dividers
rv=vec(mul(2,Z,X),mul(2,Z,Y),sub(mul(2,sq(Z)),1))
def window(aim,angle):
 d=Vector(aim).normalized();a=Vector((0,0,1)).cross(d).normalized();bb=a.cross(d).normalized()
 ax=add(0,dot(rv,cos(angle)*a+sin(angle)*bb))
 ay=dot(rv,-sin(angle)*a+cos(angle)*bb)
 ax=ab(ax);ay=ab(ay)
 return mul(inv(smooth(ax,.152,.176)),smooth(ax,.006,.02),inv(smooth(ay,.110,.128)),smooth(ay,.006,.02),smooth(dot(rv,d),.8,.9))
c=light(c,window(reflection(.344,.70),.80),'ffbdff')
c=light(c,window(reflection(-.565,.268),-1.11),'452050')
c=light(c,mul(gauss(r,.967,.012),smooth(noise(N,4),.37,.56)),'ffafdd')
c=light(c,gauss(r,.995,.012),'ffb2da')
c=light(c,inv(smooth(oval(X,Y,-.412,.636,.202,.038,32,-.022),.42,1.24)),(2.2,1.56,1.12,1))
c=light(c,inv(smooth(oval(X,Y,.647,-.502,.158,.024,49,.017),.33,1.12)),(2.1,1.2,.65,1))
c=light(c,gauss(r,.841,.024),scale(hue,.24))
c=scale(c,.54)
emit(c,t,None,True)
big=ball('01 • Floating lens',510,202,-112,111,film,.946)
for i,(x,y,sz) in enumerate([(126,150,39),(672,818,25.6),(1742,548,57),(-7,932,236),(1262,218,58),(1452,704,35),(1100,473,16),(-228,370,76),(-74,148,13)]):
 o=ball('Satellite %02d'%(i+1),x,y,-133-7*i,sz,film,.96 if i!=3 else 1)

# Rose anodized gold
coll('04   /   Orbit')
gold=mat('Apricot • gold leaf','ffc375')
c=ramp(Y,[(0,'b7652e'),(.15,'a35320'),(.31,'df8842'),(.63,'fdba63'),(.93,'f8bc79'),(1,'fff8da')])
c=mix(c,'88331a',mul(.31,gauss(add(Y,mul(X,-.12),mul(Z,.25),-.19),-.18,.29)))
c=light(c,gauss(Y,-.65,.18),'f5a46d')
c=light(c,gauss(Z,.30,.15),'f19973')
c=light(c,pw(inv(Z),7),'fff9ee')
for d,p,k in [((-.3,.53,.78),42,(3,2.5,2.1,1)),((.78,.11,.58),93,(4.1,1.5,.9,1)),((.25,-.68,.64),110,(1.6,.64,.23,1)),((-.78,-.31,.44),33,(2.,1.2,.53,1))]:
 c=light(c,spot(*d,p),k)
c=light(c,spot(.53,-.42,.65,36),'d67f33')
c=light(c,spot(-.6,.15,.74,83),'ffd38a')
emit(scale(c,.78),gloss='a46031')
orbit=mat('Lilac • tapered trails','b779de')
x,y=board()
c=mix('653e78','c488e5',smooth(noise(vec(mul(x,.005),mul(y,.005),.8),1.2),.22,.69))
for xx,yy,w,h,ang in [(233,234,50,12,-26),(736,98,45,13,0),(888,136,28,12,24),(906,474,38,12,-57),(402,802,38,14,-10),(607,745,47,18,-16),(1138,578,60,14,-21),(1486,479,42,18,-19)]:
 q=oval(x,y,xx,yy,w,h,ang)
 c=light(c,expn(mul(q,.45)),'8c4cab')
 c=light(c,expn(mul(q,1.6)),(3.3,1.42,3.85,1))
emit(scale(c,.86))
def arc(name,points,width):
 cv=b.data.curves.new(name,'CURVE');cv.dimensions='3D';cv.bevel_depth=width/100;cv.bevel_resolution=5;cv.resolution_u=56
 sp=cv.splines.new('BEZIER');sp.bezier_points.add(len(points)-1)
 for pt,(x,y,r) in zip(sp.bezier_points,points):
  pt.co=pos(x,y,-515);pt.radius=r;pt.handle_left_type=pt.handle_right_type='AUTO'
 o=attach(b.data.objects.new(name,cv),name);o.data.materials.append(orbit)
arc('Halo • west',[(207,517,.2),(54,525,.55),(12,464,1.35),(47,372,1.29),(126,291,1.12),(233,234,1),(352,176,.74),(399,159,.6),(491,130,0)],1.26)
arc('Halo • east',[(524,128,0),(610,111,.65),(760,97,1),(896,141,1.05),(956,266,.66),(936,405,1.06),(906,474,1.29),(810,583,.8),(675,664,.1)],1.17)
arc('Ecliptic',[(68,838,.0),(191,825,.76),(402,802,.96),(607,745,1),(805,692,.83),(1140,578,.84),(1486,479,.85),(1889,318,0)],1.04)
for i,(x,y,r) in enumerate([(126,291,16.3),(760,97,14.4),(805,692,16.5),(1486,479,10.5)]):
 ball('Orbit • amber %02d'%(i+1),x,y,-201,r,gold)
# Four-point diffraction flashes with extended, gently tapered tips
coll('07   /   Starlight')
warm=mat('Star • incandescent','ffd8e4');emit((2.3,1.65,2.22,1))
halo=mat('Star • air','ff88ce')
fx,fy,_=node('SeparateXYZ',P).outputs
q=add(sq(sub(fx,.5)),sq(sub(fy,.5)))
c=light('000000',expn(mul(q,96)),'632e4b')
c=light(c,expn(mul(q,24)),'33142b')
emit(c,'ffffff')
def flare(x,y,size):
 pts=[]
 for i in range(72):
  a=i*2*pi/72
  pts.append(pos(x+size*(cos(a)**7*.89+cos(a)*.045),y+size*(sin(a)**7*.89+sin(a)*.045),-415))
 pts.append(pos(x,y,-415))
 mesh('Diffraction',pts,[(72,(i+1)%72,i) for i in range(72)],warm)
 panel('Afterglow',x,y,-425,size*4.8,size*4.8,halo)
for x,y,k in [(304,89,22),(182,66,4),(65,233,3.9),(748,211,4),(908,573,14),(1624,539,4.6),(1733,731,3.4),(1318,93,5),(1325,622,6.6),(-146,265,6)]:
 flare(x,y,k)
for i,(x,y) in enumerate([(254,124),(348,59),(744,296),(44,616),(62,633),(293,796),(953,577),(1712,221),(1673,339),(1606,536),(1511,816),(1175,307),(1233,158),(1533,155),(1072,734),(1141,75),(-188,600),(-320,217)]):
 ball('Dust',x,y,-450,.65+(i%3)*.17,warm)
# Keep the original letter surfaces. Art-direct the transmitted light with
# custom softbox falloffs carried by the surface, and a live reflective coat.
def resin_fields(o):
 data=o.data
 length=len(data.vertices)
 def field(key,values):
  layer=data.attributes.get(key) or data.attributes.new(key,'FLOAT','POINT')
  layer.data.foreach_set('value',np.ascontiguousarray(values,np.float32))
 coords=np.empty(length*3,np.float32)
 data.attributes['Artboard'].data.foreach_get('vector',coords)
 x,y,d=coords.reshape(-1,3).T
 x=(x-450)*.971+450;y=(y-510)*.996+494.6
 is_g=o==g
 if not is_g:y=(y-540)*1.019+533.5;x=(x-648)*1.007+648
 def soft(cx,cy,w,h,ang=0,sag=0):
  a=radians(ang);dx=x-cx;dy=y-cy
  U=(dx*cos(a)+dy*sin(a))/w
  V=(-dx*sin(a)+dy*cos(a)-sag*U**2)/h
  return U**2+V**2
 def nearest(cards):
  return np.minimum.reduce([soft(*a) for a in cards]).clip(0,20)
 def blur(*cards):
  return np.sum([a[0]*np.exp(-soft(*a[1:])) for a in cards],axis=0)
 def fade(t):return np.clip(t*.5+.5,0,1)
 if is_g:
  key=[(246,345,54,10.8,-28,3.8),(400,479,35.6,5.3,-1,1.3)]
  softbox=[(418,326,29,3.4,22,1.5),(331,486,15,1.9,-28,2.2),(151,619,11,1.5,50,-.5),(312,595,14,1.6,-7,.6),(359,381,12,1,7,.2)]
  dark=blur((1.,320,349,126,25,-17,35),(.55,227,383,95,24,-33,12),(.85,407,509,71,22,1,9),(.68,268,620,85,24,7,-9),(.56,155,456,35,100,20),(.44,446,371,60,28,12))
  energy=blur((.95,347,658,118,37,-12,-12),(.64,444,593,51,13,-77,6),(.64,341,382,64,28,3,13),(.47,396,406,34,11,15),(.47,165,561,50,73,-25),(.41,356,554,33,32,1),(.34,241,318,114,18,-19,18))
  bright=blur((1.04,350,662,67,16,-14,1.2),(.55,361,684,83,9,-12,-11),(.72,448,568,10,57,11),(.5,204,348,72,13,-42,6))
  bright+=fade((652-.39*x-y)/1.7)*blur((.8,161,603,27,42,-30),(.24,187,571,42,38))
  pale=nearest([(346,661,29.8,5.4,-14,1)])
  contact=np.exp(-((x-499)/17)**2-((y-536)/79)**4)
 else:
  key=[(554,416,17,7,-28,2.3),(729,417,17,7,-25,2)]
  softbox=[(586,411,5.5,2.4,25),(760,414,5,1.6,21),(519,633,10,1.35,49),(681,653,6,1.5,25),(507,438,9,1,-57),(604,575,12,1.3,40),(723,662,19,1.5,-25,-3),(662,632,6,1,-15)]
  dark=blur((1.,551,449,43,36,13),(.81,737,445,49,38,19),(.72,617,607,77,21,-4,-16),(.38,534,511,36,69,18))
  energy=blur((.51,538,606,38,72,-26),(.97,580,654,75,15,-9,-18),(.95,718,640,43,29,-18),(.78,756,562,20,98,11),(.85,588,519,14,66,12),(.61,668,543,12,53,9),(.38,541,396,45,17,-15),(.4,724,397,39,14,-12))
  bright=blur((.83,523,635,28,7,48),(.82,581,532,9,28,10),(.62,750,579,9,42,10),(.8,697,647,20,8,35),(.55,609,651,39,7,-19),(.45,679,448,11,44,17))
  pale=nearest([(584,532,2,14,14),(740,586,2.1,10,8)])
  contact=np.exp(-((x-480)/16)**2-((y-528)/79)**4)
 if is_g:
  pane=((x-183)*.92-(y-448)*.38)
  stripe=((y-448)*.92+(x-183)*.38)
  visible=fade((20-abs(pane))/1.5)*fade((15-abs(stripe))/1.5)*fade((abs(pane)-3)/1.5)
  bright+=.035*visible
 else:
  bright+=.094*fade((8-abs(x-541+.17*(y-485)))/1.5)*fade((24-abs(y-485))/6)
 field('Keycard',nearest(key));field('Edge strips',nearest(softbox));field('Softbox',pale)
 field('Resin pools',energy);field('Resin shade',dark)
 field('Inner band',bright);field('Contact',contact)
 o.visible_glossy=False
u.location.y+=.065;u.scale.y=1.019;u.scale.x=1.007
for o in (g,u):resin_fields(o)
m=mat('01 • Cassis glass','d10e69')
art=node('Attribute',attribute_name='Artboard').outputs['Vector']
x,y,d=node('SeparateXYZ',art).outputs
key=attr('Keycard');accents=attr('Edge strips');soft=attr('Softbox')
c=mix('ad1255','78113a',attr('Resin shade'))
c=mix(c,'f8107c',pw(attr('Resin pools'),1.17))
c=light(c,attr('Inner band'),'f343a8')
c=mix(c,'fc4ca1',mul(.18,attr('Contact')))
# Polished shell with a dark line separating the clear layer and the pink insert.
v=add(mul(Z,.11),mul(noise(P,3.1),.21),.78)
q=mul(d,v)
rim=ramp(mul(q,1/38.),[(0,'ffd2ef'),(.045,'e583b6'),(.092,'a95b99'),(.183,'a34d87'),(.223,'dc6eb7'),(.286,'c13476'),(.335,'790640'),(.405,'a40c57'),(.463,'c00b62'),(.51,'ee298c'),(.56,'f50e7c'),(.65,'ca155e'),(.855,'ba115c'),(1,'ae0a4f')],'Double wall • 38 px')
# Soft chrome facets and clean internal highlights
zenith=add(mul(Y,.46),.54)
rim=mix(rim,'5e0b3d',mul(.42,inv(zenith),gauss(q,6,3)))
rim=light(rim,mul(.65,gauss(q,6,4),spot(-.52,.81,.29,12)),'ff9ef5')
rim=light(rim,mul(.26,gauss(q,9,2),spot(.24,-.91,.37,6)),'ffabec')
rim=light(rim,mul(gauss(q,16,6),zenith),'760337')
c=mix(rim,c,smooth(q,13,33))
# Rim strip softboxes on successive layers of the shell
for center,width,tint,amp in [(1.05,1.1,'ffcff1',.32),(8.6,1.1,'ffc3ed',.31),(12.2,1.0,'ff52a5',.25),(18.7,1.2,'ff8ac6',.32),(22.,.68,'ff7ec1',.23)]:
 k=add(.39,mul(.6,noise(vec(mul(X,2),mul(Y,2),mul(Z,.8)),2+center*.14)))
 c=light(c,mul(amp,k,gauss(q,center,width)),tint)
for a,band in [((-.57,.76,.32),9),((.23,.94,.18),7),((.53,-.77,.35),15),((-.92,.04,.35),4),((-.49,-.8,.31),18),((.9,.27,.39),12)]:
 c=light(c,mul(spot(*a,63),gauss(q,band,4.6)),'ff8ac6')
c=light(c,expn(mul(key,.30)),'931f5b')
c=light(c,inv(smooth(key,.87,1.08)),(1.05,.38,.76,1))
c=light(c,expn(mul(key,3.85)),(1.,1.45,.87,1))
c=light(c,expn(mul(accents,.27)),'b3115d')
c=light(c,inv(smooth(accents,.31,1.43)),'ffd4f7')
c=light(c,inv(smooth(soft,.84,1.25)),'d481b1')
# Studio sweep reflected in the clear finish
# Grazing reflections in the second wall
shard=smooth(noise(vec(mul(X,8),mul(Y,8),mul(Z,1.4)),1.,1.),.50,.73)
c=light(c,mul(shard,gauss(add(mul(Z,7),q),19.,1.43)),'ff6cbb')
c=light(c,mul(gauss(q,9.45,1.35),pw(add(mul(Y,.78),mul(X,-.55)),4)),(1.95,1.7,1.9,1))
c=light(c,mul(gauss(q,7.88,1.15),pw(add(mul(Y,-.87),mul(X,.48)),8)),(1.1,.89,1.44,1))
c=light(c,mul(gauss(q,3.8,2.2),pw(add(mul(Y,.90),mul(X,-.39)),5)),'c57699')
c=light(c,mul(gauss(q,17,1.78),pw(add(mul(Y,-.91),mul(X,.17)),4)),'ff4fb7')
c=light(c,mul(gauss(q,8.8,.89),spot(-.75,-.53,.39,29)),'fffafa')
c=light(c,mul(shard,gauss(add(mul(Z,6),q),25.,.98)),'fb4679')
c=light(c,mul(spot(.045,.83,.5,35),gauss(q,21,4)),'c22b70')
c=light(c,mul(spot(-.8,.4,.45,21),gauss(q,16,3)),'c23688')
spec=mix('562240','ab5d96',pw(inv(Z),3.2))
emit(c,None,spec,True)
for o in (g,u):o.data.materials.append(m)
# Optional reference detail • a rounded 5-point enamel charm, separate from the bubble.
charm=coll('02   /   Gold star   •   optional')
jewel=mat('Sunburst • gold','ffc44d')
c=ramp(Y,[(0.,'cc6f26'),(.17,'ee8b29'),(.44,'ffb73a'),(.72,'ffcf7e'),(1.,'ffda96')])
c=mix(c,'872a09',mul(.48,gauss(Y,-.32,.19)))
c=light(c,gauss(Y,-.69,.13),'ffbe83')
c=light(c,gauss(Z,.38,.085),'fff0f8')
c=light(c,gauss(Z,.11,.08),'ffd1b6')
for direction,p,tint in [((-.48,.45,.75),33,(4.,2.,.99,1)),((.45,.3,.85),40,(3.,1.4,.51,1)),((.3,-.74,.61),29,(2.,1.2,.64,1)),((-.5,-.4,.74),44,(1.,.55,.21,1))]:
 c=light(c,spot(*direction,p),tint)
c=light(c,gauss(Z,.25,.115),(3.1,2.1,1.32,1))
c=light(c,spot(-.31,.19,.91,38),(2.6,1.66,.35,1))
c=light(c,spot(.23,.24,.92,72),(2.3,1.77,.67,1))
emit(scale(c,.89),gloss='e58d3f')
verts=[];faces=[]
base=[Vector((cos(pi*.5-i*pi/5),sin(pi*.5-i*pi/5)))*(64 if not i%2 else 30) for i in range(10)]
ring=[]
for i,p in enumerate(base):
 for f,neighbor in [(.41,i-1),(.14,i-1),(.14,(i+1)%10),(.41,(i+1)%10)]:
  ring.append(p.lerp(base[neighbor],f))
n=len(ring)
shell=[(.055,26),(.26,25),(.57,22),(.72,20),(.84,17),(.9,13),(.945,10),(.97,9.3),(.994,9),(1.,6)]
shell=[(a,-b) for a,b in shell]+shell[::-1]
for j,(rad,h) in enumerate(shell):
 for i,pt in enumerate(ring):
  verts.append((rad*pt.x*.01,rad*pt.y*.01,(h+(.28*rad**1.5)*(pt.length-43)*sin(pi*rad))*.01))
  if j:
   a=(j-1)*n+i;d=(j-1)*n+(i+1)%n
   faces.append((a,a+n,d+n,d))
faces.append(tuple(range(n)));faces.append(tuple(reversed(range(len(verts)-n,len(verts)))))
star=mesh('Five-point charm',verts,faces,jewel)
star.location=pos(511,205,-113)
subsurf=star.modifiers.new('Inflate','SUBSURF');subsurf.levels=2;subsurf.render_levels=3
# Multi-radius lens diffusion
comp=b.data.node_groups.new('Midnight • camera response','CompositorNodeTree')
s.compositing_node_group=comp
comp.interface.new_socket(name='Image',in_out='OUTPUT',socket_type='NodeSocketColor')
rl=comp.nodes.new('CompositorNodeRLayers');rl.location=(-380,0)
def bloom(prev,x,size,threshold,strength):
 fog=comp.nodes.new('CompositorNodeGlare');fog.inputs['Type'].default_value='Fog Glow';fog.location=(x,0)
 fog.inputs['Quality'].default_value='High'
 for k,v in [('Threshold',threshold),('Strength',strength),('Size',size),('Smoothness',.15)]:fog.inputs[k].default_value=v
 comp.links.new(prev.outputs['Image'],fog.inputs['Image'])
 return fog
fog=bloom(rl,-90,.32,.38,.13)
fog=bloom(fog,200,.55,.42,.18)
dest=comp.nodes.new('NodeGroupOutput');dest.location=(490,0)
def diffuser(prev,dx,rad,strength):
 blur=comp.nodes.new('CompositorNodeBlur');blur.location=(dx,-270)
 blur.inputs['Size'].default_value=(rad,rad)
 comp.links.new(rl.outputs['Image'],blur.inputs['Image'])
 plus=comp.nodes.new('ShaderNodeMix');plus.data_type='RGBA';plus.blend_type='ADD';plus.location=(dx+190,0)
 plus.inputs[0].default_value=strength
 comp.links.new(prev,plus.inputs[6]);comp.links.new(blur.outputs['Image'],plus.inputs[7])
 return plus.outputs[2]
final=diffuser(fog.outputs['Image'],395,34 if 'final' in options else 17,.057)
final=diffuser(final,820,105 if 'final' in options else 52,.046)
dest.location=(1270,0)
comp.links.new(final,dest.inputs[0])
b.ops.object.select_all(action='DESELECT')
b.data.orphans_purge(do_recursive=True)
if 'final' not in options:
 s.render.resolution_x=1774;s.render.resolution_y=887
 s.cycles.samples=8
 if 'crop' in options:
  s.render.resolution_x=2048;s.render.resolution_y=1024
  s.render.use_border=True;s.render.use_crop_to_border=True;s.render.border_max_x=.58
 s.render.filepath=str(out/'check.png');b.ops.render.render(write_still=True)
else:
 # The gold charm has its own layer collection. The saved shot has no star.
 layer=b.context.view_layer.layer_collection.children[charm.name]
 layer.exclude=True
 root.name='Gu  /  move together'
 g.users_collection[0].name='01   /   Gu lettering'
 splash.users_collection[0].name='08   /   Framing'
 s['Artwork']='Gu  •  Midnight II'
 s['Switch star']='Toggle the checkbox beside 02 / Gold star in the Outliner.'
 s['Cameras']='02 splash • 01 centered'
 s.render.filepath='//Midnight II.png'
 s.render.image_settings.color_depth='8'
 s.cycles.samples=12
 s.render.resolution_x=3548;s.render.resolution_y=1774
 s.render.use_persistent_data=False
 b.context.preferences.filepaths.save_version=0
 b.ops.wm.save_as_mainfile(filepath=str(out/'Gu Midnight II.blend'),compress=True)
 for active,file_name in [(False,'Midnight II'),(True,'Midnight II - Gold')]:
  layer.exclude=not active
  b.context.view_layer.update()
  s.render.filepath=str(out/(file_name+'.png'))
  b.ops.render.render(write_still=True)
