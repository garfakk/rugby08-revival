"""Renders the supporters of the crowd (src/assets/crowd): 30 people, summer and
winter clothes, seated and cheering, with the masks of their colours, and
their 3D shapes. Then pack_people.py packs them.

Needs Blender as a module (pip install bpy) and, next to this file, mpfb/ (the
MPFB2 add-on, only used to pose the people) and mh/ (MakeHuman system assets).
The people and their clothes come from the MakeHuman assets, CC0.

    python render_people.py '{"ids": [0, 1], "w": [0, 1], "poses": [["lo", 0], ..., ["hi", 9]]}'
"""
import bpy,sys,os,json,math,time,random,importlib
import numpy as np
from mathutils import Vector,Matrix,Quaternion
HERE=os.path.dirname(os.path.abspath(__file__)); MH=HERE+"/mh"; OUT=HERE+"/sprites"
def boot():
    import glob,shutil
    src=glob.glob(HERE+"/mpfb/*/src/mpfb")[0]; dst=os.path.join(bpy.utils.user_resource('EXTENSIONS'),"user_default"); os.makedirs(dst,exist_ok=True)
    if not os.path.isdir(dst+"/mpfb"): shutil.copytree(src,dst+"/mpfb")
    bpy.ops.preferences.addon_enable(module="bl_ext.user_default.mpfb")
    g=lambda m,k:getattr(importlib.import_module("bl_ext.user_default.mpfb.services."+m),k)
    return g("humanservice","HumanService"),g("targetservice","TargetService")
PX=1.8615*2            # rendered at twice the sheet's 1024/550 px per cm
SW,SH=184,368          # a sprite, in sheet texels: x -49..49 cm, z ZLOW..2.14 m
ZLOW=.16
def scene():
    bpy.ops.wm.read_factory_settings(use_empty=False)
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
def setup():
    s=bpy.context.scene; s.render.engine='CYCLES'; c=s.cycles
    p=bpy.context.preferences.addons['cycles'].preferences; p.compute_device_type='OPTIX'; p.get_devices()
    for d in p.devices: d.use=d.type=='OPTIX'
    c.device='GPU'; c.samples=48; c.use_denoising=False; c.max_bounces=4; c.transparent_max_bounces=16
    s.render.film_transparent=True; s.render.use_persistent_data=True
    s.render.resolution_x,s.render.resolution_y=SW*2,SH*2; s.render.resolution_percentage=100
    s.view_settings.view_transform='Standard'; s.view_settings.look='None'
    s.render.image_settings.file_format='PNG'; s.render.image_settings.color_mode='RGBA'
    w=bpy.data.worlds.new("w"); s.world=w; w.use_nodes=True; w.node_tree.nodes["Background"].inputs[0].default_value=(.75,.85,1,1); w.node_tree.nodes["Background"].inputs[1].default_value=.75
    l=bpy.data.lights.new("sun",'SUN'); l.energy=3.0; l.angle=.12; l.color=(1,.95,.87); o=bpy.data.objects.new("sun",l); s.collection.objects.link(o); o.rotation_euler=(math.radians(48),0,math.radians(-28))
    cam=bpy.data.cameras.new("cam"); cam.type='ORTHO'; cam.ortho_scale=SH/1.8615/100; o=bpy.data.objects.new("cam",cam); s.collection.objects.link(o); s.camera=o
    o.rotation_euler=(math.radians(84),0,0); return o
    
def place_cam(cam):
    a=math.radians(84); z=ZLOW+SH/1.8615/200; d=6
    cam.location=(0,-d*math.sin(a),z+d*math.cos(a))
# ---- who
#: what everyone does in his seat, a loop of the 4 seated pictures (crowd_fans.STANDING watch on their feet)
HABITS=("sway","clap","chant","edge","talk","talk","sway","clap","sway","edge","sway","chant","scarf","clap","sway",
        "edge","clap","sway","sway","talk","talk","chant","point","sway","clap","sway","edge","scarf","sway","clap")
