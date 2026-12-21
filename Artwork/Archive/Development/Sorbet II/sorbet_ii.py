import bpy as b, math, sys, random
from math import *
from mathutils import Vector
from pathlib import Path
out=Path(__file__).parent
b.ops.wm.read_factory_settings(use_empty=True)
s=b.context.scene
s.name='Gu • Sorbet II'
try:s.render.engine='CYCLES'
except TypeError:raise
s.cycles.samples=6
s.cycles.use_denoising=False
s.cycles.transparent_max_bounces=24
s.render.resolution_x=2048;s.render.resolution_y=1024
s.render.resolution_percentage=100
s.view_settings.view_transform='Standard'
s.render.image_settings.file_format='PNG'
s.render.filepath='//Sorbet II.png'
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
 if alpha!=None:
  # Analytic thin-film alpha. Pass the light underneath through a transparent term.
  emission=sh.node
  opacity=op('MINIMUM',alpha,1.0)
  put(emission.inputs['Strength'],opacity)
  sh=node('AddShader',node('BsdfTransparent',add(1,mul(opacity,-1))).outputs[0],sh).outputs[0]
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
 for d,p,tint,f in [((-.31,.59,.75),95,'fffaff',1.25),((.64,.52,.57),100,'fff4ff',1.5),((-.85,-.31,.41),65,'ffd1fc',1.35),((.42,-.8,.46),128,'b4ffff',.55),((.03,.96,.28),67,'ffffff',1.55),((.92,.1,.36),130,'ffdfbb',.85)]:
  v=dot(N,Vector(d).normalized())
  g=op('POWER',op('MAXIMUM',v,0),p)
  c=mix(c,tint,mul(g,f),'ADD')
  if p==95:c=mix(c,(3,3,3,1),op('POWER',g,3),'ADD')
 if soap:
  alpha=ramp(Z,[(0,'ffffff'),(.32,'c5c5c5'),(.56,'878787'),(.79,'434343'),(1,'1f1f1f')])
  alpha=add(alpha,mul(op('POWER',op('MAXIMUM',dot(N,Vector((-.31,.59,.75)).normalized()),0),95),.92))
  emit(c,alpha)
 elif wave:emit(mix(c,"9884e8",.32))
 else:emit(c)
 return m
# Hand-fitted cubic paths, in the coordinates of the 1774 x 887 artboard.
# Each row comprises two control handles and the next anchor.
g_path = [
 (405,455),
 (353,430,298,438,270,480),
 (244,519,252,576,295,590),
 (316,597,344,594,354,582),
 (360,574,356,569,346,570),
 (313,574,291,556,298,522),
 (304,488,338,470,394,468),
 (467,465,517,480,514,547),
 (512,637,453,694,363,712),
 (284,728,203,711,146,666),
 (68,605,51,496,109,410),
 (163,329,262,282,366,304),
 (429,316,489,358,485,409),
 (482,451,448,471,405,455)]
u_path = [
 (496,487),
 (506,441,533,415,578,414),
 (616,413,649,442,636,493),
 (628,524,618,558,618,573),
 (617,594,635,595,648,584),
 (663,572,662,532,674,467),
 (681,429,714,405,754,405),
 (803,405,832,438,823,486),
 (816,526,805,577,795,613),
 (782,662,746,693,706,691),
 (687,690,677,676,673,676),
 (668,675,647,705,595,705),
 (529,705,473,661,483,567),
 (487,535,491,507,496,487)]

import numpy as np
def contour(path):
    t = np.linspace(0,1,128,endpoint=False)[:,None]
    p=np.asarray(path[0])
    points=[]
    for row in path[1:]:
        a,c,q=np.asarray(row).reshape(3,2)
        points.append(p*(1-t)**3+3*a*t*(1-t)**2+3*c*t*t*(1-t)+q*t**3)
        p=q
    return np.concatenate(points)

