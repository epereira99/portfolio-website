"""blender -b -P tools/blender/lowpoly/village_preview.py -- <out dir> [house]

The hamlet alone (village.py), for checking it against art/references/upgrade-path-behind.png without building the
whole scene: its houses along the real road (laid out as scene.py lays them, on flat ground), the square and the
church, in the morning's colours (src/journey/lowpoly/daylight.ts), rendered small from where the walk starts and
from beside the houses. With "house": one cottage that shows everything (two storeys, a porch, a stone-walled
garden), close up, as the reference frames its houses.

Eevee's own screen-space shading is off, so the only soft shadow is the one baked into the colours, as on the web.
"""

import math
import os
import random
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import common as c  # noqa: E402
import village as v  # noqa: E402

out_dir = c.out_path()
ONE = sys.argv[-1] == "house"
os.makedirs(out_dir, exist_ok=True)
c.setup()

MORNING = {"wall": "#f4ebe2", "roof": "#c0634a", "wood": "#8f6443", "rock": "#9a9aa0", "path": "#d0a77e",
           "glass": "#566576", "sign_dark": "#22232a", "flower_white": "#f3efe8", "flower_yellow": "#f0c64a",
           "flower_lavender": "#a18ccf", "flower_pink": "#e0608c", "letters": "#e4e0dc", "ground": "#6f8c6a",
           "fruit_orange": "#ec8a2c", "fruit_red": "#d8402f", "fruit_green": "#8fbf45", "fruit_purple": "#6a3d78",
           "tree": "#3f6656"}
M = {}
for name, hex_color in MORNING.items():  # each colour times the baked tone and wash, as the web draws them
    m = c.material(name, hex_color)
    nodes, links = m.node_tree.nodes, m.node_tree.links
    attr, mul = nodes.new("ShaderNodeAttribute"), nodes.new("ShaderNodeMix")
    attr.attribute_name = "Col"
    mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    mul.inputs["A"].default_value = m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value[:]
    links.new(attr.outputs["Color"], mul.inputs["B"])
    links.new(mul.outputs["Result"], nodes["Principled BSDF"].inputs["Base Color"])
    M[name] = m

ROAD = c.read_path(lead=True)


def road_x(y):
    if y <= ROAD[0][1]:
        return ROAD[0][0]
    for (x0, y0), (x1, y1) in zip(ROAD, ROAD[1:]):
        if y <= y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return ROAD[-1][0]


# Flat ground first: the baked shadow counts what it hides too.
ground = c.mesh("ground", [(-200, -200, 0), (200, -200, 0), (200, 200, 0), (-200, 200, 0)], [(0, 1, 2, 3)],
                [M["ground"]])
z = -v.SINK
if ONE:  # a house with everything on show
    hx = 0.0
    v.house(hx, 0.0, z, 0.0, 5.0, 3.8, 3.0, random.Random(1), {"storeys": 2, "porch": True, "garden": "stone"})
