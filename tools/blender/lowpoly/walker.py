"""blender -b -P tools/blender/lowpoly/walker.py -- public/models/walker.glb

Eduardo's walker for the diorama walk and the campfire: Tripo's model of him (tools/tripo/multiview.py, cleaned by
walker_clean.py into art/raw/walker-high.glb) on the Mixamo rig and walk of art/raw/walker-v2-walking.fbx. Mixamo
rigged a 20,000-triangle copy; this script moves its weights onto the full model, which keeps Tripo's own texture (the
copy's baked colours came out scratched across his face). It puts the walk in place, turns him to face Blender +Y (the
web's -Z, down the path), prints the stretch test of docs/superpowers/specs/blender-3d-twitter.md §4.4 over the walk
and exports the loop as "Walk".
"""

import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import common as c  # noqa: E402

SOURCE = os.path.join(c.ROOT, "art", "raw", "walker-v2-walking.fbx")
HIGH = os.path.join(c.ROOT, "art", "raw", "walker-high.glb")
R = "mixamorig:"
MIN_EDGE = 0.005  # m
TEX = 2048  # Tripo's 4096 texture, halved: he's never more than a third of the screen tall
MARGIN = 16  # px of gap round each patch: down to the 128 px mipmap, a patch's edge still blends with its own colour

c.setup()
bpy.ops.import_scene.fbx(filepath=SOURCE)
for ob in [o for o in bpy.data.objects if o.type == "EMPTY"]:
    bpy.data.objects.remove(ob)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
rigged = next(o for o in bpy.data.objects if o.type == "MESH")
arm.name = "rig"
action = arm.animation_data.action
action.name = "Walk"

# In place: Mixamo's walk travels forward; take the drift out of the hips so the loop stays put (the web moves him).
for fc in [f for f in c.fcurves(action) if "Hips" in f.data_path and f.data_path.endswith("location")]:
    k = fc.keyframe_points
    first, last = k[0].co[1], k[-1].co[1]
    for p in k:
        t = (p.co[0] - k[0].co[0]) / (k[-1].co[0] - k[0].co[0])
        shift = first + (last - first) * t - first
        p.co[1] -= shift
        p.handle_left[1] -= shift
        p.handle_right[1] -= shift

# The full model, fitted onto Mixamo's copy in the rest pose: Mixamo may hand it back in other units, so match their
# bounds, and check both come out the same shape.
arm.data.pose_position = "REST"
bpy.context.view_layer.update()
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=HIGH)
body = next(o for o in bpy.data.objects if o not in before and o.type == "MESH")
body.parent = None
for o in [o for o in bpy.data.objects if o not in before and o is not body]:
    bpy.data.objects.remove(o)
body.name = body.data.name = "walker"
# The file holds him flat-shaded, every triangle on its own corners: join them again (UVs stay per corner), or he'd
# skin as 97,000 loose triangles and weigh 13 MB.
bm = bmesh.new()
bm.from_mesh(body.data)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
bm.to_mesh(body.data)
bm.free()


def bounds(ob):
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m = ev.to_mesh()
    pts = [ob.matrix_world @ v.co for v in m.vertices]
    ev.to_mesh_clear()
    return Vector([min(p[i] for p in pts) for i in range(3)]), Vector([max(p[i] for p in pts) for i in range(3)])


(lo, hi), (hlo, hhi) = bounds(rigged), bounds(body)
k = (hi.z - lo.z) / (hhi.z - hlo.z)
size, hsize = hi - lo, (hhi - hlo) * k
assert all(abs(size[i] - hsize[i]) < 0.02 for i in range(3)), f"Mixamo's copy {size} isn't the model {hsize}"
body.scale *= k
body.location = (lo + hi) / 2 - ((hlo + hhi) / 2 - body.location) * k
bpy.context.view_layer.objects.active = body
for o in bpy.data.objects:
    o.select_set(o is body)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

# Mixamo's weights onto the full model, each vertex taking them from the nearest point of the copy's surface. Mixamo's
# own weights stay: the spec's rules (§4.3: no arm weight on the body, head and hands rigid) were tried three ways on
# 2026-11-13 and each stretched him more over this walk (worst grown edge 13 cm with Mixamo's; 13.4, 13 and 53 cm with
# the rules); they're for long coats and raised arms, not a short sweater and a gentle swing.
for g in rigged.vertex_groups:
    body.vertex_groups.new(name=g.name)
mod = body.modifiers.new("weights", "DATA_TRANSFER")
mod.object, mod.use_vert_data, mod.data_types_verts = rigged, True, {"VGROUP_WEIGHTS"}
mod.vert_mapping, mod.layers_vgroup_select_src, mod.layers_vgroup_select_dst = "POLYINTERP_NEAREST", "ALL", "NAME"
bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.ops.object.vertex_group_limit_total(limit=4)  # four bones a vertex, as the web skins
bpy.ops.object.vertex_group_normalize_all(lock_active=False)
body.parent = arm
body.matrix_parent_inverse = arm.matrix_world.inverted()
body.modifiers.new("rig", "ARMATURE").object = arm
bpy.data.objects.remove(rigged)
arm.data.pose_position = "POSE"
arm.rotation_euler.z += math.pi  # Mixamo faces -Y; the scene walks toward +Y