# Evaluate outline distance and solve the Dirichlet inflation problem on the interior.
def field(path):
    points=contour(path)
    x0,y0=np.floor(points.min(axis=0)-18).astype(int)
    w,h=(np.ceil((points.max(axis=0)+18-(x0,y0))/16).astype(int))*16
    yy,xx=np.mgrid[y0:y0+h+1,x0:x0+w+1]
    inside=np.zeros_like(xx,dtype=bool)
    low=points[:,1];high=np.roll(low,-1)
    for row,y in enumerate(yy[:,0]):
        ids=np.where((low>y)!=(high>y))[0]
        for j in ids:
            a,c=points[j],points[(j+1)%len(points)]
            cut=a[0]+(c[0]-a[0])*(y-a[1])/(c[1]-a[1])
            inside[row]^=xx[row]<cut
    # Propagate nearest segment seeds, then refine distances by exact projection.
    seeds=np.zeros(xx.shape,dtype=np.int32)
    ix,iy=np.round(points-(x0,y0)).astype(int).T
    seeds[iy,ix]=np.arange(len(points))
    d2=np.full(xx.shape,1e9)
    for k in (256,128,64,32,16,8,4,2,1,1):
        for axis in (0,1):
            for offset in (-k,k):
                adjacent=np.roll(seeds,offset,axis)
                q=points[adjacent]
                t=(q[:,:,0]-xx)**2+(q[:,:,1]-yy)**2
                choose=t<d2
                d2=np.minimum(d2,t);seeds[choose]=adjacent[choose]
    dist=np.sqrt(d2)
    for delta in (-2,-1,0,1):
        ids=(seeds+delta)%len(points)
        a=points[ids];u=points[(ids+1)%len(points)]-a
        dx=xx-a[:,:,0];dy=yy-a[:,:,1]
        f=((dx*u[:,:,0]+dy*u[:,:,1])/(u[:,:,0]**2+u[:,:,1]**2+1e-14)).clip(0,1)
        dist=np.minimum(dist,np.sqrt((dx-u[:,:,0]*f)**2+(dy-u[:,:,1]*f)**2))
    dist=np.where(inside,dist,-dist)
    sol=None
    for step in (8,4,2,1):
        D=dist[::step,::step]
        if sol is None:
            sol=D.clip(0)*90
        else:
            g=np.zeros_like(D);g[::2,::2]=sol
            g[1::2,::2]=(sol[:-1,:]+sol[1:,:])/2
            g[:,1::2]=(g[:,:-1:2]+g[:,2::2])/2
            sol=g
        sol[D<=0]=0
        denom=4+sum(np.maximum(-np.roll(D,k,axis),0) for k in (-1,1) for axis in (0,1))/D.clip(.00001)
        inv=np.where(D>0,1./denom,0)
        for _ in range({8:260,4:130,2:90,1:80}[step]):
            sol[1:-1,1:-1]=((sol[2:,1:-1]+sol[:-2,1:-1]+sol[1:-1,2:]+sol[1:-1,:-2]+2*step*step)*inv[1:-1,1:-1])
    # Continue with the local boundary derivative across the equator.
    slope=np.hypot(*np.gradient(sol))
    near=np.maximum.reduce([np.roll(slope,(i,j),(0,1)) for i in range(-3,4) for j in range(-3,4)])
    sol=np.where(inside,sol,dist*near.clip(24))
    return x0,y0,dist,sol
