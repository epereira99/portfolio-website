"""blender -b -P tools/blender/lowpoly/camp_preview.py -- <out dir> [view ...]

The camp alone (camp.py), for checking it against art/references/campfire-art.png without the site: on flat meadow
round the patch of earth it stands on today, in the journey's last light (src/journey/lowpoly/daylight.ts, personal;
the sun low behind the camera's left shoulder, as src/journey/diorama/shots.ts sets it at the camp), with the fire's
own light. Rendered from the site's camp shot (src/about/camp.ts, campCamera) and close up. No tone mapping, like the
site's canvas; Eevee's screen-space shading off, so the only soft shadow is the one baked into the colours.
"""

import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(__file__))
import common as c  # noqa: E402
import camp  # noqa: E402

out_dir = c.out_path()
os.makedirs(out_dir, exist_ok=True)
c.setup()

M = {}
for name, hex_color in {**camp.COLOURS, "meadow": "#96924e"}.items():
    m = c.material(name, hex_color)
    m.use_backface_culling = True  # as the site draws them: the grass's blades are two sheets back to back
    nodes, links = m.node_tree.nodes, m.node_tree.links
    attr, mul = nodes.new("ShaderNodeAttribute"), nodes.new("ShaderNodeMix")
    attr.attribute_name = "Col"
    mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    mul.inputs["A"].default_value = nodes["Principled BSDF"].inputs["Base Color"].default_value[:]
    links.new(attr.outputs["Color"], mul.inputs["B"])
    if name in camp.UNLIT:  # lit from within, as the site draws them
        glow = nodes.new("ShaderNodeEmission")
        glow.inputs["Strength"].default_value = 1.0  # as the site draws it: its colour, as is
        links.new(mul.outputs["Result"], glow.inputs["Color"])
        links.new(glow.outputs["Emission"], nodes["Material Output"].inputs["Surface"])
    else:
        links.new(mul.outputs["Result"], nodes["Principled BSDF"].inputs["Base Color"])
    M[name] = m

ground = c.mesh("ground", [(-80, -80, 0), (80, -80, 0), (80, 80, 0), (-80, 80, 0)], [(0, 1, 2, 3)], [M["meadow"]])
camp.camp()
for ob in camp.build(M, occluders=[ground]):
    ob.visible_shadow = not ob.name.startswith("flame_")  # the site's flames, unlit, cast no shadow either
c.tone(ground, fixed=lambda poly: 1.0)

sc = bpy.context.scene
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sc.collection.objects.link(sun)
sun.data.energy, sun.data.color, sun.data.angle = 3.2, (1.0, 0.8, 0.6), math.radians(3)
sun.rotation_euler = Vector((-0.358, -0.914, 0.191)).to_track_quat("Z", "Y").to_euler()  # toward the sun
glow = bpy.data.objects.new("firelight", bpy.data.lights.new("firelight", "POINT"))
sc.collection.objects.link(glow)
glow.location = (*camp.FIRE, 0.7)
glow.data.energy, glow.data.color, glow.data.shadow_soft_size = 70.0, (1.0, 0.6, 0.29), 0.15
world = bpy.data.worlds.new("sky")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.86, 0.5, 0.33, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.45
sc.world = world
engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
sc.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
if hasattr(sc.eevee, "use_raytracing"):
    sc.eevee.use_raytracing = False
sc.view_settings.view_transform = "Standard"
sc.render.resolution_x, sc.render.resolution_y = 1470, 775  # the browser window the camp was captured in

cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.sensor_fit = "HORIZONTAL"
fx, fy = camp.FIRE
views = (("camp", (0.6, -7.6, 3.1), (0.5, -0.3, 0.75), 58),  # the site's shot: campToWorld(0.6, 3.1, 7.6) and so on
         ("near", (0.7, -4.8, 2.0), (0.3, 0.0, 0.7), 56),
         ("left", (0.3, -3.0, 1.3), (-1.65, -0.5, 0.45), 52),
         ("right", (0.9, -4.1, 1.5), (2.3, -1.5, 0.3), 50),
         ("back", (3.3, -1.0, 1.7), (-0.3, 1.7, 1.0), 55),
         ("shirts", (2.2, -3.3, 1.7), (2.25, -1.8, 0.0), 48),
         ("fire", (fx - 0.35, fy - 2.5, 1.35), (fx + 0.15, fy, 0.3), 40))
only = sys.argv[sys.argv.index("--") + 2:]  # names of views to render, if not all
for name, at, to, fov in [view for view in views if not only or view[0] in only]:
    cam.location = at
    cam.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    cam.data.angle = math.radians(fov)
    sc.render.filepath = os.path.join(out_dir, f"camp-{name}.png")
    bpy.ops.render.render(write_still=True)
    print("wrote", sc.render.filepath, flush=True)
