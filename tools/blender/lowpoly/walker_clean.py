"""blender -b -P tools/blender/lowpoly/walker_clean.py -- art/raw/walker-tripo.glb art/raw/walker-v2-for-mixamo.fbx

Readies Tripo's walker (tools/tripo/multiview.py) for Mixamo, as in docs/superpowers/specs/blender-3d-twitter.md §3.3:
turned to face Blender -Y (Mixamo's front), feet on the ground, 1.8 m tall like the old walker; seams merged, so the
rig's weights can't pull them apart; normals outward. A copy is decimated to the web's budget and the original's
colour is baked onto it (art/raw/walker-color.png); that copy is exported for
Mixamo (FBX, its colour embedded so the preview shows him) and as a GLB beside it. The cleaned original, with
Tripo's texture, goes to art/raw/walker-high.glb for walker.py.
"""

import math
import os
import sys

import bmesh
import bpy

sys.path.insert(0, os.path.dirname(__file__))
import common as c  # noqa: E402

HEIGHT = 1.8  # the old walker's, so the scene's framing (diorama/shots.ts) still fits him
BUDGET = 20000  # triangles: the old one had 9,000, which is where his face went
# No normal map (spec §3.3.4 bakes one): his facets are big enough to stay real geometry at this budget, and a
# baked one lit a bright rim round his face wherever the decimated copy's edges left the original's (2026-11-13).
TEX = 1024

src, out = sys.argv[sys.argv.index("--") + 1:]
c.setup()
bpy.ops.import_scene.gltf(filepath=os.path.abspath(src))
high = next(o for o in bpy.data.objects if o.type == "MESH")
high.parent = None
for o in [o for o in bpy.data.objects if o is not high]:
    bpy.data.objects.remove(o)
high.name = high.data.name = "walker_high"

# Tripo faces +X; turn him a quarter to face -Y, then stand him on z = 0 at full height.
bpy.context.view_layer.objects.active = high
high.select_set(True)
high.rotation_mode = "XYZ"
high.rotation_euler.z -= math.pi / 2
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
zs = [v.co.z for v in high.data.vertices]
k = HEIGHT / (max(zs) - min(zs))
for v in high.data.vertices:
    v.co = (v.co.x * k, v.co.y * k, (v.co.z - min(zs)) * k)

# Clean (spec §3.3.2-3): merge the seams' duplicate vertices, turn every face outward, report what's left.
bm = bmesh.new()
bm.from_mesh(high.data)
before = len(bm.verts)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0005)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
degenerate = [f for f in bm.faces if f.calc_area() < 1e-10]
bmesh.ops.delete(bm, geom=degenerate, context="FACES")
loose = [v for v in bm.verts if not v.link_faces]
bmesh.ops.delete(bm, geom=loose, context="VERTS")
open_edges = [e for e in bm.edges if e.is_boundary]
holes = f"{len(open_edges)}, highest at z = {max((v.co.z for e in open_edges for v in e.verts), default=0):.3f} m"
seen, islands = set(), 0  # separate pieces, each of which would need its own weights
for f in bm.faces:
    if f in seen:
        continue
    islands += 1
    stack = [f]
    while stack:
        g = stack.pop()
        if g not in seen:
            seen.add(g)
            stack += [h for e in g.edges for h in e.link_faces if h not in seen]
print(f"CLEAN merged {before - len(bm.verts)} seam vertices, removed {len(degenerate)} zero-area faces and "
      f"{len(loose)} loose vertices; {islands} piece(s), {holes} open edge(s)", flush=True)
bm.to_mesh(high.data)
bm.free()
for p in high.data.polygons:
    p.use_smooth = False  # faceted, like the rest of the scene

# The web copy: decimated to the budget, its UVs kept (spec §3.3.4).
low = high.copy()
low.data = high.data.copy()
low.name = low.data.name = "walker"
bpy.context.scene.collection.objects.link(low)
tris = sum(len(p.vertices) - 2 for p in high.data.polygons)
mod = low.modifiers.new("decimate", "DECIMATE")
mod.ratio = min(1.0, BUDGET / tris)
bpy.context.view_layer.objects.active = low
bpy.ops.object.modifier_apply(modifier=mod.name)
print(f"DECIMATE {tris} -> {sum(len(p.vertices) - 2 for p in low.data.polygons)} triangles", flush=True)

# Bake the original's colour and fine facets onto the copy, through the copy's own UVs.
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 4
mat = bpy.data.materials.new("walker")
mat.use_nodes = True
nodes, links = mat.node_tree.nodes, mat.node_tree.links
bsdf = nodes["Principled BSDF"]
bsdf.inputs["Roughness"].default_value = 1.0
color = nodes.new("ShaderNodeTexImage")
color.image = bpy.data.images.new("walker-color", TEX, TEX)
low.data.materials.clear()
low.data.materials.append(mat)
for o in bpy.data.objects:
    o.select_set(o in (high, low))
bpy.context.view_layer.objects.active = low
bake = scene.render.bake
bake.use_selected_to_active = True
bake.cage_extrusion = 0.01  # 1 cm out from the copy, to catch the original's faces just above it
bake.max_ray_distance = 0.03
bake.margin = 4
nodes.active = color
bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"})
path = os.path.join(c.ROOT, "art", "raw", "walker-color.png")
color.image.filepath_raw = path
color.image.file_format = "PNG"
color.image.save()
print("BAKED", path, flush=True)
links.new(color.outputs["Color"], bsdf.inputs["Base Color"])  # for Mixamo's preview and the web

# The cleaned original too, in the same place, with Tripo's own texture: walker.py moves Mixamo's weights onto it, since
# the baked copy's colours came out scratched across his face.
for o in bpy.data.objects:
    o.select_set(o is high)
bpy.ops.export_scene.gltf(filepath=os.path.join(c.ROOT, "art", "raw", "walker-high.glb"), use_selection=True,
                          export_format="GLB")
bpy.data.objects.remove(high)
for o in bpy.data.objects:
    o.select_set(o is low)
bpy.context.view_layer.objects.active = low
out = os.path.abspath(out)
os.makedirs(os.path.dirname(out), exist_ok=True)
bpy.ops.export_scene.fbx(filepath=out, use_selection=True, path_mode="COPY", embed_textures=True,
                         object_types={"MESH"}, apply_scale_options="FBX_SCALE_ALL")
bpy.ops.export_scene.gltf(filepath=os.path.splitext(out)[0] + ".glb", use_selection=True, export_format="GLB")
print("wrote", out, flush=True)