def inflate(name,path,m,z,depth):
    x0,y0,D,H=field(path)
    step=2
    h=H[::step,::step]
    zs=np.arange(-108,109,step)
    field3d=h[None,:,:]-(zs[:,None,None]/depth)**2
    # Surface nets. A single shared vertex per active cell keeps the inflatable watertight.
    dim=field3d.shape
    total=np.zeros((*dim,3));weights=np.zeros(dim)
    polys=[]
    for a in range(3):
        q=np.roll(field3d,-1,a)
        ix=np.nonzero((field3d>=0)!=(q>=0))
        v=np.stack(ix,-1)
        cuts=v.astype(float)
        cuts[:,a]+=field3d[ix]/(field3d[ix]-q[ix])
        u=np.eye(3,dtype=int)[(a+1)%3];w=np.eye(3,dtype=int)[(a+2)%3]
        corners=[]
        for shift in (0,u,u+w,w):
            k=tuple((v-shift).T)
            total[k]+=cuts
            weights[k]+=1
            corners.append(np.ravel_multi_index(k,dim))
        quads=np.stack(corners,-1)
        rev=field3d[ix]<0
        quads[rev]=quads[rev,::-1]
        polys.append(quads)
    used=weights>0
    remap=np.cumsum(used.ravel())-1
    faces=remap[np.concatenate(polys)]
    verts=total[used]/weights[used,None]
    verts=verts[:,[2,1,0]]*step+np.array((x0,y0,zs[0]))
    # Very light tangential fairing, followed by a projection onto the same implicit surface.
    a=faces.ravel();b1=np.roll(faces,1,1).ravel()
    weight=np.bincount(a)
    for i in range(6):
        avg=np.column_stack([np.bincount(a,weights=verts[b1,j])/weight for j in range(3)])
        verts+=.46*(avg-verts)
    def sample(A,p):
        x,y=(p[:,:2]-(x0,y0)).T
        ix=x.astype(int);iy=y.astype(int)
        fx=x-ix;fy=y-iy
        return (1-fy)*((1-fx)*A[iy,ix]+fx*A[iy,ix+1])+fy*((1-fx)*A[iy+1,ix]+fx*A[iy+1,ix+1])
    gy,gx=np.gradient(H)
    for _ in range(2):
        grad=np.stack([sample(gx,verts),sample(gy,verts),-2*verts[:,2]/depth**2],-1)
        err=sample(H,verts)-(verts[:,2]/depth)**2
        verts+=grad*(err/(grad*grad).sum(axis=1).clip(.01)*-1)[:,None]
    center=(verts.min(axis=0)+verts.max(axis=0))*.5
    local=(verts-center)*(.01,-.01,.01)
    o=mesh(name,local.tolist(),faces.tolist(),m)
    o.location=pos(center[0],center[1],z)
    attrib=o.data.attributes.new('Artboard','FLOAT_VECTOR','POINT')
    data=np.column_stack([verts[:,0],verts[:,1],sample(D,verts)])
    attrib.data.foreach_set('vector',np.ascontiguousarray(data,np.float32).ravel())
    smooth=o.modifiers.new('Polish','SMOOTH');smooth.factor=.45;smooth.iterations=4
    sub=o.modifiers.new('Silk','SUBSURF');sub.levels=1;sub.render_levels=2
    print(name,len(verts),'vertices', 'extent',verts.min(axis=0),verts.max(axis=0),flush=True)
    return o