me = body.data
groups = {g.index: g.name for g in body.vertex_groups}


def weights():
    return [{groups[g.group]: g.weight for g in v.groups if g.weight > 0} for v in me.vertices]


def stretch():
    """The spec's pose test over the whole walk: each edge's length against the rest pose, the worst ratio and the
    main bones of the vertices on the ten worst edges. Edges under MIN_EDGE are left out: slivers a millimetre long
    read as x8 when they move by one."""
    def lengths():
        ob = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
        ev = ob.to_mesh()
        out = [(ev.vertices[a].co - ev.vertices[b].co).length for a, b in (e.vertices for e in me.edges)]
        ob.to_mesh_clear()
        return out
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    rest = lengths()
    arm.data.pose_position = "POSE"
    worst, grew, at = [0.0] * len(rest), 0.0, None
    f0, f1 = (int(f) for f in action.frame_range)
    for f in range(f0, f1 + 1):
        bpy.context.scene.frame_set(f)
        for i, n in enumerate(lengths()):
            if rest[i] > MIN_EDGE:
                worst[i] = max(worst[i], n / rest[i])
                if n - rest[i] > grew:
                    grew, at = n - rest[i], (i, f)
    w = weights()
    top = sorted(range(len(worst)), key=worst.__getitem__, reverse=True)[:10]
    bones = sorted({max(w[v], key=w[v].get).removeprefix(R) for i in top for v in me.edges[i].vertices if w[v]})
    a, b = me.edges[at[0]].vertices
    mid = body.matrix_world @ ((me.vertices[a].co + me.vertices[b].co) / 2)
    grown_on = "/".join(max(w[v], key=w[v].get).removeprefix(R) for v in (a, b) if w[v])
    print(f"STRETCH worst edge x{worst[top[0]]:.2f}, 10th x{worst[top[-1]]:.2f}, "
          f"edges over x1.5: {sum(r > 1.5 for r in worst)}; worst on {', '.join(bones)}; most grown {grew * 100:.1f} cm "
          f"on frame {at[1]}, {grown_on}, at x {mid.x:.2f} y {mid.y:.2f} z {mid.z:.2f}", flush=True)


print(f"MESH {sum(len(p.vertices) - 2 for p in me.polygons)} triangles", flush=True)
stretch()

# His colours: Tripo's base colour alone; the scene's light shades him (diorama/toon.ts). Tripo packs its patches edge
# to edge, jeans against skin, so the smaller mipmaps a browser draws him with blended skin into the jeans in pink lines.
# Repacked with gaps (a new UV layout), his colours copied across from the old layout on the same mesh, and each patch's
# own colour grown out until the gaps are full (black left in them darkened the smallest patches, fingers and ears).
base = next(n.image for m in me.materials for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image
            and any(link.to_socket.name == "Base Color" for link in n.outputs["Color"].links))
tripo_uv = me.uv_layers.active.name
packed = me.uv_layers.new(name="packed")
me.uv_layers.active = packed
for o in bpy.data.objects:
    o.select_set(o is body)
bpy.context.view_layer.objects.active = body
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=MARGIN * 2 / TEX)
bpy.ops.object.mode_set(mode="OBJECT")
copy = bpy.data.materials.new("copy")
copy.use_nodes = True
nodes, links = copy.node_tree.nodes, copy.node_tree.links
uv = nodes.new("ShaderNodeUVMap")
uv.uv_map = tripo_uv
src = nodes.new("ShaderNodeTexImage")
src.image = base
emit = nodes.new("ShaderNodeEmission")
links.new(uv.outputs["UV"], src.inputs["Vector"])
links.new(src.outputs["Color"], emit.inputs["Color"])
links.new(emit.outputs["Emission"], nodes["Material Output"].inputs["Surface"])
target = nodes.new("ShaderNodeTexImage")
target.image = bpy.data.images.new("walker", TEX, TEX)
nodes.active = target
me.materials.clear()
me.materials.append(copy)
scene = bpy.context.scene
scene.render.engine, scene.cycles.device, scene.cycles.samples = "CYCLES", "CPU", 8
scene.render.bake.use_selected_to_active, scene.render.bake.margin = False, 4 * MARGIN
bpy.ops.object.bake(type="EMIT")
me.uv_layers.remove(me.uv_layers[tripo_uv])
mat = bpy.data.materials.new("walker")
mat.use_nodes = True
tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
tex.image = target.image
bsdf = mat.node_tree.nodes["Principled BSDF"]
bsdf.inputs["Roughness"].default_value = 1.0
mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
me.materials.clear()
me.materials.append(mat)
for m in [m for m in bpy.data.materials if m is not mat]:
    bpy.data.materials.remove(m)

# The web lights him with its own smooth normals (diorama/toon.ts), so only positions, UVs and the texture go. Smooth,
# without the import's custom normals and sharp edges, which would split his corners apart again in the file.
bpy.context.view_layer.objects.active = body
bpy.ops.mesh.customdata_custom_splitnormals_clear()
me.shade_smooth()
if "sharp_edge" in me.attributes:
    me.attributes.remove(me.attributes["sharp_edge"])
c.export(c.out_path(), animations=True, export_normals=False, export_image_format="JPEG", export_jpeg_quality=90)
