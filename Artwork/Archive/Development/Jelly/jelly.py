"""Gu Midnight II • build on a background copy of the original Gu Midnight.blend, Blender 5.3."""
import bpy as b, sys, random, numpy as np
from pathlib import Path
from math import *
from mathutils import Vector
out=Path(__file__).parent
options=sys.argv[sys.argv.index('--')+1:]
s=b.context.scene
assert b.app.background and 'Smooth orbit' in s.name
s.name='Gu • Jelly'
s['Artwork']='Gu • Jelly'
s.compositing_node_group=None
s.world.color=(.72,.60,.74)
s.render.filepath='//Gu Jelly.png'
s.cycles.samples=16
s.render.filter_size=1.6
g,u=s.objects['G • raspberry'],s.objects['u • raspberry']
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


def replace(o,m):
 o.data.materials.clear();o.data.materials.append(m)
sky=mat('Pearl • satin and halftone','f8e8f4')
x,y=board()
a=add(mul(x,.001),mul(y,.00155))
velvet=noise(vec(mul(x,.001),a,.32),2.6)
c=ramp(velvet,[(.12,'cdbbd6'),(.35,'e5d6e5'),(.53,'f2e7f2'),(.8,'fff7fc')],'Pearl')
flow=add(y,mul(sub(noise(vec(mul(x,.0035),mul(y,.006),.28),1,1.35),.5),61))
for cx,cy,w,h,ang in [(491,101,314,26,-32),(70,639,178,24,17),(812,535,241,30,-32),(1563,136,380,30,-28),(1264,385,264,40,-30),(1728,740,206,23,20),(682,853,165,32,-32)]:
 c=light(c,expn(oval(x,flow,cx,cy,w,h,ang,13)),'89939e')
 c=mix(c,'c8badb',mul(.24,expn(oval(x,flow,cx,cy+47,w,h*1.6,ang,13))))
# pearlescent pink band sweeping up from the base
crest=add(594,mul(199,op('SINE',add(mul(x,.00287),.368))))
dy=sub(y,crest)
c=mix(c,'f8a9e3',mul(.71,smooth(dy,0,9),inv(smooth(dy,5,131))))
c=mix(c,'ff81c9',mul(.38,gauss(dy,3,3)))
c=light(c,gauss(dy,0,2),'fff5fe')
c=light(c,gauss(dy,94,14),'836f8a')
# Gradient screened dots
def dots(x,y,spacing):
 return add(sq(sub(op('FRACT',mul(x,1/spacing)),.5)),sq(sub(op('FRACT',mul(y,1/spacing)),.5)))
f=op('MAXIMUM',sub(1,add(mul(x,.00183),mul(y,.00282))),add(mul(x,.00095),mul(y,.00286),-3.31))
f=op('MAXIMUM',f,expn(oval(x,y,951,838,255,109,-22)))
radius=mul(.42,pw(op('MINIMUM',f,1),.68))
c=mix(c,'ff91db',mul(.69,inv(smooth(sub(dots(x,y,17),sq(radius)),0,.014)),smooth(radius,0,.06)))
c=light(c,mul(gauss(dy,44,58),inv(smooth(dots(x,y,6),.007,.03))),'c792dd')
c=mix(c,'d5b9d1',mul(.26,expn(oval(x,y,470,545,413,183,0))))
emit(c)
replace(s.objects['Silk sweep'],sky)
s.objects['Silk sweep'].users_collection[0].name='06   /   Pearl satin'
m=mat('01 • Candy • jelly glass','f41f79')
art=node('Attribute',attribute_name='Artboard').outputs['Vector']
x,y,d=node('SeparateXYZ',art).outputs
key=attr('Keycard');accents=attr('Edge strips');soft=attr('Softbox')
c=mix('cb226c','a71a53',attr('Resin shade'))
c=mix(c,'fe2987',pw(attr('Resin pools'),1.17))
c=light(c,attr('Inner band'),'fa48a1')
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

c=mix(c,'ffe6f4',mul(.13,inv(smooth(q,8,19))))
c=mix(c,mix('ffcee8','ffffff',smooth(Y,-.66,.35)),mul(.91,inv(smooth(q,7.5,10))))
c=light(c,gauss(q,11.8,.85),'ffbfeb')
emit(c,None,spec,True)
for o in (g,u):replace(o,m)
orbit=mat('Ribbon • peach','ffa194')
x,y=board()
c=mix('ff9779','ffb1d3',smooth(add(mul(y,.002),mul(x,.0004)),.43,1.18))
c=mix(c,'ff9677',mul(.91,expn(oval(x,y,862,670,239,177,-24))))
emit(c)
for o in s.objects:
 if o.type=='CURVE':
  replace(o,orbit);o.data.bevel_depth*=1.32
bead=mat('Sugar • peach pearls','ff967f')
c=ramp(Z,[(0,'fffaf8'),(.25,'ff8367'),(.46,'ff997f'),(.72,'ffcfbe'),(1,'ff9c9b')])
c=mix(c,'fc5b95',mul(.45,pw(mul(Y,-1),2)))
c=light(c,gauss(Y,-.47,.28),'ffadd3')
c=light(c,spot(-.38,.55,.72,42),(2.5,2.4,2.3,1))
c=light(c,spot(.17,.61,.77,130),'fff0ff')
emit(c,gloss='ffafbd')
replace(s.objects['Orbit • amber 01'],bead)
for o in s.objects:
 if o.name.startswith('Orbit • amber'):o.scale*=1.12
film=mat('Rosé • iridescent bubble','ff9dd2')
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
def reflection(nx,ny):
 nz=sqrt(1-nx*nx-ny*ny);return (2*nx*nz,2*ny*nz,2*nz*nz-1)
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

rim=smooth(r,.56,.99)
body=mix('fb93c8','ff76b5',smooth(Y,-.85,.88))
c=light(scale(c,.39),.74,body)
c=light(c,spot(-.4,.65,.64,13),'cca4cc')
t=scale('fff8fc',mul(.39,inv(rim)))
emit(c,t,None,True)
replace(s.objects['01 • Floating lens'],film)
b.data.orphans_purge(do_recursive=True)
b.context.preferences.filepaths.save_version=0
if 'final' in options:
 b.ops.wm.save_as_mainfile(filepath=str(out/'Gu Jelly.blend'),compress=True)
else:
 s.render.resolution_percentage=36;s.cycles.samples=4;s.render.filepath=str(out/'test.png')
b.ops.render.render(write_still=True)