# Custom softbox reflections. Each card is defined by a center on the artboard,
# half-width, half-height, aim angle, bow and spread. They follow the surface
# when the letters are repositioned. Normals add a second, moving sheen.
def light_fields(o):
    n=len(o.data.vertices)
    v=np.empty(n*3,np.float32)
    o.data.attributes['Artboard'].data.foreach_get('vector',v)
    x,y,d=v.reshape((-1,3)).T
    G=o.name.startswith('G')
    def attr(name,a):
        v=o.data.attributes.new(name,'FLOAT','POINT')
        v.data.foreach_set('value',np.ascontiguousarray(a,np.float32))
    def card(cx,cy,w,h,ang,bow=0):
        a=radians(ang)
        u=((x-cx)*cos(a)+(y-cy)*sin(a))/w
        v=(-(x-cx)*sin(a)+(y-cy)*cos(a)-bow*u**2)/h
        return u*u+v*v
    def pool(*cards):
        return np.sum([(np.exp(-card(*k[1:]))*k[0])**2 for k in cards],axis=0)**.5
    keyG=[(262,355,53,12.4,-20,5.1),(400,496,44,8.4,-2,3.8),
          (141,439,27,6.7,-54,1.3),(418,353,29,6.1,29,2.4),
          (302,616,33,5.6,6,-3.3),(472,610,23,6,-64,-1.7),
          (475,511,8,2.9,48),(359,675,22,3.1,-13),(322,508,6,2.3,-40)]
    keyU=[(558,449,22,8.9,-23,2.2),(748,442,23,9.2,-16,3.7),
          (601,446,5.3,3.6,42),(759,635,16,5.2,-60),(567,669,19,4.0,20),
          (634,615,34,4.9,-11,-7),(527,465,9,2.5,-47),(688,454,9,3,-58)]
    keys=keyG if G else keyU
    attr('Softbox',np.minimum.reduce([card(*q) for q in keys]).clip(0,20))
    attr('Keycard',np.minimum.reduce([card(*q) for q in keys[:2]]).clip(0,20))
    attr('Contact',np.exp(-((x-505)/24)**2-((y-558)/74)**4))
    # Secondary narrow reflection strips, on the outside and inside of the curves.
    edgesG=[(230,337,51,5.6,-21,6),(344,310,46,3.9,5,1.6),(147,382,34,5,-45,1.8),
            (114,458,22,3,-66),(101,542,11,2,81),(143,641,25,5,49,-2),
            (324,418,45,2.2,-7,7),(317,601,30,2,0,-5),(370,589,18,3,-54,-6),
            (275,711,27,3,8,-2),(368,696,30,4,-12,0),(441,669,15,4,-32),
            (318,503,15,3.4,-45,2),(449,430,5,2,-33),(339,551,13,2,14),
            (495,513,10,2.5,53),(467,480,21,2.6,21)]
    edgesU=[(535,433,24,4.9,-33,1.8),(582,424,21,2.8,8,2),(693,441,21,5,-52,3),
            (743,416,30,2.7,-8,2),(806,442,8,3,52),(610,513,41,3,-74,1),
            (796,530,24,4,-75,0),(614,597,13,3,42,-3),(548,691,33,3,18,-2),
            (666,663,15,2,-40),(761,665,14,4,-44),(693,674,9,2,21)]
    attr('Edge strips',np.minimum.reduce([card(*q) for q in (edgesG if G else edgesU)]).clip(0,20))
    # Large light pools represent multiple internal bounces in green resin.
    lightsG=[(1,182,598,73,36,47),(.43,165,548,50,54,10),(.94,367,670,101,29,-18,6),
             (.68,453,615,53,24,-55),(.91,324,416,72,36,-8,8),(.6,432,442,37,11,0),
             (.57,354,564,74,25,19),(.26,249,652,60,27,7),(.56,495,558,47,13,-75)]
    lightsU=[(.1,562,548,60,89,13),(.72,550,652,85,32,24),(.48,645,651,55,18,-22),
             (.97,763,621,78,25,-61),(.74,610,519,68,13,-74),(.63,681,554,60,12,-76),
             (.52,502,613,43,11,85),(.56,705,663,41,11,20),(.27,755,554,51,60,20)]
    attr('Resin pools',pool(*(lightsG if G else lightsU)))
    shadesG=[(1,335,359,101,32,1,18),(.72,133,477,47,90,18),(.6,313,632,80,22,2,-9),(.58,429,542,39,42,15)]
    shadesU=[(.85,564,473,63,38,6),(1,742,479,63,52,21),(.36,652,617,50,18,-26)]
    attr('Resin shade',pool(*(shadesG if G else shadesU)))
    attr('Inner band',pool(*([(1,194,595,84,38,38),(.65,128,467,52,66,21),(.5,317,621,92,18,4)] if G else [(1,731,482,61,83,12),(.45,774,551,30,96,11)])))
def scalar(name):
    n=node('Attribute',attribute_name=name);n.label=name
    return n.outputs['Fac']
def smooth(v,x0,x1):
    n=node('MapRange',v,x0,x1,0.,1.,interpolation_type='SMOOTHSTEP')
    return n.outputs[0]
def neg(v):return add(1,mul(v,-1))
def power(v,q):return op('POWER',op('MAXIMUM',v,0.),q)
def illuminate(c,amount,tint):
    return mix(c,tint,amount,'ADD')