else:
    # The layout exactly as scene.py draws it, from the same stream (the ground here is flat): where scene.py plants
    # a garden tree, the same draws, from a list as long as its round trees.
    gltf = os.path.join(c.ROOT, "art", "raw", "kaykit-forest", "Assets", "gltf")
    ROUND = [f for f in os.listdir(gltf) if f.startswith("Tree_1_") and f.endswith("_Color1.gltf") and "Singlesided" not in f]
    back, PATH_W = random.Random(5), 2.6
    SQUARE_Y = ROAD[0][1] - 6
    for side in (-1, 1):
        y = (-24 if side < 0 else -13) - back.uniform(0, 2)
        row = list(v.LEFT_ROW) if side > 0 else []  # the first three on the screen's left, as the reference has them
        while y > SQUARE_Y + 3:
            w, d = back.uniform(3.8, 5.2), back.uniform(3.2, 4.0)
            set_back, plan = row.pop(0) if row else (0.0, None)
            cx = road_x(y) + side * (PATH_W / 2 + 2.2 + d / 2 + (set_back or 0.0))
            hx, hy = (road_x(SQUARE_Y + 6) + 7.5, SQUARE_Y - 8.5) if set_back is None else (cx, y)  # beside the end house
            yaw, h = -side * math.pi / 2 + back.uniform(-0.06, 0.06), back.uniform(2.6, 3.4)
            if side > 0:  # mirrored across the road, as scene.py does; the other side's are gone
                v.MIRROR = road_x(hy)
                v.house(hx, hy, z, yaw, w, d, h, back, plan)
                v.MIRROR = None
            else:
                back.uniform(1.2, 1.7), back.uniform(-w / 4, w / 4)
            if back.random() < 0.6:
                back.uniform(-1.5, 1.5), back.uniform(3.5, 5), back.choice(ROUND), back.uniform(-0.5, 0.5)
            y -= w + back.uniform(1.6, 3.2)
    sx = road_x(SQUARE_Y + 6)
    v.MIRROR = road_x(SQUARE_Y + 1.95)
    v.house(road_x(SQUARE_Y + 1.95) + PATH_W / 2 + 9.7, SQUARE_Y + 1.95, z, -math.pi / 2, 5.5, 4, 3.2, back,
            {"tint": (1.0, 1.0, 1.0), "storeys": 2, "porch": False, "garden": "picket"})
    v.MIRROR = road_x(SQUARE_Y + 8.5)
    v.house(road_x(SQUARE_Y + 8.5) + PATH_W / 2 + 9.5, SQUARE_Y + 8.5, z, -math.pi / 2, 4.4, 3.6, 2.8, back,
            {"tint": (1.0, 0.85, 0.64), "storeys": 2, "porch": False, "garden": "stone", "deep": 6.8})
    v.MIRROR = None
    v.house(sx, SQUARE_Y - 8.5, z, math.pi, 6, 4, 3.4, back, {"storeys": 2, "porch": True, "garden": None, "door": 0.0})
    v.square(sx - 7, sx + 7, SQUARE_Y - 6, SQUARE_Y + 6.2, sx, SQUARE_Y,  # round what stands on it, on to the church
             court=(lambda y: road_x(y) + PATH_W / 2, road_x(-27.0) + PATH_W / 2 + 4.0, -24.0))  # its straight road
    v.MIRROR = road_x(-27.0)  # next to the market, mirrored with the rest; after the square, on its setts
    v.church(road_x(-27.0) - (PATH_W / 2 + 3.4 + 5.6), -27.0, z)
    v.MIRROR = None
    for side in (-1, 1):  # the draws scene.py keeps for the verge walls it no longer builds
        back.uniform(3.5, 5.5)
    for look, my in ((1, -12.6), (0, -15.8), (2, -19.0)):  # where the hamlet begins: the market, mirrored to +x
        v.MIRROR = road_x(my)
        v.stall(road_x(my) - (PATH_W / 2 + 4.55), my, z, math.pi / 2, look)
        v.MIRROR = None
    mx, my = road_x(-15.8) + PATH_W / 2 + 4.55, -15.8  # the middle stall, for the market's view
v.build(M, occluders=[ground])

# The road down the middle (the hamlet only), the sun from the upper left, a soft morning sky.
if not ONE:
    road = [(road_x(y) + dx, y, 0.03) for y in range(-60, 20, 2) for dx in (-1.3, 1.3)]
    c.mesh("road", road, [(k, k + 1, k + 3, k + 2) for k in range(0, len(road) - 2, 2)], [M["path"]])
for ob in [o for o in bpy.data.objects if o.type == "MESH"]:
    if not ob.data.color_attributes:
        c.tone(ob, fixed=lambda poly: 1.0)
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
bpy.context.scene.collection.objects.link(sun)
sun.data.energy, sun.data.color = 3.5, (1.0, 0.92, 0.82)
sun.rotation_euler = (math.radians(50), 0, math.radians(-40))
world = bpy.data.worlds.new("sky")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.85, 0.62, 0.55, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
sc = bpy.context.scene
sc.world = world
engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
sc.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
if hasattr(sc.eevee, "use_raytracing"):
    sc.eevee.use_raytracing = False
sc.render.resolution_x, sc.render.resolution_y = (1272, 720) if ONE else (960, 600)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera, cam.data.angle = cam, math.radians(52 if ONE else 58)
if ONE:  # from the road, at the height the reference (shot from the walk's camera) looks from; then up close
    views = (("house", (hx - 7.0, -15.0, 2.0), (hx + 0.3, -0.5, 3.4)),
             ("house-close", (hx - 2.6, -8.8, 1.7), (hx + 0.5, -1.6, 1.9)))
else:
    views = (("start", (road_x(6) + 0.4, 6, 2.3), (road_x(-30), -30, 2.2)),
             ("houses", (road_x(-10) + 2.5, -10, 1.7), (road_x(-24) - 6, -24, 2.2)),
             ("church", (road_x(-14) - 0.8, -14, 1.8), (road_x(-26) + 7.0, -26, 4.6)),
             ("market", (mx - 5.6, my + 6.4, 2.0), (mx + 0.3, my - 1.2, 1.0)))
for name, at, to in views:
    cam.location = at
    cam.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = os.path.join(out_dir, f"village-{name}.png")
    bpy.ops.render.render(write_still=True)
    print("wrote", sc.render.filepath, flush=True)