def cast(i):
    """The i-th person: 0-14 the front row, 15-29 the back row."""
    r=random.Random(700+i); fem=i%3==1 or i in(9,24); race=("caucasian",)*7+("african","african","asian"); ra=race[(i*7+3)%10]
    age=("young",)*3+("middleage","middleage","old"); ag=age[(i*5+1)%6]
    p=dict(i=i,fem=fem,race=ra,age=ag,gender=0. if fem else 1.,agev={"young":r.uniform(.5,.56),"middleage":r.uniform(.62,.72),"old":r.uniform(.82,.9)}[ag],
        muscle=r.uniform(.35,.75),weight=r.uniform(.4,.85),height=r.uniform(.42,.62))
    p["hair"]=r.choice(["bob01","bob02","long01","ponytail01","braid01","long01","ponytail01"] if fem else ["short01","short02","short03","short04","short02","short04"])
    if ra=="african": p["hair"]=r.choice(["afro01","braid01"] if fem else ["afro01","short01","short04"])
    dark=[(.05,.035,.025),(.09,.05,.03),(.03,.025,.022)]; p["haircol"]=r.choice(dark if ra!="caucasian" else dark[:2]+[(.48,.33,.16),(.32,.19,.08),(.22,.11,.05),(.42,.28,.13),(.25,.08,.03)])
    if ag=="old": p["haircol"]=r.choice([(.45,.45,.46),(.3,.3,.31),(.6,.6,.6)])
    p["top"]=r.choice(["female_casualsuit01","female_casualsuit01","male_casualsuit02","male_casualsuit04"] if fem else ["male_casualsuit04","male_casualsuit03","male_casualsuit02","male_casualsuit03","male_casualsuit06"])
    p["legs"]=r.choice([((.9,.9,1),0),((.45,.5,.62),0),((.10,.10,.11),.35),((.30,.24,.16),.35),((.17,.18,.20),.35),((.65,.7,.85),0),((.05,.07,.13),.35)])
    p["trim"]=("hoops","hoop","collar","yoke","hoops","collar","hoop")[(i*11+2)%7]
    p["seat"]=r.choice(["thighs","folded","lap","thighs","chin"]); p["cheer"]=["clap","fist","vee","claplow","wave","vee","clap","fist"][(i*3+i//8)%8]
    p["phase"]=r.random(); p["hat"]=r.random()<.4; p["scarf"]=r.random()<.7
    p["hold"]=i in(12,27); p["cap"]=i in(1,8,14,19,25) and not fem or i==16; p["paint"]=i in(2,6,11,13,20,24)
    if p["hold"]: p["seat"]=p["cheer"]="hold"
    if p["hold"]: p["scarf"]=False
    p["wears"]=p["scarf"] and i%2==0; p["habit"]=HABITS[i]
    return p
def skin(p):
    g="female" if p["fem"] else "male"; d=f"{MH}/skins/{p['age']}_{p['race']}_{g}"; f=[x for x in os.listdir(d) if x.endswith(".mhmat")][0]; return d+"/"+f
def img(node_tree,name): return next((n for n in node_tree.nodes if n.name==name),None)
def cloth_mat(src,kind,p,mask):
    """White cloth with the garment's own folds and shading, or its mask."""
    m=bpy.data.materials.new("cloth"); m.use_nodes=True; t=m.node_tree; N,L=t.nodes,t.links; B=N["Principled BSDF"]; out=N["Material Output"]
    a=N.new("ShaderNodeAttribute"); a.attribute_name="rest"; x=N.new("ShaderNodeSeparateXYZ"); L.new(a.outputs["Vector"],x.inputs[0])
    def math_(op,a_,b_):
        n=N.new("ShaderNodeMath"); n.operation=op
        for k,v in enumerate((a_,b_)):
            if isinstance(v,(int,float)): n.inputs[k].default_value=v
            else: L.new(v,n.inputs[k])
        return n.outputs[0]
    z=x.outputs[2]; band=lambda lo,hi:math_("MULTIPLY",math_("GREATER_THAN",z,lo),math_("LESS_THAN",z,hi)); s=p["sh"]
    trim={"none":0.,"hoop":band(s-.20,s-.10) if kind=="top" else 0.,"yoke":math_("GREATER_THAN",z,s-.055),"hoops":math_("ADD",math_("ADD",band(s-.13,s-.05),band(s-.30,s-.215)),band(s-.47,s-.385)),"collar":math_("GREATER_THAN",z,s+.035)}[p["trim"] if kind=="top" else "none"]
    if mask:
        c=N.new("ShaderNodeCombineColor"); e=N.new("ShaderNodeEmission")
        if kind=="scarf": c.inputs[1].default_value=1
        elif kind=="accent": c.inputs[2].default_value=1
        else:
            L.new(math_("SUBTRACT",1.,trim),c.inputs[0])
            if isinstance(trim,float): c.inputs[1].default_value=trim
            else: L.new(trim,c.inputs[1])
        L.new(c.outputs[0],e.inputs[0]); L.new(e.outputs[0],out.inputs[0]); return m
    B.inputs["Base Color"].default_value=(.62,.62,.62,1); B.inputs["Roughness"].default_value=.9; B.inputs["Specular IOR Level"].default_value=.15
    n=img(src.node_tree,"normalmapTexture") if src else None; ao=img(src.node_tree,"aomapTexture") if src else None
    if n:
        q=N.new("ShaderNodeTexImage"); q.image=n.image; k=N.new("ShaderNodeNormalMap"); k.inputs[0].default_value=1.4; L.new(q.outputs[0],k.inputs[1]); L.new(k.outputs[0],B.inputs["Normal"])
    if ao:
        q=N.new("ShaderNodeTexImage"); q.image=ao.image; k=N.new("ShaderNodeMix"); k.data_type="RGBA"; k.blend_type="MULTIPLY"; k.inputs[0].default_value=.8; k.inputs[6].default_value=(.62,.62,.62,1); L.new(q.outputs[0],k.inputs[7]); L.new(k.outputs[2],B.inputs["Base Color"])
    return m
def black(alpha_from=None):
    m=bpy.data.materials.new("black"); m.use_nodes=True; t=m.node_tree; N,L=t.nodes,t.links; e=N.new("ShaderNodeEmission"); e.inputs[0].default_value=(0,0,0,1); out=N["Material Output"]
    im=img(alpha_from.node_tree,"diffuseTexture") if alpha_from else None
    if im:
        q=N.new("ShaderNodeTexImage"); q.image=im.image; tr=N.new("ShaderNodeBsdfTransparent"); mx=N.new("ShaderNodeMixShader"); L.new(q.outputs[1],mx.inputs[0]); L.new(tr.outputs[0],mx.inputs[1]); L.new(e.outputs[0],mx.inputs[2]); L.new(mx.outputs[0],out.inputs[0])
    else: L.new(e.outputs[0],out.inputs[0])
    return m
def tint(mat,col,flat=0.):
    """Multiplies (or, flat, replaces) the colour of a makeskin material."""
    t=mat.node_tree; B=next(n for n in t.nodes if n.type=="BSDF_PRINCIPLED"); s=B.inputs["Base Color"]; src=s.links[0].from_socket if s.links else None
    if not src: s.default_value=(*col,1); return
    if flat:
        g=t.nodes.new("ShaderNodeRGBToBW"); t.links.new(src,g.inputs[0]); r=t.nodes.new("ShaderNodeMapRange"); r.inputs[1].default_value=0; r.inputs[2].default_value=flat; r.inputs[3].default_value=.35; r.inputs[4].default_value=1.7; t.links.new(g.outputs[0],r.inputs[0]); src=r.outputs[0]
    k=t.nodes.new("ShaderNodeMix"); k.data_type="RGBA"; k.blend_type="MULTIPLY"; k.inputs[0].default_value=1; k.clamp_result=False; t.links.new(src,k.inputs[6]); k.inputs[7].default_value=(*col,1); t.links.new(k.outputs[2],s)
def components(me):
    n=len(me.vertices); par=list(range(n))
    def f(i):
        while par[i]!=i: par[i]=par[par[i]]; i=par[i]
        return i
    for e in me.edges: par[f(e.vertices[0])]=f(e.vertices[1])
    g={}
    for i in range(n): g.setdefault(f(i),[]).append(i)
    return list(g.values())
class Person:
    def __init__(self,p,winter,H,T):
        self.p=p; m=T.get_default_macro_info_dict(); m.update(gender=p["gender"],age=p["agev"],muscle=p["muscle"],weight=p["weight"],height=p["height"])
        m["race"]={k:(1. if k==p["race"] else 0.) for k in("asian","caucasian","african")}
        b=self.body=H.create_human(macro_detail_dict=m); self.rig=H.add_builtin_rig(b,"game_engine"); H.set_character_skin(skin(p),b,skin_type="MAKESKIN")
        self.prop=None; self.pairs=[]; B={x.name:x for x in self.rig.data.bones}; self.B=B; p["sh"]=B["upperarm_l"].head_local.z
        add=lambda f,k:H.add_mhclo_asset(f"{MH}/{f}/{f.split('/')[1]}.mhclo",b,asset_type=k,subdiv_levels=0)
        eyes=H.add_mhclo_asset(MH+"/eyes/low-poly/low-poly.mhclo",b,asset_type="Eyes",subdiv_levels=0); brow=add("eyebrows/eyebrow%03d"%(p["i"]%12+1),"Eyebrows"); hat=winter and p["hat"] or p["cap"]; self.hat=hat
        hair=None if hat and not p["fem"] else add("hair/"+("long01" if hat else p["hair"]),"Hair")
        suit=H.add_mhclo_asset("{0}/clothes/{1}/{1}.mhclo".format(MH,("male_casualsuit05" if p["i"]%4 else "male_casualsuit02") if winter else p["top"]),b,subdiv_levels=1)
        if hair: tint(hair.data.materials[0],p["haircol"],.5)
        tint(brow.data.materials[0],p["haircol"],.5)
        me=suit.data; src=me.materials[0]; at=me.attributes.new("rest","FLOAT_VECTOR","POINT")
        co=np.array([v.co for v in me.vertices]); at.data.foreach_set("vector",co.astype(np.float32).ravel())
        comp=components(me)
        me.shape_keys or suit.shape_key_add(name="Basis"); sit=suit.shape_key_add(name="sit"); self.sit=sit; sit.value=0
        wz=B["pelvis"].head_local.z+.09 
        waist=B["pelvis"].head_local.z; low={i for c in comp if co[c,2].mean()<waist-.12 for i in c}
        for c in comp:                                          # sitting, the hem stays over the belt
            if co[c,2].mean()>=waist-.12:
                for v in c:
                    d=wz-co[v,2]
                    if d>0: sit.data[v].co=(co[v,0]*(1-.8*d),co[v,1]+.35*d,wz-.25*d)
        hips=[c for c in comp if co[c,2].mean()>=waist-.12]; big=max(hips,key=len); inner=set()
        if winter and p["i"]%4:                                 # the shirt under the jacket keeps out of the paint
            jw=max(np.ptp(co[c,0]) for c in hips); inner={i for c in hips if np.ptp(co[c,0])<.75*jw and len(c)>60 for i in c}
        legs=src; tint(legs,*p["legs"]); top=cloth_mat(src,"top" if not winter else "coat",p,False); dark=bpy.data.materials.new("in"); dark.use_nodes=True; dark.node_tree.nodes["Principled BSDF"].inputs[0].default_value=(.12,.12,.14,1)
        me.materials.clear()
        for x in(legs,top,dark): me.materials.append(x)
        for f in me.polygons: f.material_index=0 if f.vertices[0] in low else 2 if f.vertices[0] in inner else 1
        bk=black(); self.pairs.append((suit,[legs,top,dark],[bk,cloth_mat(None,"top" if not winter else "coat",p,True),bk]))
        for o in(b,eyes,brow,hair):
            if o:
                ms=list(o.data.materials); al=o in(brow,hair,eyes); self.pairs.append((o,ms,[black(x) if al else self.facepaint() if p['paint'] and o is b else bk for x in ms]))
        if p["scarf"] if winter else p["wears"]: self.extra(self.scarf(suit),"scarf",self.stripes)
        if hat: self.extra(self.beanie(p["cap"] and not(winter and p["hat"])),"accent",self.stripes)
        self.objs=[o for o,_a,_b in self.pairs]
        for pb in self.rig.pose.bones: pb.rotation_mode="QUATERNION"
        hgt=max(v.co.z for v in b.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices); k=(1.60 if p['fem'] else 1.68)*random.Random(p['i']).uniform(.97,1.03)/hgt; self.rig.scale=(k,k,k)
        self.rig.hide_render=True
        if p['hold']: self.held()
    def extra(self,o,_kind,stripes=()):
        """A piece in the team's colours: its own, the second one on the faces `stripes`."""
        ks=("accent","scarf"); self.pairs.append((o,[cloth_mat(None,k,self.p,False) for k in ks],[cloth_mat(None,k,self.p,True) for k in ks]))
        for m in self.pairs[-1][1]: o.data.materials.append(m)
        for i in stripes: o.data.polygons[i].material_index=1
        self.objs=[x for x,_a,_b in self.pairs]
    def held(self):
        """A scarf in the hands: it follows them without turning (place())."""
        p=self.p; V=[];F=[];st=[]; self.grip=[]
        N,K=16,4
        for i in range(N+1):
            u=-.12+1.24*i/N; w=min(1,max(0,u)); sag=.05*4*w*(1-w)+max(0,abs(u-.5)-.5)*.9
            for k in range(K): V.append(((.5-w)*0+(w-u)*.45,-.045-.012*math.sin(i*1.9+k),.05-sag-.155*k/(K-1))); self.grip.append(w)
        for i in range(N):
            for k in range(K-1):
                F.append((i*K+k,(i+1)*K+k,(i+1)*K+k+1,i*K+k+1))
                if i in(0,1,3,12,14,15): st.append(len(F)-1)
        me=bpy.data.meshes.new("held"); me.from_pydata(V,[],F); ob=bpy.data.objects.new("held",me); bpy.context.scene.collection.objects.link(ob); ob.parent=self.rig
        for f in me.polygons: f.use_smooth=True
        self.prop=(ob,np.array(V),np.array(self.grip)[:,None]); self.extra(ob,"accent",st)
    def hands(self): return [np.array(self.rig.pose.bones[n].matrix@Vector((0,.06,0))) for n in("hand_l","hand_r")]
    def place(self):
        if self.prop: ob,V,w=self.prop; L,R=self.hands(); ob.data.vertices.foreach_set("co",(V+L*(1-w)+R*w).astype(np.float32).ravel()); ob.data.update()

    def skinned(self,name,verts,faces,bone):
        me=bpy.data.meshes.new(name); me.from_pydata(verts,[],faces); me.update(); o=bpy.data.objects.new(name,me); bpy.context.scene.collection.objects.link(o)
        if isinstance(bone,str): bone=[bone]*len(verts)
        if isinstance(bone[0],dict):
            for n in sorted({k for w in bone for k in w}):
                g=o.vertex_groups.new(name=n)
                for i,w in enumerate(bone):
                    if w.get(n): g.add([i],w[n],"REPLACE")
        else:
            for n in set(bone): o.vertex_groups.new(name=n).add([i for i,x in enumerate(bone) if x==n],1,"REPLACE")
        o.parent=self.rig; a=o.modifiers.new("a","ARMATURE"); a.object=self.rig; s=o.modifiers.new("s","SUBSURF"); s.levels=s.render_levels=1
        for f in me.polygons: f.use_smooth=True
        return o
    def facepaint(self):
        """Two bands of the team's colours on the cheeks (masks)."""
        co=np.array([v.co for v in self.body.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices]); self.body.data.attributes.new("rest","FLOAT_VECTOR","POINT")
        a=np.array([v.co for v in self.body.data.vertices]) if self.body.data.shape_keys is None else np.array([v.co for v in self.body.data.shape_keys.key_blocks[-1].data]); hd=self.B["head"]
        g=self.body.data.attributes["rest"]; dg=self.body.evaluated_get(bpy.context.evaluated_depsgraph_get()); 
        for m in self.body.modifiers: m.show_viewport=False
        bpy.context.view_layer.update(); ev=self.body.evaluated_get(bpy.context.evaluated_depsgraph_get()).data; q=np.zeros(len(ev.vertices)*3,np.float32); ev.vertices.foreach_get("co",q); g.data.foreach_set("vector",q)
        for m in self.body.modifiers: m.show_viewport=True
        z1=co[:,2].max(); m=bpy.data.materials.new("paint"); m.use_nodes=True; t=m.node_tree; N,L=t.nodes,t.links; A=N.new("ShaderNodeAttribute"); A.attribute_name="rest"; X=N.new("ShaderNodeSeparateXYZ"); L.new(A.outputs["Vector"],X.inputs[0])
        def M(op,a_,b_=0.):
            n=N.new("ShaderNodeMath"); n.operation=op
            for k,v in enumerate((a_,b_)):
                if isinstance(v,(int,float)): n.inputs[k].default_value=v
                else: L.new(v,n.inputs[k])
            return n.outputs[0]
        ax=M("ABSOLUTE",X.outputs[0]); z=X.outputs[2]; side=M("MULTIPLY",M("GREATER_THAN",ax,.022),M("LESS_THAN",X.outputs[1],hd.head_local.y-.03)); band=lambda lo,hi:M("MULTIPLY",side,M("MULTIPLY",M("GREATER_THAN",z,z1-hi),M("LESS_THAN",z,z1-lo)))
        c=N.new("ShaderNodeCombineColor"); L.new(band(.142,.160),c.inputs[2]); L.new(band(.160,.178),c.inputs[1]); e=N.new("ShaderNodeEmission"); L.new(c.outputs[0],e.inputs[0]); L.new(e.outputs[0],N["Material Output"].inputs[0]); return m
    def scarf(self,suit):
        from mathutils.bvhtree import BVHTree
        r=random.Random(self.p["i"]); n=self.B["neck_01"]; c=n.head_local.lerp(n.tail_local,.25); V=[];F=[];W=[]; A,K=18,8
        bv=BVHTree.FromPolygons([v.co for v in suit.data.vertices],[f.vertices for f in suit.data.polygons])
        for i in range(A):
            a=2*math.pi*i/A; R=.083
            for k in range(K):
                b=2*math.pi*k/K; rr=R+.026*math.cos(b)*(1+.25*r.random()); V.append((c.x+rr*math.sin(a)*1.0,c.y-.012-rr*math.cos(a)*1.02,c.z-.012+.036*math.sin(b)-.03*math.cos(a)+.006*r.random())); W.append("neck_01" if False else "spine_03")
                F.append((i*K+k,((i+1)%A)*K+k,((i+1)%A)*K+(k+1)%K,i*K+(k+1)%K))
        for side,length in((.045,r.uniform(.26,.4)),(-.03,r.uniform(.16,.34))):
            o=len(V); S=9
            for j in range(S):
                z=c.z-.035-length*j/(S-1)
                for w in(-.036,-.012,.012,.036):
                    h=bv.ray_cast(Vector((side+w,-1,z)),Vector((0,1,0))); y=(h[0].y if h[0] else c.y-.1)-.016-.004*math.cos(w*90); V.append((side+w,min(y,c.y-.06),z)); W.append("spine_03" if z>self.p["sh"]-.2 else "spine_02")
                F+=[(o+j*4+k,o+j*4+k+1,o+j*4+k+5,o+j*4+k+4) for j in range(S-1) for k in range(3)]
        n0=A*K; self.stripes=[i for i in range(n0) if (i//K)%6<2]+[n0+i for i in range(len(F)-n0) if (i%24)//3 in(2,3,6,7)]
        return self.skinned("scarf",V,F,W)
    def beanie(self,cap=False):
        co=np.array([v.co for v in self.body.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices]); h=co[co[:,2]>self.B["head"].tail_local.z-.02] if 0 else co[co[:,2]>co[:,2].max()-.11]
        lo,hi=h.min(0),h.max(0); c=(lo+hi)/2; V=[];F=[];A,K=20,7; z0=hi[2]-.076
        for k in range(K):
            t=k/(K-1); f=math.sqrt(max(0,1-(t*.985)**2.4))*(1.09 if k else 1.13)
            for i in range(A): a=2*math.pi*i/A; V.append((c[0]+(hi[0]-lo[0])/2*f*math.cos(a),c[1]+(hi[1]-lo[1])/2*f*math.sin(a),z0+t*.106+.012*math.sin(a)))
        F=[(k*A+i,k*A+(i+1)%A,(k+1)*A+(i+1)%A,(k+1)*A+i) for k in range(K-1) for i in range(A)]+[tuple((K-1)*A+i for i in range(A))]
        self.stripes=[i for i in range(A)] if not cap else []
        if cap:                                                 # its peak
            o=len(V)
            for j in range(3):
                for i in range(7): a=math.pi*(1.5+(i-3)*.115); q=1.08+.32*j*math.cos((i-3)*.33); V.append((c[0]+(hi[0]-lo[0])/2*q*math.cos(a),c[1]+(hi[1]-lo[1])/2*q*math.sin(a),z0+.012-.012*j))
            for j in range(2):
                for i in range(6): F.append((o+j*7+i,o+j*7+i+1,o+j*7+i+8,o+j*7+i+7)); self.stripes.append(len(F)-1)
        else:                                                   # its bobble
            o=len(V); zt=z0+.106
            for k in range(4):
                for i in range(8): a=math.pi*i/4; b=math.pi*(k+.5)/4; V.append((c[0]+.034*math.sin(b)*math.cos(a),c[1]+.034*math.sin(b)*math.sin(a),zt+.03-.034*math.cos(b)))
            for k in range(3):
                for i in range(8): F.append((o+k*8+i,o+k*8+(i+1)%8,o+k*8+8+(i+1)%8,o+k*8+8+i)); self.stripes.append(len(F)-1)
        return self.skinned("hat",V,F,"head")
    # ---- posing, in the rig's own space
    def upd(self): bpy.context.view_layer.update()
    def turn(self,bone,R):
        pb=self.rig.pose.bones[bone]; h=pb.matrix.translation.copy(); pb.matrix=Matrix.Translation(h)@R.to_matrix().to_4x4()@Matrix.Translation(-h)@pb.matrix; self.upd()
    def aim(self,bone,d,roll=0):
        pb=self.rig.pose.bones[bone]; q=(pb.matrix.to_3x3()@Vector((0,1,0))).rotation_difference(Vector(d)); self.turn(bone,Quaternion(Vector(d).normalized(),roll)@q)
    def limb(self,up,low,end,target,pole):
        P=self.rig.pose.bones; S=P[up].matrix.translation.copy(); a=self.B[up].length; b=self.B[low].length; t=Vector(target); d=t-S; L=min(max(d.length,abs(a-b)+.02),a+b-.004); u=d.normalized()
        x=(a*a-b*b+L*L)/(2*L); y=math.sqrt(max(0,a*a-x*x)); po=Vector(pole); po=(po-u*po.dot(u)).normalized(); E=S+u*x+po*y
        self.aim(up,E-S); self.aim(low,(S+u*L)-E)
    def bind(self):
        """Arms down by the sides: the pose the 3D people are made in."""
        P=self.rig.pose.bones
        for b in P: b.matrix_basis=Matrix()
        self.sit.value=0; self.upd()
        for s,n in((1,"l"),(-1,"r")): self.aim("upperarm_"+n,(s*.30,.02,-1)); self.aim("lowerarm_"+n,(s*.10,-.10,-1)); self.aim("thigh_"+n,(s*.07,0,-1)); self.aim("calf_"+n,(s*.02,.02,-1))
        self.fingers(False)
    def pose(self,kind,f):
        p=self.p; P=self.rig.pose.bones
        for b in P: b.matrix_basis=Matrix()
        self.sit.value=1. if kind=='lo' else 0.
        self.upd(); r=random.Random(p["i"]*31+(kind=="hi")); X,Y,Z=Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1)); hz=self.B["thigh_l"].head_local.z
        rot=lambda ax,deg:Quaternion(ax,math.radians(deg))
        if kind=="lo":
            t=2*math.pi*(f/4+p["phase"]); P["pelvis"].matrix=Matrix.Translation((0,.05,.47-hz))@P["pelvis"].matrix; self.upd()
            does,beat,to=p["habit"],math.cos(math.pi*(f+p["i"]//2)),1 if p["i"]%2==0 else -1      # beat: 1, -1, 1, -1
            lean,yaw,look,turned,nod={"sway":(3.5,5,17,0,3),"edge":(8,3,8,0,5),"clap":(2.5,3,9,0,3),"chant":(4,4,7,0,6),"talk":(2,4,9,30*to,4),"point":(3,5,8,0,3),"scarf":(3,8,8,0,3)}[does]
            self.turn("spine_01",rot(Y,(3 if does in("scarf","chant","clap") else 1.5)*math.sin(t))@rot(X,r.uniform(2,11)+(5 if does=="edge" else 0)+lean*math.sin(t+1))); self.turn("spine_03",rot(Z,r.uniform(-7,7)+turned*.5+yaw*math.sin(t))); self.turn("neck_01",rot(X,-4))
            self.turn("head",rot(Z,(r.uniform(-24,24) if not turned else turned*.8)+look*math.sin(t))@rot(X,r.uniform(-4,6)+nod*math.cos(t)))
            spread=r.uniform(.05,.13)
            for s,n in((1,"l"),(-1,"r")): self.aim("thigh_"+n,(s*spread*2,-1,-.02)); self.aim("calf_"+n,(s*.03,.05,-1))
            hip=.47; k=p["seat"]; ch=P["spine_03"].matrix.translation.copy()
            for s,n in((1,"l"),(-1,"r")):
                T,pole={"thighs":((s*(.13+spread*.3),-.33,hip+.11),(s*1,.35,-.3)),"lap":((s*.035,-.30,hip+.14),(s*1,.3,-.4)),"hold":((s*.20,-.27,ch.z-.02),(s*1,.1,-.9)),"folded":((-s*.10,-.25-.03*s,ch.z+.06-.015*s),(s*1,-.1,-.8)),
                        "chin":((s*.03,-.22,ch.z+.25),(s*.7,-.3,-1)) if s>0 else ((.06,-.24,ch.z+.02),(-1,-.1,-.8))}[k]
                side=s*to>0; rest=((s*(.13+spread*.3),-.33,hip+.11),(s*1,.35,-.3)); apart=.5+.5*beat
                if does=="clap": T,pole=(s*(.03+.12*apart),-.33,ch.z+.08+.03*apart),(s*1,.2,-.7)
                elif does=="chant": T,pole=((s*.21,-.16+.04*beat,ch.z+.53+.08*beat),(s*1,.1,-.35)) if side else rest
                elif does=="talk": T,pole=((s*.20+.07*math.sin(t),-.34,ch.z+.03+.09*beat),(s*1,.2,-.8)) if side else rest
                elif does=="point": T,pole=((s*.16+.05*math.sin(t),-.50,ch.z+.17+.06*math.cos(t)),(s*1,.1,-.9)) if side else rest
                elif does=="scarf": T,pole=(s*.27+.05*math.sin(t),-.18,ch.z+.36+.07*math.sin(t)),(s*1,.15,-.3)
                self.limb("upperarm_"+n,"lowerarm_"+n,None,T,pole)
        else:
            t=2*math.pi*(f/10+p["phase"]); c=p["cheer"]; bob=.018*math.sin(2*t); P["pelvis"].matrix=Matrix.Translation((.02*math.sin(t),0,bob))@P["pelvis"].matrix; self.upd()
            self.turn("spine_01",rot(Y,2.5*math.sin(t))@rot(X,r.uniform(-3,5))); self.turn("spine_03",rot(Z,r.uniform(-9,9)+4*math.sin(t))); self.turn("head",rot(Z,r.uniform(-18,18)-4*math.sin(t))@rot(X,r.uniform(-9,2)))
            for s,n in((1,"l"),(-1,"r")): self.aim("thigh_"+n,(s*.10+.02*math.sin(t),-.04,-1)); self.aim("calf_"+n,(s*.03,.06,-1))
            hd=P["head"].matrix.translation.copy(); top=hd.z+.145; sh=P["upperarm_l"].matrix.translation.z; hi=.5-.5*math.cos(2*t)   # hands apart 0..1
            for s,n in((1,"l"),(-1,"r")):
                down=((s*.27,-.12,sh-.42),(s*.4,1,-.2))
                up=lambda x,z,y=-.10:((s*x,y,z),(s*1,.15,-.25))
                T,pole={"clap":up(.035+.15*hi,top+.05),"hold":up(.31,top+.10+.02*math.sin(2*t),-.15),"claplow":((s*(.03+.11*hi),-.32,sh-.10),(s*1,.2,-.7)),"vee":up(.25+.05*math.sin(t+s),top+.04+.03*math.sin(t*1+s*.8)),
                    "fist":up(.21,top-.01+.07*math.sin(t)) if s*(1 if p["i"]%2 else -1)>0 else ((s*.17,-.26,sh-.22+.04*math.sin(t)),(s*.8,.4,-.6)),
                    "wave":up(.20+.09*math.sin(2*t),top+.07) if s*(1 if p["i"]%2 else -1)>0 else down}[c]
                self.limb("upperarm_"+n,"lowerarm_"+n,None,(T[0]+hd.x*.8,T[1],T[2]),pole)
        self.fingers(p["cheer"] in("fist","hold") if kind=="hi" else p["habit"] in("chant","scarf"))
    def fingers(self,fist):
        P=self.rig.pose.bones
        for s in"lr":                                          # half closed hands
            for fn in("index","middle","ring","pinky"):
                for j in(1,2,3):
                    pb=P[f"{fn}_0{j}_{s}"]; pb.rotation_quaternion=Quaternion((1,0,0),math.radians(62 if fist else 14))
        self.upd(); self.place()
    def render(self,path):
        s=bpy.context.scene
        for mask in(False,True):
            for o,a,b in self.pairs:
                for k,m in enumerate(b if mask else a): o.data.materials[k]=m
            s.cycles.samples=24 if mask else 48; s.render.filepath=path+("m.png" if mask else ".png")
            s.view_settings.view_transform='Raw' if mask else 'Standard'
            bpy.ops.render.render(write_still=True)
    PROPS=("held_l","held_r")
    BONES=("pelvis","spine_01","spine_03","head","upperarm_l","lowerarm_l","upperarm_r","lowerarm_r","thigh_l","calf_l","thigh_r","calf_r")
    def bone_of(self,n):
        if n in self.BONES: return self.BONES.index(n)
        s=n[-2:]
        if n=="spine_02": return 1
        if n in("neck_01","clavicle_l","clavicle_r"): return 2
        if n[:4] in("foot","ball"): return self.BONES.index("calf"+s)
        return self.BONES.index("lowerarm"+s) if n not in("Root","root") else 0
    def mats(self):
        out=[np.array((self.rig.matrix_world@self.rig.pose.bones[n].matrix)) for n in self.BONES]
        for h in self.hands(): m=np.eye(4); m[:3,3]=h*self.rig.scale.x; out.append(m)
        return np.array(out)
    def export(self,path,frames,lods=(640,190)):
        """The person as a small 3D model: vertices in the bind pose, two bones each, and the bones' moves of every picture."""
        self.bind(); self.place(); inv=np.linalg.inv(self.mats()); dg=bpy.context.evaluated_depsgraph_get(); V=[];F=[];W=[];gear=[]; base=0
        zn=self.B["neck_01"].head_local.z*self.rig.scale.x
        for o,_a,_b in self.pairs:
            if o.name.split(".")[-1].startswith(("eyebrow","low-poly")) or self.prop and o is self.prop[0]: continue
            e=o.evaluated_get(dg); me=e.data; mw=np.array(e.matrix_world); co=np.zeros(len(me.vertices)*3); me.vertices.foreach_get("co",co); co=co.reshape(-1,3)@mw[:3,:3].T+mw[:3,3]; names=[g.name for g in o.vertex_groups]; rig=set(self.B.keys())
            w=np.zeros((len(co),12))
            for i,v in enumerate(me.vertices):
                for g in v.groups:
                    if g.group<len(names) and names[g.group] in rig: w[i,self.bone_of(names[g.group])]+=g.weight
            f=[tuple(p.vertices) for p in me.polygons]
            if o is self.body:                                  # the skin the clothes hide goes
                ok=(co[:,2]>zn-.02)|(np.abs(co[:,0])>.19)&(w[:,5]+w[:,7]+w[:,4]+w[:,6]>.6); f=[q for q in f if all(ok[list(q)])]
            low=[q for q in f if max(co[list(q),2])>.30]; F+=[tuple(base+x for x in q) for q in low]; V.append(co); W.append(w); base+=len(co)
        V=np.concatenate(V); W=np.concatenate(W); W[W.sum(1)==0,1]=1; out={}
        for k,n in enumerate(lods):
            me=bpy.data.meshes.new("x"); me.from_pydata(V.tolist(),[],F); o=bpy.data.objects.new("x",me); bpy.context.scene.collection.objects.link(o)
            for b in range(12):
                g=o.vertex_groups.new(name=str(b))
                for i in np.flatnonzero(W[:,b]>0): g.add([int(i)],float(W[i,b]),"REPLACE")
            m=o.modifiers.new("w","WELD"); m.merge_threshold=.002; m=o.modifiers.new("t","TRIANGULATE"); bpy.context.view_layer.update(); nt=len(o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.polygons)
            m=o.modifiers.new("d","DECIMATE"); m.ratio=min(1,n/nt); m.use_collapse_triangulate=True; bpy.context.view_layer.update(); e=o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            v=np.array([x.co for x in e.vertices]); nr=np.array([x.normal for x in e.vertices]); w=np.zeros((len(v),12))
            for i,x in enumerate(e.vertices):
                for g in x.groups: w[i,g.group]=g.weight
            top=np.argsort(-w,1)[:,:2]; ww=np.take_along_axis(w,top,1); ww/=np.maximum(ww.sum(1,keepdims=True),1e-6)
            out.update({f"v{k}":v.astype(np.float32),f"n{k}":nr.astype(np.float32),f"f{k}":np.array([p.vertices[:] for p in e.polygons],np.int32),f"b{k}":top.astype(np.uint8),f"w{k}":ww.astype(np.float32)}); bpy.data.objects.remove(o,do_unlink=True)
        if self.prop:                                           # its faces are of one plain colour each: vertices of their own
            ob,PV,g=self.prop; me=ob.data; L,R=self.hands(); q=(PV+L*(1-g)+R*g)*self.rig.scale.x; hv=[];hc=[];hw=[]
            for f in me.polygons:
                vs=list(f.vertices)
                for t in((0,1,2),(0,2,3)): hv+=[q[vs[x]] for x in t]; hw+=[1-g[vs[x],0] for x in t]; hc+=[f.material_index]*3
            out.update(hv=np.array(hv,np.float32),hw=np.array(hw,np.float32),hc=np.array(hc,np.uint8))
        M=[]
        for k,f in frames: self.pose(k,f); M.append((self.mats()@inv)[:,:3])
        np.savez_compressed(path,m=np.array(M,np.float32),frames=np.array([k+str(f) for k,f in frames]),**out)
    def turnaround(self,path):
        """Front and back pictures of the bind pose: the 3D people's textures."""
        s=bpy.context.scene; cam=s.camera; keep=cam.location.copy(),cam.rotation_euler.copy(),cam.data.ortho_scale; res=s.render.resolution_x,s.render.resolution_y
        self.bind(); s.render.resolution_x,s.render.resolution_y=TW*2,TH*2; cam.data.ortho_scale=max(TX,TZ1-TZ0); cam.location=(0,-6,(TZ0+TZ1)/2); cam.rotation_euler=(math.radians(90),0,0); s.render.pixel_aspect_x,s.render.pixel_aspect_y=1,1
        a=TX/TW/((TZ1-TZ0)/TH); s.render.pixel_aspect_x,s.render.pixel_aspect_y=(max(1,a),max(1,1/a))
        q=self.rig.rotation_euler.copy()
        if self.prop: self.prop[0].hide_render=True
        for n,deg in(("f",0),("b",180)): self.rig.rotation_euler=(0,0,math.radians(deg)); bpy.context.view_layer.update(); self.render(path+n)
        if self.prop: self.prop[0].hide_render=False
        self.rig.rotation_euler=q; cam.location,cam.rotation_euler,cam.data.ortho_scale=keep; s.render.resolution_x,s.render.resolution_y=res; s.render.pixel_aspect_x=s.render.pixel_aspect_y=1
TW,TH=128,256          # a texture cell, and what it shows: TX m wide, TZ0..TZ1 high
TX,TZ0,TZ1=.80,.30,1.82
def wipe():
    for o in list(bpy.data.objects):
        if o.type in("MESH","ARMATURE"): bpy.data.objects.remove(o,do_unlink=True)
    for c in(bpy.data.meshes,bpy.data.armatures,bpy.data.materials):
        for x in list(c):
            if not x.users: c.remove(x)
ALL=[('lo',f) for f in range(4)]+[('hi',f) for f in range(10)]
def main(ids,seasons,poses):
    H,T=boot(); scene(); cam=setup(); place_cam(cam); os.makedirs(OUT,exist_ok=True); t0=time.time()
    for w in seasons:
        for i in ids:
            todo=[(k,f) for k,f in poses if not os.path.exists(f"{OUT}/{'sw'[w]}{i:02d}{k}{f}m.png")]
            x=f"{OUT}/{'sw'[w]}{i:02d}"
            if not todo and os.path.exists(x+".npz"): continue
            q=Person(cast(i),bool(w),H,T)
            for k,f in todo: q.pose(k,f); q.render(f"{OUT}/{'sw'[w]}{i:02d}{k}{f}")
            q.export(x+".npz",ALL); q.turnaround(x+"t"); wipe(); print("DONE",w,i,cast(i),round(time.time()-t0,1),flush=True)
if __name__=="__main__":
    a=json.loads(sys.argv[1]); main(a["ids"],a["w"],[tuple(x) for x in a["poses"]])