def mint_resin():
    m=mat('01   Mint • polished resin','79cfae')
    art=node('Attribute',attribute_name='Artboard').outputs['Vector']
    x,y,d=node('SeparateXYZ',art).outputs
    # Jade body, with soft light bouncing up from lower edges
    pools=scalar('Resin pools')
    body=mix('7acba6','64a58e',scalar('Resin shade'))
    body=mix(body,'82bbba',mul(.33,scalar('Inner band')))
    body=mix(body,'acfcd4',power(pools,1.3))
    body=illuminate(body,power(pools,2.4),'809e74')
    # Optical edge, mostly cool lavender with reflected pink and lime lights
    phase=noise(P,4.2)
    aim=noise(N,1.65)
    v=add(mul(phase,.72),mul(aim,.28))
    thick=add(.85,mul(.36,phase))
    depth=mul(add(mul(d,.855),mul(power(Z,2.0),5)),thick)
    t=mul(depth,.025)
    variant=add(add(mul(v,1.2),mul(t,.15)),-.18)
    film=ramp(variant,[(0.,'f794f5'),(.20,'e4c7fc'),(.29,'b585ed'),(.37,'909aff'),(.46,'62ffd9'),(.53,'ffefba'),(.61,'ff6ee4'),(.71,'b589ef'),(.83,'67ffe9'),(1.,'82f9d1')])
    pearl=ramp(t,[(0.,'fffaff'),(.045,'fcbffc'),(.105,'e383ec'),(.21,'ae8cdb'),(.32,'a99bcf'),(.45,'8ca1b6'),(.67,'81b4ad'),(1.,'79bba0')])
    c=mix(pearl,film,ramp(t,[(0,'202020'),(.13,'919191'),(.34,'a8a8a8'),(.76,'373737'),(1,'151515')]))
    c=mix(c,body,smooth(depth,6,36))
    c=mix(c,'8bebb7',mul(scalar('Contact'),.78))
    arch=add(mul(phase,9),depth)
    stripe=power(neg(smooth(node('Math',add(arch,-25),operation='ABSOLUTE').outputs[0],0,3.8)),1.8)
    c=illuminate(c,mul(stripe,add(.025,mul(aim,.3))),'cafff9')
    c=illuminate(c,mul(power(neg(smooth(d,0,3.6)),2),.42),'fffdff')
    # Fine interference band and neighboring dark reflection.
    arc=add(d,mul(phase,7))
    c=illuminate(c,mul(power(neg(smooth(node('Math',add(arc,-13),operation='ABSOLUTE').outputs[0],0,7)),2),.14),film)
    c=illuminate(c,mul(power(neg(smooth(node('Math',add(arc,-8),operation='ABSOLUTE').outputs[0],0,3.5)),1.8),.25),'ffccff')
    # Broad softbox bloom, sharp core and smaller reflected cards
    dist=scalar('Softbox');edge=scalar('Edge strips')
    c=illuminate(c,power(neg(smooth(dist,0,7)),2),'778594')
    c=illuminate(c,power(neg(smooth(edge,0,5)),2),'7282a4')
    c=illuminate(c,power(neg(smooth(dist,0,2.05)),1.9),'e0d9eb')
    c=illuminate(c,neg(smooth(scalar('Keycard'),.98,1.22)),(1.28,1.31,1.35,1))
    c=illuminate(c,power(neg(smooth(edge,.1,1.9)),2),'bacaf6')
    # Moving highlights
    for direction,tint,strength,p in [((-.84,.42,.34),'ffeeff',.68,86),((.84,.27,.46),'fffccc',.46,100),((.79,-.45,.46),'f7ffe2',.47,90),((-.34,.89,.31),'c6edff',.62,74),((-.63,-.69,.36),'ffe0fa',.39,124)]:
        c=illuminate(c,mul(power(dot(N,Vector(direction).normalized()),p),strength),tint)
    # Thin, scattered studio reflections and little spots of colored light
    spec=power(neg(smooth(node('Math',add(arc,-19),operation='ABSOLUTE').outputs[0],0,3.1)),1.6)
    c=illuminate(c,mul(spec,smooth(noise(P,12),.52,.68)),'fffffa')
    # Thin specular line at the boundary between the clear rim and the jade center.
    line=add(add(mul(d,.83),mul(Z,9)),mul(noise(P,3.),10))
    c=mix(c,'6667aa',mul(.145,power(neg(smooth(node('Math',add(line,-25),operation='ABSOLUTE').outputs[0],0,6)),2)))
    c=illuminate(c,mul(.28,power(neg(smooth(node('Math',add(line,-27),operation='ABSOLUTE').outputs[0],0,2.5)),1.8)),'fff0ff')
    c=illuminate(c,mul(.25,power(neg(smooth(node('Math',add(line,-13),operation='ABSOLUTE').outputs[0],0,2)),2)),'ffcef4')
    c=illuminate(c,mul(power(neg(smooth(d,0.,.9)),.8),.4),'ffecff')
    emit(c)
    return m
mint=mint_resin()

coll('01  /  Mint lettering')
G=inflate('G • mint',g_path,mint,36,.94)
u=inflate('u • mint',u_path,mint,-42,.96)
light_fields(G);light_fields(u)
if 'proof' in sys.argv:
 coll('Proof')
 b.ops.object.camera_add(location=pos(450,509,2700))
 s.camera=b.context.object
 s.camera.data.type='ORTHO'
 s.camera.data.ortho_scale=8.20
 s.world.use_nodes=True;next(n for n in s.world.node_tree.nodes if n.type=="BACKGROUND").inputs[0].default_value=color("7872b6")
 for obj in [G,u]:obj.modifiers[-1].render_levels=1
 s.render.resolution_x=1000;s.render.resolution_y=588
 s.render.filepath=str(out/'proof.png')
 b.ops.render.render(write_still=True)
 sys.exit(0)
pink=jelly('02   Strawberry • jelly',['ffddff','ffc5f1','ffade6','ffb1e4','ff7dd1','fc5cba'])
bubble=jelly('04   Soap • interference',['ffeaff','d3a5fd','b07bd6','9c77bd','a285e2','c999fa'],True)
pearl=jelly('05   Pearl • ribbon',['fffbff','ffe9ff','c0b9ff','c9a8ff','967bde','806ec1'],False,True)
coll('03  /  Drifting bubbles')
def star(x,y,z,r,angle):
 verts=[];faces=[]
 for h,k in [(-.39,.12),(-.32,.68),(-.18,.99),(0,1.08),(.18,.99),(.32,.68),(.39,.12)]:
  for i in range(10):
   a=angle+i*pi/5;R=k*r*(1.32 if i%2==0 else .465)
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
for vals in [(-64,-84,334,-410),(64,355,18),(312,227,14),(469,124,11),(643,130,38,-305),(785,158,15),(798,282,69,25,1.74),(36,568,12),(463,766,43,80,1.86),(830,676,16),(946,595,64),(1503,395,61),(1642,545,19),(53,766,76,-200),(1365,170,28),(1680,166,135,-100,1.29),(1148,411,96,-110,1.48),(1414,632,40),(1798,675,106),(1053,208,38),(1204,697,12),(1560,48,13)]:orb(*vals)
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
for vals in [(-226,394,100,10,1.32),(-141,589,48),(-79,279,12),(-407,740,117),(-363,197,14),(-211,681,14),(-86,406,11),(-332,518,19)]:orb(*vals)
def parent(name,items,origin):
 o=finish(b.data.objects.new(name,None),name);o.location=origin;o.empty_display_size=.22
 b.context.view_layer.update()
 for obj in items:
  obj.parent=o;obj.matrix_parent_inverse=o.matrix_world.inverted()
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
for obj in [G,u]:
    obj.modifiers[-1].render_levels=1
s.render.film_transparent=False
s.cycles.samples=16
s.cycles.preview_samples=8
s.cycles.use_denoising=False
hero.location=pos(450,488,2700)
hero.data.ortho_scale=16.78
s.camera=hero
if 'final' in sys.argv:
    b.ops.wm.save_as_mainfile(filepath=str(out/'Gu Sorbet II.blend'),compress=True)
else:
    s.cycles.samples=6
    s.render.resolution_percentage=50
for cam,file in [(hero,'Sorbet II'),(original,'Splash II')][:2 if 'final' in sys.argv else 1]:
    s.camera=cam
    s.render.filepath=str(out/(file+'.png'))
    b.ops.render.render(write_still=True)
