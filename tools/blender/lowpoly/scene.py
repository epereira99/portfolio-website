"""blender -b -P tools/blender/lowpoly/scene.py -- public/models/walk-scene.glb

The low-poly landscape he walks through, styled after the approved mockup (flat colours, two tones per face):
broad faceted ground, a two-tone dirt path along src/journey/lowpoly/path.json, a few pine clusters and layered
mountain ridges (the clouds are painted in the web's sky). Each material is named after a colour slot
(src/journey/lowpoly/daylight.ts) that the web swaps per time of day; each face's tone is baked into a vertex colour
(common.tone).
"""

import math
import os
import random
import sys

from mathutils import Vector, noise


def fbm(x, y, z, octaves=4):
    """Smooth noise, about -1 to 1."""
    v, a, f = 0.0, 0.5, 1.0
    for i in range(octaves):
        v += a * noise.noise(Vector((x * f, y * f, z + i * 3.7)))
        a, f = a * 0.5, f * 2.07
    return v


sys.path.insert(0, os.path.dirname(__file__))
import common as c  # noqa: E402

c.setup()
rnd = random.Random(11)
PATH = c.read_path()
PATH_W = 2.6
Y0, Y1 = -40, 240  # behind the camera's start to where the near ridge stands
X_HALF = 150
CELL = 8
Y_BACK = Y0 - 14 * CELL  # the land goes on behind him too (whole ground cells, so the grid ahead stays put)

# The colours here are only for previews in Blender; the web replaces them by slot name.
M = {k: c.material(k, h) for k, h in [
    ("ground", "#4b5e5a"), ("path", "#b98b66"), ("tree", "#2f4a42"), ("trunk", "#3a2f2a"), ("rock", "#6b6a72"),
    ("ridge_near", "#5d4c70"), ("ridge_mid", "#6f5a7e"), ("ridge_far", "#7d6788"), ("snow", "#f4eef0"),
    ("wall", "#efe6da"), ("roof", "#b4553a"), ("sign", "#d93a32"),
    ("sign_dark", "#1d1f24"), ("sign_green", "#86bc25"), ("letters", "#ffffff"), ("ju", "#961b81"),
    ("flag_blue", "#006aa7"), ("flag_yellow", "#fecc02"),
    ("flower_white", "#f3efe8"), ("flower_yellow", "#f0c64a"), ("flower_lavender", "#a18ccf"),
    ("flower_pink", "#e0608c"), ("wood", "#8f6443"), ("glass", "#566576"),
    ("fruit_orange", "#ec8a2c"), ("fruit_red", "#d8402f"), ("fruit_green", "#8fbf45"), ("fruit_purple", "#6a3d78"),
]}


def path_x(y):
    """The path's x at Blender y (the path runs along +y)."""
    if y <= PATH[0][1]:
        return PATH[0][0]
    for (x0, y0), (x1, y1) in zip(PATH, PATH[1:]):
        if y <= y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return PATH[-1][0]


PHASES = [rnd.uniform(0, math.tau) for _ in range(4)]


def ground_z(x, y):
    """Flat along the path, rising into broad swells (up to ~5) away from it."""
    d = max(0.0, abs(x - path_x(y)) - 12)  # wider than a ground cell, so no facet buries the path
    swell = 0.5 + 0.25 * math.sin(x * 0.045 + PHASES[0]) + 0.25 * math.cos(y * 0.03 + PHASES[1])
    return min(1.0, d / 40) * 5 * swell


# Everything behind Y0 draws on its own random stream, so the land ahead keeps the exact look it had.
back = random.Random(5)

# Ground: a coarse grid, so the facets are big and few; heights barely jittered.
nx, ny = int(2 * X_HALF / CELL), int((Y1 - Y_BACK) / CELL)
verts, faces = [], []
for j in range(ny + 1):
    for i in range(nx + 1):
        x, y = -X_HALF + i * CELL, Y_BACK + j * CELL
        z = ground_z(x, y)
        verts.append((x, y, z + ((rnd if y >= Y0 else back).uniform(-0.6, 0.6) if z > 0.5 else 0)))
for j in range(ny):
    for i in range(nx):
        a = j * (nx + 1) + i
        b, d, e = a + 1, a + nx + 1, a + nx + 2
        faces += [(a, b, e), (a, e, d)] if (i + j) % 2 else [(a, b, d), (b, e, d)]
ground = c.tone(c.mesh("ground", verts, faces, [M["ground"]]))
# In patches of lighter and darker green (art/references/upgrade-path-*.png), on top of the light's tone.
col = ground.data.color_attributes["Col"]
for poly in ground.data.polygons:
    cx, cy, _ = poly.center
    k = 0.86 + 0.14 * min(max(0.5 + 0.9 * fbm(cx / 18, cy / 18, 51.0), 0.0), 1.0)
    for li in poly.loop_indices:
        r_, g_, b_, a_ = col.data[li].color
        col.data[li].color = (r_ * k, g_ * k, b_ * k, a_)

# Path: a worn dirt road (art/references/upgrade-path-*.png), sampled every ROAD_STEP along the polyline. Across it,
# from his left to his right: a ragged edge where the grass creeps in, a wheel rut, a low grassy strip down the
# middle, the other rut and the other edge; lighter dusty patches along it. He walks the strip, at the road's 6 cm
# (DioramaWalk's ON_ROAD). The walk starts at the path's first point, but the camera sits behind him: the road
# continues its curve back past the bottom of the screen so it doesn't begin under his feet.
ROAD = c.read_path(lead=True)
ROAD_STEP = 0.9
pts = [Vector((x, y, 0)) for x, y in ROAD]
cum = [0.0]
for a, b in zip(pts, pts[1:]):
    cum.append(cum[-1] + (b - a).length)


def road_at(dist):
    for i in range(len(cum) - 1):
        if dist <= cum[i + 1]:
            return pts[i].lerp(pts[i + 1], (dist - cum[i]) / max(cum[i + 1] - cum[i], 1e-9))
    return pts[-1]


n_s = int(cum[-1] / ROAD_STEP)
samples = [road_at(k * cum[-1] / n_s) for k in range(n_s + 1)]
ROAD_SAMPLES = []  # (point, unit normal to his left, distance along): for the pebbles too
for k, pt in enumerate(samples):
    t = (samples[min(k + 1, n_s)] - samples[max(k - 1, 0)]).normalized()
    ROAD_SAMPLES.append((pt, Vector((-t.y, t.x, 0)), k * cum[-1] / n_s))
ACROSS = [1.3, 1.0, 0.62, 0.32, 0.18, -0.18, -0.32, -0.62, -1.0, -1.3]  # left of the centre line, m
HEIGHT = [0.025, 0.06, 0.042, 0.06, 0.07, 0.07, 0.06, 0.042, 0.06, 0.025]
RUTS, SHOULDERS, STRIP = (1, 2, 6, 7), (0, 8), 4  # bands between neighbouring points
verts, faces, mats, tones = [], [], [], []
grassy = []  # whether the middle strip has grass at each sample
for pt, n, dist in ROAD_SAMPLES:
    across = ACROSS[:]
    across[0] += 0.45 * fbm(dist / 2, 0.0, 61.0)  # the edges wander in and out
    across[-1] -= 0.45 * fbm(dist / 2, 5.0, 61.0)
    # The middle strip as wheels and feet leave it: meandering, swelling and thinning, gone in places, each edge
    # ragged on its own (straight down the centre at one width, it looked drawn with a ruler).
    mid = 0.13 * fbm(dist / 6, 0.0, 65.0)
    half = 0.17 + 0.2 * fbm(dist / 4, 2.0, 66.0)
    left = mid + max(half, 0.02) + 0.08 * fbm(dist / 0.8, 0.0, 63.0)
    right = mid - max(half, 0.02) - 0.08 * fbm(dist / 0.8, 5.0, 63.0)
    across[4], across[5] = max(left, right + 0.02), min(right, left - 0.02)
    across[3], across[6] = max(0.32, across[4] + 0.06), min(-0.32, across[5] - 0.06)
    grassy.append(half > 0.08)
    verts += [(pt.x + n.x * u, pt.y + n.y * u, h) for u, h in zip(across, HEIGHT)]
W = len(ACROSS)
for k in range(n_s):
    dist = ROAD_SAMPLES[k][2]
    for q in range(W - 1):
        a = k * W + q
        faces.append((a, a + 1, a + W + 1, a + W))
        mats.append(1 if q == STRIP and grassy[k] and grassy[k + 1] else 0)
        dust = min(max(0.5 + 0.8 * fbm(dist / 7, q * 0.3, 67.0), 0.0), 1.0)
        tones.append(0.9 if mats[-1] == 1 else (0.84 + 0.16 * dust) * (0.9 if q in RUTS else 0.95 if q in SHOULDERS else 1))
path = c.mesh("path", verts, faces, [M["path"], M["ground"]], mats)
c.tone(path, fixed=lambda poly: tones[poly.index])
EDGE = [verts[k * W + W - 1][:2] for k in range(n_s + 1)]  # its +x side as built (it wanders), up the road


# Trees, bushes and rocks: KayKit Forest Nature Pack (CC0, Kay Lousberg, art/raw/kaykit-forest). Each model's faces
# get the scene's colour slots from the pack's palette texture (green leaves, brown trunks, grey stone), and a soft
# tone from the scene's light, so they keep their rounded KayKit look while following the time of day.
import bpy  # noqa: E402

KIT = os.path.join(c.ROOT, "art", "raw", "kaykit-forest")
ATLAS = bpy.data.images.load(os.path.join(KIT, "Textures", "forest_texture.png"))
AW, AH = ATLAS.size
APX = ATLAS.pixels[:]


def atlas_slot(uv):
    k = (min(int(uv.y * AH), AH - 1) * AW + min(int(uv.x * AW), AW - 1)) * 4
    r, g, b = APX[k : k + 3]
    if g > r * 1.1 and g > b * 1.1:
        return "tree"
    if r > b * 1.25:
        return "trunk"
    return "rock"


def kit_template(name):
    """One pack model as a hidden template mesh, its faces on the scene's slot materials."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(KIT, "Assets", "gltf", f"{name}_Color1.gltf"))
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    ob = c.join(meshes, name)
    for o in new:
        if o is not ob and o.name in bpy.data.objects:
            bpy.data.objects.remove(o)
    me = ob.data
    uvs = me.uv_layers.active.data
    slots = [atlas_slot(sum((uvs[li].uv for li in p.loop_indices), uvs[p.loop_indices[0]].uv * 0) / p.loop_total)
             for p in me.polygons]
    me.materials.clear()
    names = ["tree", "trunk", "rock"]
    for n in names:
        me.materials.append(M[n])
    for p, slot in zip(me.polygons, slots):
        p.material_index = names.index(slot)
    ob.hide_render = True
    zs = [v.co.z for v in me.vertices]
    ob["height"] = max(zs) - min(zs)
    ob["size"] = max(max(v.co[i] for v in me.vertices) - min(v.co[i] for v in me.vertices) for i in range(3))
    bpy.context.scene.collection.objects.unlink(ob)  # kept as data only; placed copies are linked in
    return ob


def family(prefix):
    files = sorted(f[: -len("_Color1.gltf")] for f in os.listdir(os.path.join(KIT, "Assets", "gltf"))
                   if f.startswith(prefix) and f.endswith("_Color1.gltf") and "Singlesided" not in f)
    return [kit_template(f) for f in files]


PINES, ROUND, CUBE = family("Tree_4_"), family("Tree_1_"), family("Tree_2_")
MUSHROOM, BARE = family("Tree_3_"), family("Tree_Bare_1_")
BUSHES = family("Bush_1_") + family("Bush_2_") + family("Bush_3_") + family("Bush_4_")
# Boulders only: the pack's tall stacked cliffs would wall off the path.
STONES = family("Rock_1_") + [t for t in family("Rock_3_") if t["height"] < 1.0]


# Every template is toned once and then placed by reference: the GLB stores each model once and the browser draws
# the copies as GPU instances, so the kit can be used generously. Turns stay small so the baked light keeps its side.
for t in PINES + ROUND + CUBE + MUSHROOM + BARE + BUSHES + STONES:
    c.soft_tone(t)
GROUPS = {}


def place(templates, x, y, height, group="trees", rng=rnd):
    """A copy of one of the templates, scaled so it stands `height` tall: the pack's models vary a lot in size."""
    t = rng.choice(templates)
    s = height / t["height"]
    ob = t.copy()  # shares t's mesh
    ob.hide_render = False
    bpy.context.scene.collection.objects.link(ob)
    if group not in GROUPS:
        GROUPS[group] = bpy.data.objects.new(group, None)
        bpy.context.scene.collection.objects.link(GROUPS[group])
    ob.parent = GROUPS[group]
    ob.location = (x, y, ground_z(x, y) - 0.05)
    ob.rotation_euler.z = rng.uniform(-0.5, 0.5)
    ob.scale = (s, s, s)
    return ob


def any_tree(deep=1.0, rng=rnd):
    """Mostly pines; round and cube trees mixed in; mushroom and bare trees only toward a wood's thin edge."""
    k = rng.random()
    if deep < 0.6 and k < 0.15:
        return MUSHROOM if k < 0.08 else BARE
    return PINES if k < 0.55 else ROUND if k < 0.85 else CUBE


GRASS = family("Grass_1_") + family("Grass_2_")
for t in GRASS:
    c.soft_tone(t)


def flower_clump(name, head, stems, spike=False):
    """A clump of wildflowers as a hidden template like the kit's: thin stems, each topped by a faceted head (a tall
    spike for lavender), the heads on their own colour slot."""
    r = random.Random(name)
    verts, faces, mats = [], [], []
    for _ in range(stems):
        bx, by, h = r.uniform(-0.18, 0.18), r.uniform(-0.18, 0.18), r.uniform(0.25, 0.45)
        lx, ly = r.uniform(-0.06, 0.06), r.uniform(-0.06, 0.06)
        k0 = len(verts)
        for z, (ox, oy) in ((0.0, (0.0, 0.0)), (h, (lx, ly))):  # a thin three-sided stem, leaning a little
            verts += [(bx + ox + 0.012 * math.cos(a * math.tau / 3), by + oy + 0.012 * math.sin(a * math.tau / 3), z)
                      for a in range(3)]
        for a in range(3):
            b = (a + 1) % 3
            faces += [(k0 + a, k0 + b, k0 + 3 + b), (k0 + a, k0 + 3 + b, k0 + 3 + a)]
            mats += [0, 0]
        hx, hy, hz = bx + lx, by + ly, h
        w, up = (0.05, 0.16) if spike else (0.08, 0.05)
        k1 = len(verts)
        verts += [(hx + w, hy, hz), (hx, hy + w, hz), (hx - w, hy, hz), (hx, hy - w, hz), (hx, hy, hz + up),
                  (hx, hy, hz - up * 0.6)]
        for a in range(4):
            b = (a + 1) % 4
            faces += [(k1 + a, k1 + b, k1 + 4), (k1 + b, k1 + a, k1 + 5)]
            mats += [1, 1]
    ob = c.mesh(name, verts, faces, [M["tree"], M[head]], mats)
    c.tone(ob, fixed=lambda poly: 0.85 if poly.material_index == 0 else 1.0)
    ob.hide_render = True
    ob["height"] = max(v.co.z for v in ob.data.vertices)
    bpy.context.scene.collection.objects.unlink(ob)  # kept as data only, like the kit's templates
    return ob


FLOWERS = [flower_clump("Flowers_White", "flower_white", 6), flower_clump("Flowers_Yellow", "flower_yellow", 5),
           flower_clump("Flowers_Lavender", "flower_lavender", 7, spike=True)]
FPH = [rnd.uniform(0, math.tau) for _ in range(6)]


def forest(x, y):
    """0 (meadow) to 1 (deep wood): smooth, so trees gather into woods with open fields between them."""
    v = (math.sin(x * 0.06 + FPH[0]) * math.cos(y * 0.05 + FPH[1])
         + 0.6 * math.sin(x * 0.13 + y * 0.09 + FPH[2]) + 0.4 * math.cos(x * 0.21 - y * 0.17 + FPH[3]))
    return min(1.0, max(0.0, 0.5 + v / 3.2))


def open_near_path(x, y):
    """How much the land by the path is kept clear: the left side stays open below the card, both sides near it."""
    d = x - path_x(y)
    clear = 14 if d < 0 else 6
    return max(0.0, 1 - abs(d) / clear) if abs(d) < clear else 0.0


trees, rocks = [], []
# Woods: a jittered grid, each spot planted by the forest's density; big trees deep in, small ones and bushes at the
# edges, rocks in twos and threes at their feet.
CELL_T = 4.5
gy = Y0 + 10
while gy < Y1 - 15:
    gx = -X_HALF + 10
    while gx < X_HALF - 10:
        x, y = gx + rnd.uniform(-1.8, 1.8), gy + rnd.uniform(-1.8, 1.8)
        gx += CELL_T
        if abs(x - path_x(y)) < 5 or open_near_path(x, y) > 0.3:
            continue
        f = forest(x, y)
        if rnd.random() < (f - 0.42) * 2.4:
            trees.append(place(any_tree(f), x, y, 3.5 + 3.5 * f + rnd.uniform(-0.6, 0.6)))
        elif 0.3 < f < 0.45 and rnd.random() < 0.35:  # a wood's edge
            if rnd.random() < 0.7:
                trees.append(place(BUSHES, x, y, rnd.uniform(0.6, 1.1)))
            else:
                for _ in range(rnd.randint(2, 3)):
                    rocks.append(place(STONES, x + rnd.uniform(-1.2, 1.2), y + rnd.uniform(-1.2, 1.2), rnd.uniform(0.3, 0.9), "rocks"))
    gy += CELL_T

# Treeline: a continuous band of tall trees where the ground meets the mountains, so the land never just ends.
x = -X_HALF
while x < X_HALF:
    for row in range(2):
        y = Y1 - 18 + row * 6 + rnd.uniform(-2, 2)
        trees.append(place(any_tree(), x + rnd.uniform(-1.5, 1.5), y, rnd.uniform(6, 9)))
    x += rnd.uniform(3, 5)

# The path's edges: grass tufts all along, and now and then a clump of bushes or rocks, so something always passes
# close by as he walks.
y = 2.0  # from just ahead of where he starts: nothing stands between him and the camera
while y < Y1 - 30:
    for side in (-1, 1):
        if rnd.random() < 0.7:
            trees.append(place(GRASS, path_x(y) + side * (PATH_W / 2 + rnd.uniform(0.1, 1.2)), y + rnd.uniform(-0.8, 0.8),
                               rnd.uniform(0.25, 0.45), "grass"))
    if rnd.random() < 0.18:
        side = rnd.choice((-1, 1))
        cx = path_x(y) + side * (PATH_W / 2 + rnd.uniform(1.2, 3))
        for _ in range(rnd.randint(1, 3)):
            trees.append(place(BUSHES, cx + rnd.uniform(-0.8, 0.8), y + rnd.uniform(-0.8, 0.8), rnd.uniform(0.4, 0.8)))
        if rnd.random() < 0.5:
            rocks.append(place(STONES, cx + rnd.uniform(-1, 1), y + rnd.uniform(-1, 1), rnd.uniform(0.25, 0.5), "rocks"))
    y += rnd.uniform(1.2, 2.2)

# Braga, where it all started: a hamlet where the road begins, behind him at the start. White cottages under
# terracotta roofs, a market and a church line the road's first stretch, which opens onto a little square at its end.
def road_x(y):
    """The drawn road's x at Blender y, its lead behind the start included."""
    if y <= ROAD[0][1]:
        return ROAD[0][0]
    for (x0, y0), (x1, y1) in zip(ROAD, ROAD[1:]):
        if y <= y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return ROAD[-1][0]


def road_edge(y):
    """The x of the road's +x side as it was built, wandering in and out, at Blender y."""
    for (x0, y0), (x1, y1) in zip(EDGE, EDGE[1:]):
        if y0 <= y <= y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return road_x(y) + PATH_W / 2


assert all(abs(x - road_x(y) - PATH_W / 2) < 1.0 for x, y in EDGE[:30]), "EDGE is not the road's +x side"
SQUARE_Y = ROAD[0][1] - 6  # the square's middle, just past where the road begins
VILLAGE = (SQUARE_Y - 16, -9)  # y span kept clear of the woods for it
import village as v  # noqa: E402  (the buildings themselves, after art/references/upgrade-path-behind.png)

gardens, farms = [], []


def house(cx, cy, yaw, w, d, h, rng, plan=None):
    """A cottage (village.py) whose front (local -y) faces along yaw, sunk to stand on the lowest ground under it (for
    a planned one, under all it might cover however it turns: its wing, a width of its own)."""
    a = max(w, plan.get("width", w)) / 2 + plan.get("wing", 0.0) if plan else w / 2
    b = a if plan else d / 2
    gx = cx if v.MIRROR is None else 2 * v.MIRROR - cx  # where it will really stand
    v.house(cx, cy, min(ground_z(gx + dx, cy + dy) for dx in (-a, a) for dy in (-b, b)) - v.SINK, yaw, w, d, h, rng,
            plan)


# Along the road, both sides, set back behind a strip of verge; each faces the road. Then the whole hamlet is mirrored
# across the road (Eduardo, 2026-11-14), all but the house closing the square and the fountain before it: what was
# built on the road's +x side stands, flipped, on its -x side (the screen's right as he faces you), and the -x side's
# own houses, which stood in among the woods, are gone. Every draw from the hamlet's stream is still made, so all else
# keeps its place.
for side in (-1, 1):
    # Clear of the camera, wherever the viewer turns it round him at the start; on his left (-x, the screen's right
    # as he faces you) they start farther back, so the church shows past them.
    y = (-24 if side < 0 else -13) - back.uniform(0, 2)
    # On his right (+x), the first three as art/references/upgrade-path-behind.png has them, each standing back as far
    # as it must for none to hide the next (village.LEFT_ROW); a set back of None sends the house to stand beside the
    # one closing the square instead (its garden tree stays here).
    row = list(v.LEFT_ROW) if side > 0 else []
    while y > SQUARE_Y + 3:
        w, d = back.uniform(3.8, 5.2), back.uniform(3.2, 4.0)
        set_back, plan = row.pop(0) if row else (0.0, None)
        cx = road_x(y) + side * (PATH_W / 2 + 2.2 + d / 2 + (set_back or 0.0))
        at = (road_x(SQUARE_Y + 6) + 7.5, SQUARE_Y - 8.5) if set_back is None else (cx, y)
        yaw, h = -side * math.pi / 2 + back.uniform(-0.06, 0.06), back.uniform(2.6, 3.4)
        flip = at[1] > SQUARE_Y + 6  # its garden tree goes with it if it stands along the road
        if side > 0:
            v.MIRROR = road_x(at[1])
            house(*at, yaw, w, d, h, back, plan)
            v.MIRROR = None
        else:
            back.uniform(1.2, 1.7), back.uniform(-w / 4, w / 4)  # what house() drew
        if back.random() < 0.6:  # a garden tree behind it
            tx, ty, th = cx + side * (d / 2 + 2.2), y + back.uniform(-1.5, 1.5), back.uniform(3.5, 5)
            if side > 0:
                gardens.append(place(ROUND, 2 * road_x(y) - tx if flip else tx, ty, th, rng=back))
            else:
                back.choice(ROUND), back.uniform(-0.5, 0.5)  # what place() drew
        y -= w + back.uniform(1.6, 3.2)
# The square where the road ends: houses round its sides, and the church closing it, facing up the road (its own floor
# and fountain come after them, below).
sx = road_x(SQUARE_Y + 6)
# After the ochre house and in line with it, close up behind one another (Eduardo, 2026-11-14), each keeping the look it
# had where it stood before (drawn in the same order, so the same roof and door): one fronting the square behind a
# picket fence; and before it, at the road's end, one whose walled garden reaches to the road like theirs. Both
# mirrored with the rest to his left.
v.MIRROR = road_x(SQUARE_Y + 1.95)
house(road_x(SQUARE_Y + 1.95) + PATH_W / 2 + 9.7, SQUARE_Y + 1.95, -math.pi / 2, 5.5, 4, 3.2, back,
      {"tint": (1.0, 1.0, 1.0), "storeys": 2, "porch": False, "garden": "picket"})
v.MIRROR = road_x(SQUARE_Y + 8.5)
house(road_x(SQUARE_Y + 8.5) + PATH_W / 2 + 9.5, SQUARE_Y + 8.5, -math.pi / 2, 4.4, 3.6, 2.8, back,
      {"tint": (1.0, 0.85, 0.64), "storeys": 2, "porch": False, "garden": "stone", "deep": 6.8})
v.MIRROR = None
# Closing the square's far end, facing up the road: two storeys over a door in the middle, under a porch.
house(sx, SQUARE_Y - 8.5, math.pi, 6, 4, 3.4, back, {"storeys": 2, "porch": True, "garden": None, "door": 0.0})
# Then the square itself, round what already stands on it: cobbles, a fountain in its middle, benches, orange trees;
# and its setts carried on up beside the road to the church's door (Eduardo, 2026-11-14): from the road's edge, as it
# wanders, to the church's front wall, as far as its tower, the door in their middle.
cy = -27.0  # the church's door, next to the market (below)
v.square(sx - 7, sx + 7, SQUARE_Y - 6, SQUARE_Y + 6.2, sx, SQUARE_Y,
         court=(road_edge, road_x(cy) + PATH_W / 2 + 4.0, cy + 3.0))
# The church, next to the market (Eduardo, 2026-11-14): laid out on the road's -x side, its gable end and door facing
# the road, its step in line with the stalls' fronts, the bell tower at the front corner nearest them (its clock
# looking up the road); mirrored with the rest, to stand on the road's +x side (the screen's left). After the square,
# so the setts run on under its walls.
cx = road_x(cy) - (PATH_W / 2 + 3.4 + 5.6)
v.MIRROR = road_x(cy)
v.church(cx, cy, ground_z(2 * v.MIRROR - cx, cy) - v.SINK)
v.MIRROR = None
# Where the hamlet begins: the market, three stalls of fruit and vegetables in a row along the road, each facing it
# from 3 m back (Eduardo, 2026-11-14), laid out on his left and mirrored with the rest to his right (+x, the screen's left).
for side in (-1, 1):
    back.uniform(3.5, 5.5)  # what the hamlet's stream drew here for the verge walls, now gone: the layout keeps still
for look, my in ((1, -12.6), (0, -15.8), (2, -19.0)):
    mx, v.MIRROR = road_x(my) - (PATH_W / 2 + 4.55), road_x(my)
    v.stall(mx, my, min(ground_z(2 * road_x(my) - mx - dx, my + dy) for dx in (-0.6, 1.1) for dy in (-1.45, 1.45))
            - v.SINK, math.pi / 2, look)
    v.MIRROR = None
# And a few farms out on the hills behind.
for _ in range(7):
    fx, fy = back.uniform(-70, 70), back.uniform(-120, -60)
    if abs(fx - road_x(fy)) > 18:
        farms.append((fx, fy))
        house(fx, fy, back.uniform(0, math.tau), back.uniform(4, 6), back.uniform(3.4, 4.2), back.uniform(2.8, 3.4), back)

v.build(M, occluders=[ground, path])  # the land counts in the soft shadow baked at the buildings' feet
# Where the hamlet's chimneys smoke (village.CHIMNEYS, the farms' left out): empties the web finds by name.
for i, (x, y, z) in enumerate(p for p in v.CHIMNEYS if VILLAGE[0] < p[1] < VILLAGE[1]):
    mark = bpy.data.objects.new(f"smoke_{i}", None)
    mark.location = (x, y, z)
    bpy.context.scene.collection.objects.link(mark)

# The land behind: no trees in the hamlet, woods and a treeline beyond it, and the ridges closing that end too.
in_village = lambda ob: VILLAGE[0] < ob.location.y < VILLAGE[1] and abs(ob.location.x - road_x(ob.location.y)) < 18
cleared = [t for t in trees + rocks if in_village(t) or v.blocked(t.location.x, t.location.y, 0.8)]
trees, rocks = [t for t in trees if t not in cleared], [r for r in rocks if r not in cleared]
for ob in cleared:
    bpy.data.objects.remove(ob)
gy = Y_BACK + 12
while gy < Y0 + 10:
    gx = -X_HALF + 10
    while gx < X_HALF - 10:
        x, y = gx + back.uniform(-1.8, 1.8), gy + back.uniform(-1.8, 1.8)
        gx += CELL_T
        if (abs(x - road_x(y)) < 6 or (VILLAGE[0] - 6 < y and abs(x - road_x(y)) < 24)
                or any(abs(x - fx) < 7 and abs(y - fy) < 7 for fx, fy in farms)):
            continue
        f = forest(x, y)
        if back.random() < (f - 0.42) * 2.4:
            place(any_tree(f, back), x, y, 3.5 + 3.5 * f + back.uniform(-0.6, 0.6), rng=back)
    gy += CELL_T
x = -X_HALF
while x < X_HALF:
    for row in range(2):
        place(any_tree(rng=back), x + back.uniform(-1.5, 1.5), Y_BACK + 12 + row * 6 + back.uniform(-2, 2), back.uniform(6, 9),
              rng=back)
    x += back.uniform(3, 5)


# Signs by the road, where a chapter comes in: each a slab on a plinth, its name in raised letters.
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"  # Blender's own font where it's missing
font = bpy.data.fonts.load(FONT) if os.path.exists(FONT) else None


def letters(text, width, x, z, front, mat):
    """Raised letters on a slab's front (at local y = front, facing -y): `width` wide, from x, baseline at z."""
    cu = bpy.data.curves.new(text, "FONT")
    cu.body, cu.extrude, cu.resolution_u = text, 0.012, 3  # coarse curves: the letters are small on screen
    if font:
        cu.font = font
    ob = bpy.data.objects.new(text, cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.convert(target="MESH")
    ob = bpy.context.active_object
    ob.select_set(False)
    k = width / ob.dimensions.x
    ob.scale = (k, k, 1)
    ob.rotation_euler = (math.pi / 2, 0, 0)  # face -y
    ob.location = (x, front - 0.012, z)
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    return ob


def along(d):
    """The road's centre d along it from where he starts (as the web walks it, lowpoly/path.ts), and its heading."""
    for (x0, y0), (x1, y1) in zip(PATH, PATH[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        if d <= seg:
            return x0 + (x1 - x0) * d / seg, y0 + (y1 - y0) * d / seg, math.atan2(x1 - x0, y1 - y0)
        d -= seg
    return (*PATH[-1], 0.0)


def road_gap(px, py):
    """How far a point is from the road's centre line (its lead behind the start included)."""
    best = math.inf
    for (x0, y0), (x1, y1) in zip(ROAD, ROAD[1:]):
        dx, dy = x1 - x0, y1 - y0
        t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(px - x0 - t * dx, py - y0 - t * dy))
    return best


ROAD_CLEAR = PATH_W / 2 + 0.6  # no part of a sign comes closer to the road's centre than this


SIGN_SPOTS = []  # where the signs stand, for the meadow to keep clear


def stand(pieces, name, d, side, back):
    """Joins a sign's pieces and stands it d along the road, `back` from its edge on his right (side 1) or left (-1),
    its face turned toward him as he walks up; nothing grows in front of it or through it. He covers 14 a screen."""
    global trees, rocks
    sign = c.join(pieces, name)
    rx, ry, heading = along(d)
    x, y = rx + math.cos(heading) * side * (PATH_W / 2 + back), ry - math.sin(heading) * side * (PATH_W / 2 + back)
    sign.rotation_euler.z = -heading - side * 0.5
    sign.location = (x, y, ground_z(x, y))
    bpy.ops.object.select_all(action="DESELECT")
    sign.select_set(True)
    bpy.context.view_layer.objects.active = sign
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    sign.select_set(False)
    # Turned toward him, its near end swings toward the road, and the road curves: step it back until it's clear.
    out = Vector((math.cos(heading) * side, -math.sin(heading) * side, 0))
    for _ in range(40):
        short = ROAD_CLEAR - min(road_gap(v.co.x, v.co.y) for v in sign.data.vertices)
        if short <= 0:
            break
        for v in sign.data.vertices:
            v.co += out * (short + 0.05)
        x, y = x + out.x * (short + 0.05), y + out.y * (short + 0.05)
    assert min(road_gap(v.co.x, v.co.y) for v in sign.data.vertices) >= ROAD_CLEAR, f"{name} stands in the road"
    c.tone(sign)
    # The lettering keeps its full tone whichever way the sign faces the sun; the web's light alone shades it.
    col = sign.data.color_attributes["Col"]
    bright = {sign.data.materials.find(n) for n in ("letters", "sign_green")}
    for poly in sign.data.polygons:
        if poly.material_index in bright:
            for li in poly.loop_indices:
                col.data[li].color = (1, 1, 1, 1)
    near = {o for o in trees + rocks if (o.location.x - x) ** 2 + (o.location.y - y) ** 2 < 7 ** 2}  # a set: the meadow's thousands
    trees, rocks = [t for t in trees if t not in near], [r for r in rocks if r not in near]
    for ob in near:
        bpy.data.objects.remove(ob)
    SIGN_SPOTS.append((x, y))
    return x, y, -heading - side * 0.5  # where it stands, and its turn


def slab_on_plinth(h, w, t, mat, plinth_mat):
    slab = c.primitive("primitive_cube_add", mat, size=1, location=(0, 0, 0.2 + h / 2))
    slab.scale = (w, t, h)
    bpy.context.view_layer.objects.active = slab
    bpy.ops.object.transform_apply(scale=True)
    plinth = c.primitive("primitive_cube_add", plinth_mat, size=1, location=(0.15 * w / 5, 0, 0.1))
    plinth.scale = (w * 1.17, t + 0.6, 0.3)
    bpy.context.view_layer.objects.active = plinth
    bpy.ops.object.transform_apply(scale=True)  # so the bevel is the same width on every edge
    return c.bevel(slab, 0.015), c.bevel(plinth, 0.015)


# The University of Minho's sign, as at the entrance of Campus de Gualtar (art/references/uminho): a long red slab on
# a low concrete plinth, the emblem's six rays cut right through it at its left end, the name in raised silver letters.
# It stands on his right just ahead of where the BSc chapter comes in: he's 7 in when it shows, and passes it at 21.
SIGN_H = 1.2  # a little under his height
SIGN_W, SIGN_T = 4.2 * SIGN_H, 0.25  # 4.2 times as wide as tall, as in the frontal photo
slab, plinth = slab_on_plinth(SIGN_H, SIGN_W, SIGN_T, M["sign"], M["rock"])
# The emblem's rays, measured in slab heights from its centre (0.12 of the width in, halfway up): (angle from
# straight up, inner and outer radius). A short ray up, a long one down, long ones rising to each side, short ones
# falling.
RAYS = [(0, 0.17, 0.34), (180, 0.05, 0.35), (-66, 0.04, 0.41), (66, 0.04, 0.41), (-115, 0.18, 0.40), (115, 0.18, 0.40)]
ex, ez = -SIGN_W / 2 + 0.12 * SIGN_W, 0.2 + SIGN_H / 2
for ang, r0, r1 in RAYS:
    a = math.radians(ang)
    mid, length = (r0 + r1) / 2 * SIGN_H, (r1 - r0) * SIGN_H
    # A ray: a cylinder through the slab, squashed into a long, narrow, leaf-shaped slot along its angle.
    cut = c.primitive("primitive_cylinder_add", M["trunk"], vertices=16, radius=0.5, depth=1,
                      location=(ex + math.sin(a) * mid, 0, ez + math.cos(a) * mid), rotation=(math.pi / 2, a, 0))
    cut.scale = (0.078 * SIGN_H, length, SIGN_T * 3)
    mod = slab.modifiers.new("ray", "BOOLEAN")
    mod.operation, mod.object, mod.solver, mod.material_mode = "DIFFERENCE", cut, "EXACT", "TRANSFER"
    bpy.context.view_layer.objects.active = slab
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(cut)
# Each line: its text, its width as a share of the slab's, and its baseline as a share of the height from the top.
pieces = [slab, plinth] + [
    letters(text, width * SIGN_W, -SIGN_W / 2 + 0.314 * SIGN_W, 0.2 + SIGN_H * (1 - baseline), -SIGN_T / 2, M["letters"])
    for text, width, baseline in (("Universidade do Minho", 0.62, 0.31), ("University of Minho", 0.365, 0.55),
                                  ("Campus de Gualtar - Braga", 0.29, 0.79))]
stand(pieces, "uminho_sign", 21, 1, 4.5)

# Deloitte's, like its office signs: a black slab on a dark plinth, the wordmark in bold white letters and its green
# dot. It stands on his left a screen into the Deloitte chapter (which comes in at 21), so he walks up to it as it does.
DEL_H, DEL_W, DEL_T = 1.2, 3.8, 0.25
slab, plinth = slab_on_plinth(DEL_H, DEL_W, DEL_T, M["sign_dark"], M["trunk"])
word = letters("Deloitte", 0.66 * DEL_W, 0, 0, -DEL_T / 2, M["letters"])
h, w = word.dimensions.y * word.scale.x, word.dimensions.x * word.scale.x  # its height and width, once fitted
r = 0.2 * h  # the dot: round, sitting on the baseline just past the last letter
x0 = -(w + 0.35 * r + 2 * r) / 2  # the wordmark and its dot, centred
word.location = (x0, -DEL_T / 2 - 0.012, 0.2 + DEL_H / 2 - h / 2)
dot = c.primitive("primitive_cylinder_add", M["sign_green"], vertices=20, radius=r, depth=0.03,
                  location=(x0 + w + 0.35 * r + r, -DEL_T / 2 - 0.015, 0.2 + DEL_H / 2 - h / 2 + r),
                  rotation=(math.pi / 2, 0, 0))
stand([slab, plinth, word, dot], "deloitte_sign", 35, -1, 3.5)


def prism(outline, front, depth, mat):
    """A flat convex shape raised `depth` off a slab's front (at local y = front), from its outline in the slab's x/z."""
    import bmesh
    n = len(outline)
    verts = [(x, front - depth, z) for x, z in outline] + [(x, front, z) for x, z in outline]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)]
    ob = c.mesh("mark", verts, faces, [mat])
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)  # outward, whichever way the outline runs
    bm.to_mesh(ob.data)
    bm.free()
    return ob


# Jönköping University's, in its brand (art/references/jonkoping-university, public/ju-mark.png): a magenta slab,
# the white "j" mark at its left, traced from the logo, and the name in white capitals. The mark is two halves of a
# U with a slit between them, the right one taller, each with its outer bottom corner rounded right off, and a
# slanted tab above the right one: the j's dot. It stands on his right a screen and a half into the MSc chapter (which
# comes in at 63), a Swedish flag flying beside it.
JU_H, JU_W, JU_T = 1.2, 4.4, 0.25
slab, plinth = slab_on_plinth(JU_H, JU_W, JU_T, M["ju"], M["rock"])
QUARTER = [k * math.pi / 16 for k in range(9)]
# In the logo's pixels (y down; the mark spans x 45-117, y 34-126).
MARK = [
    [(78, 72), (45, 72)] + [(78 - 33 * math.cos(t), 93 + 33 * math.sin(t)) for t in QUARTER],  # left half
    [(117, 56), (84, 56)] + [(84 + 33 * math.sin(t), 93 + 33 * math.cos(t)) for t in QUARTER],  # right half
    [(117, 34), (84, 40), (84, 50), (117, 50)],  # the dot, its top slanting up to the right
]
u = 0.72 * JU_H / 92  # a logo pixel, in metres: the mark stands 0.72 of the slab tall
mx, mz = -JU_W / 2 + 0.42, 0.2 + 0.14 * JU_H  # the mark's left edge and foot
pieces = [slab, plinth] + [prism([(mx + (x - 45) * u, mz + (126 - y) * u) for x, y in pts], -JU_T / 2, 0.02, M["letters"])
                           for pts in MARK]
for text, baseline in (("JÖNKÖPING", 0.42), ("UNIVERSITY", 0.72)):
    pieces.append(letters(text, 0.56 * JU_W, mx + 72 * u + 0.3, 0.2 + JU_H * (1 - baseline), -JU_T / 2, M["letters"]))
# The sun there (diorama/shots.ts) is behind him, so it lights the face.
jx, jy, jyaw = stand(pieces, "ju_sign", 84, 1, 3.0)

# The Swedish flag: blue with a yellow Nordic cross (5:2:9 along, 4:2:4 up), on a white pole with a gold ball, just
# past the sign's far end, flying away from the road and rippling a little. Two sheets back to back, so it shows from
# both sides.
FLAG_L, FLAG_H, POLE = 1.8, 1.125, 6.5
xs = sorted({k / 14 for k in range(15)} | {5 / 16, 7 / 16})
zs = [0, 0.4, 0.6, 1]
verts, faces, mats = [], [], []
for sheet, off in ((0, -0.006), (1, 0.006)):
    k = len(verts)
    for x in xs:
        for z in zs:
            verts.append((x * FLAG_L, off + 0.12 * math.sin(x * 7) * x, POLE - 0.15 - (1 - z) * FLAG_H))
    for i in range(len(xs) - 1):
        for j in range(len(zs) - 1):
            a, b = k + i * len(zs) + j, k + (i + 1) * len(zs) + j
            faces.append((a, b, b + 1, a + 1) if sheet else (a, a + 1, b + 1, b))
            mid_x, mid_z = (xs[i] + xs[i + 1]) / 2, (zs[j] + zs[j + 1]) / 2
            mats.append(1 if 5 / 16 < mid_x < 7 / 16 or 0.4 < mid_z < 0.6 else 0)
flag = c.mesh("flag", verts, faces, [M["flag_blue"], M["flag_yellow"]], mats)
pole = c.primitive("primitive_cylinder_add", M["wall"], vertices=10, radius=0.05, depth=POLE, location=(0, 0, POLE / 2))
ball = c.primitive("primitive_ico_sphere_add", M["flag_yellow"], subdivisions=1, radius=0.1, location=(0, 0, POLE + 0.05))
flagpole = c.join([flag, pole, ball], "flag")
ox, oy = JU_W / 2 + 1.0, 0.4  # from the sign's middle, in its own frame
fx, fy = jx + ox * math.cos(jyaw) - oy * math.sin(jyaw), jy + ox * math.sin(jyaw) + oy * math.cos(jyaw)
flagpole.location = (fx, fy, ground_z(fx, fy) - 0.1)
flagpole.rotation_euler.z = jyaw  # the cloth runs out from the pole, away from the road
c.tone(flagpole)

# Effektify's, in its brand (public/logos/effektify.png): a white slab with its black mark, traced from the logo, and
# the name in black. The mark is three slanted blocks: one on the left falling to the right, two on the right rising,
# one above the other. It stands on his left a little into the Effektify chapter (which comes in at 105).
EF_H, EF_W, EF_T = 1.2, 3.9, 0.25
slab, plinth = slab_on_plinth(EF_H, EF_W, EF_T, M["letters"], M["rock"])  # the signs' clean white, not whitewash
EF_MARK = [  # in the logo's pixels (y down; the mark spans x 40-118, y 28-131)
    [(40, 57), (78, 72), (78, 102), (40, 87)],
    [(78, 45), (118, 28), (118, 58), (78, 74)],
    [(78, 101), (118, 85), (118, 115), (78, 131)],
]
u = 0.7 * EF_H / 103  # a logo pixel, in metres: the mark stands 0.7 of the slab tall
mx, mz = -EF_W / 2 + 0.3, 0.2 + 0.15 * EF_H  # the mark's left edge and foot
pieces = [slab, plinth] + [prism([(mx + (x - 40) * u, mz + (131 - y) * u) for x, y in pts], -EF_T / 2, 0.02,
                                 M["sign_dark"]) for pts in EF_MARK]
pieces.append(letters("effektify", 0.58 * EF_W, mx + 78 * u + 0.3, 0.2 + EF_H * 0.38, -EF_T / 2, M["sign_dark"]))
stand(pieces, "effektify_sign", 115, -1, 3.0)

# Last of all, the meadow and the mountains with their forest: they add tens of thousands of objects, and every
# Blender operation after them crawls (a sign's bevel took 13 s), so nothing else is built after them.
# The meadow alive (art/references/upgrade-path-*.png): grass tufts, wildflowers in drifts of one kind and small
# stones, densest by the road and thinning out across the fields; pebbles on the road and, through the village, flat
# stones along its verges. Their own random stream, so everything placed before keeps its place.
meadow = random.Random(31)
gy = Y_BACK + 12
while gy < Y1 - 12:
    gx = -45.0
    while gx < 45.0:
        y = gy + meadow.uniform(-0.7, 0.7)
        x = road_x(y) + gx + meadow.uniform(-0.5, 0.5)
        gx += 1.1 if abs(gx) < 12 else 1.6  # closer together by the road
        off = abs(x - road_x(y)) - PATH_W / 2
        if off < 0.15 or v.blocked(x, y):  # in the hamlet, round its houses, gardens, square and stalls
            continue
        if any((x - qx) ** 2 + (y - qy) ** 2 < 4.5 ** 2 for qx, qy in SIGN_SPOTS):
            continue  # nothing grows through a sign
        if meadow.random() > 0.98 - 0.7 * min(off / 30, 1.0):
            continue
        k = meadow.random()
        if k < 0.55:
            trees.append(place(GRASS, x, y, meadow.uniform(0.3, 0.7), "grass", rng=meadow))
        elif k < 0.97:
            drift = fbm(x / 3.5, y / 3.5, 41.0)  # small drifts, mixed in view; the noise sits near 0, so split there
            kind = FLOWERS[0 if drift < -0.1 else 1 if drift < 0.1 else 2]
            trees.append(place([kind], x, y, meadow.uniform(0.28, 0.45), "flowers", rng=meadow))
        else:
            rocks.append(place(STONES, x, y, meadow.uniform(0.12, 0.3), "rocks", rng=meadow))
    gy += 1.6
for pt, n, dist in ROAD_SAMPLES:
    for _ in range(2):
        u = meadow.uniform(-1.15, 1.15)
        if abs(u) > 0.25 and meadow.random() < 0.5:  # not on the grassy strip
            ob = place(STONES, pt.x + n.x * u, pt.y + n.y * u, meadow.uniform(0.05, 0.12), "pebbles", rng=meadow)
            ob.location.z = 0.035  # on the road, not the ground under it
            rocks.append(ob)
    if VILLAGE[0] < pt.y < VILLAGE[1]:
        for side in (-1, 1):
            if meadow.random() < 0.25:
                u = side * meadow.uniform(1.45, 1.85)
                ob = place(STONES, pt.x + n.x * u, pt.y + n.y * u, meadow.uniform(0.25, 0.4), "rocks", rng=meadow)
                ob.scale.z *= 0.35  # flat, laid along the verge
                ob.location.z = 0.0
                rocks.append(ob)


def camp_point(x, z):
    """A point in his camp's own frame (the site's axes, +z toward the road), in Blender's: src/about/camp.ts's
    campSpot (157 along the road, 7.5 off its left side) and campToWorld."""
    pts = [(x, -y) for x, y in c.read_path()]  # the site's (x, z)
    lengths = [0.0]
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        lengths.append(lengths[-1] + math.hypot(x1 - x0, z1 - z0))

    def at(d):  # path.ts's positionAt
        i = 1
        while i < len(lengths) - 1 and lengths[i] < d:
            i += 1
        t = min(max((d - lengths[i - 1]) / (lengths[i] - lengths[i - 1]), 0.0), 1.0)
        (x0, z0), (x1, z1) = pts[i - 1], pts[i]
        return x0 + (x1 - x0) * t, z0 + (z1 - z0) * t

    (wx, wz), (ax, az), (bx, bz) = at(157), at(154), at(160)
    h = math.atan2(-(bx - ax), -(bz - az))
    sx, sz, yaw = wx - math.cos(h) * 7.5, wz + math.sin(h) * 7.5, h + math.pi / 2
    return sx + x * math.cos(yaw) + z * math.sin(yaw), -(sz - x * math.sin(yaw) + z * math.cos(yaw))


# Nothing of the meadow grows through his camp (Eduardo, 2026-11-15): its trodden earth (tools/blender/lowpoly/camp.py's
# EARTH, 2.4 round, a little more at its ragged rim) and the lean-to behind it. Cleared after the sowing, so every other
# tuft keeps its place.
clear = [(camp_point(0.5, 0.3), 2.8), (camp_point(0.4, -2.0), 2.4),  # its earth; behind it, the lean-to's ground
         (camp_point(1.7, 2.2), 0.75), (camp_point(2.7, 1.5), 0.75), (camp_point(2.3, 2.6), 0.45)]  # shirts and ball, at its rim
assert all(5 < abs(x - path_x(y)) < 10 for (x, y), _ in clear[:1]), "the camp should lie a few metres off the road"
camped = {o for o in trees + rocks if any((o.location.x - x) ** 2 + (o.location.y - y) ** 2 < r ** 2
                                          for (x, y), r in clear)}
trees, rocks = [t for t in trees if t not in camped], [r for r in rocks if r not in camped]
for ob in camped:
    bpy.data.objects.remove(ob)

# Mountains, after art/references/upgrade-path-{ahead,behind}.png: a real range on each side of the walk, not a row of
# peaks. Terrain from noise in three bands that the haze (diorama/toon.ts) separates: rolling foothills, a slate middle
# range and tall massifs behind, all crests and gullies (ridged noise, its domain warped so ridges branch and bend),
# cut into irregular low-poly facets. Each facet is forest ground, rock or snow by its height and steepness, the snow
# broken into streaks and patches; a conifer forest covers the foothills and lower flanks, up to a treeline.
FOREST, ROCK_MID, ROCK_FAR, SNOW = range(4)  # material indices
MTN_X, MTN_D, MTN_CELL = 560, 380, 4.5  # half its width, its depth from the ridge line, its grid (m)


def ridged(x, y, z, octaves=6):
    """Ridged multifractal, 0 to about 1: sharp crests where the noise crosses zero, and gullies between them."""
    v, a, f, w = 0.0, 0.55, 1.0, 1.0
    for i in range(octaves):
        n = (1 - abs(noise.noise(Vector((x * f, y * f, z + i * 5.3))))) ** 2 * w
        w = min(max(n * 1.8, 0.0), 1.0)
        v += n * a
        a, f = a * 0.5, f * 2.1
    return v


def bump(d, at, width):
    return math.exp(-((d - at) / width) ** 2)


# Per side: the middle range and the high one (how deep, how wide a band, how tall), and the massifs along x that
# lift the high range: (centre x, width, lift). Behind, one big massif stands over the church, as in the reference;
# ahead, the range is closer and bigger, as in the other, and rises as he walks toward it.
RANGES = {
    1: ((120, 50, 60), (260, 95, 80), [(-260, 160, 0.9), (60, 140, 1.0), (330, 170, 0.85)]),
    -1: ((130, 55, 62), (320, 110, 100), [(-30, 170, 1.0), (-330, 150, 0.65), (280, 160, 0.75)]),
}


def mountain_z(x, d, side, seed):
    """The range's height at x and depth d past its ridge line."""
    (m_at, m_w, m_h), (h_at, h_w, h_h), massifs = RANGES[side]
    wx = x + 45 * fbm(x / 210, d / 210, seed + 11)  # warped, so the ridges branch and bend
    wd = d + 35 * fbm(x / 210 + 5.0, d / 210, seed + 12)
    lift = 0.45 + sum(a * math.exp(-((x - cx) / w) ** 2) for cx, w, a in massifs)
    foot = (0.55 + 0.45 * fbm(x / 80, d / 80, seed)) * 24 * min(max((d + 15) / 40, 0.0), 1.0) - 4
    mid = bump(d, m_at, m_w) * ridged(wx / 140, wd / 140, seed + 1) ** 1.2 * m_h * (0.7 + 0.3 * lift)
    high = bump(d, h_at, h_w) * ridged(wx / 210, wd / 210, seed + 2) ** 1.3 * h_h * lift
    return max(foot, mid, high)


verts, faces, mats = [], [], []
for side, line, seed in ((1, Y1 + 10, 1.0), (-1, Y_BACK - 10, 21.0)):  # ahead of the walk, and behind its start
    jitter = random.Random(int(seed))
    cols, rows = int(2 * MTN_X / MTN_CELL) + 1, int(MTN_D / MTN_CELL) + 1
    k0 = len(verts)
    for j in range(rows):
        for i in range(cols):
            x = -MTN_X + i * MTN_CELL + jitter.uniform(-0.35, 0.35) * MTN_CELL
            d = -15 + j * MTN_CELL + (jitter.uniform(-0.35, 0.35) * MTN_CELL if 0 < j < rows - 1 else 0)
            verts.append((x, line + side * d, mountain_z(x, d, side, seed)))
    for j in range(rows - 1):
        for i in range(cols - 1):
            a, b = k0 + j * cols + i, k0 + (j + 1) * cols + i
            quad = [(a, a + 1, b + 1), (a, b + 1, b)] if side > 0 else [(a, b + 1, a + 1), (a, b, b + 1)]
            faces.extend(quad)  # facing up either way
            mats.extend([0, 0])
mountains = c.mesh("mountains", verts, faces, [M["ridge_near"], M["ridge_mid"], M["ridge_far"], M["snow"]], mats)
# Irregular facets, as low-poly art cuts them: the grid collapsed where the land is plain, kept where it breaks.
mod = mountains.modifiers.new("facets", "DECIMATE")
mod.ratio, mod.use_collapse_triangulate = 0.4, True
bpy.context.view_layer.objects.active = mountains
bpy.ops.object.modifier_apply(modifier=mod.name)


def depth_of(y):
    return (y - (Y1 + 10)) if y > 0 else ((Y_BACK - 10) - y)


woods = []  # forest faces, for the conifers
for poly in mountains.data.polygons:
    cx, cy, cz = poly.center
    d, up = depth_of(cy), poly.normal.z
    snowline = 70 + 15 * fbm(cx / 120, cy / 120, 5.0)
    # Snow where it's high, more where the slope eases, broken by rock ribs into broad fields (finer noise speckled it).
    snowy = (cz - snowline) / 28 + (up - 0.65) * 1.2 + fbm(cx / 45, cy / 45, 13.0) * 0.5
    treeline = 42 + 12 * fbm(cx / 70, cy / 70, 7.0)
    if snowy > 0:
        poly.material_index = SNOW
    elif cz < treeline and up > 0.55:
        poly.material_index = FOREST
        woods.append(poly.index)
    else:
        mid_at, high_at = RANGES[1 if cy > 0 else -1][0][0], RANGES[1 if cy > 0 else -1][1][0]
        poly.material_index = ROCK_MID if d < (mid_at + high_at) / 2 else ROCK_FAR
# Light comes from the web's sun, smoothly per facet (diorama/toon.ts), so no baked tone: one shared colour lets the
# facets share their corners in the file (a random tone per facet split them, 3.7 MB).
c.tone(mountains, fixed=lambda poly: 1.0)

# The conifer forest: a six-sided cone, toned darker than the ground it stands on, scattered over the forest faces about
# one to every 28 m², small, so it reads as a carpet of trees at that distance, and drawn as GPU instances. On the foothills' material, so the mountains' haze takes it too.
cone = c.mesh("conifer", [(0, 0, 1)] + [(0.34 * math.cos(k * math.tau / 6), 0.34 * math.sin(k * math.tau / 6), 0)
                                         for k in range(6)], [(0, 1 + k, 1 + (k + 1) % 6) for k in range(6)],
              [M["ridge_near"]])
c.tone(cone, fixed=lambda poly: 0.55 + 0.08 * (poly.index % 3))
cone.hide_render = True
bpy.context.scene.collection.objects.unlink(cone)
pines = bpy.data.objects.new("mountain_forest", None)
bpy.context.scene.collection.objects.link(pines)
grow = random.Random(17)
mv = mountains.data.vertices
for i in woods:
    poly = mountains.data.polygons[i]
    if poly.normal.z < 0.7:
        continue  # not on the steep faces: they'd stand out in the air
    a, b, c3 = (mv[v].co for v in poly.vertices[:3])
    for _ in range(int(poly.area / 28 + grow.random())):
        u, v = grow.random(), grow.random()
        if u + v > 1:
            u, v = 1 - u, 1 - v
        at = a + (b - a) * u + (c3 - a) * v
        ob = cone.copy()  # shares the cone's mesh
        ob.hide_render = False
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = pines
        h = grow.uniform(5, 8)
        ob.location = (at.x, at.y, at.z - 0.6)
        ob.scale = (h, h, h)
print("MOUNTAINS", len(mountains.data.polygons), "facets,", len(pines.children), "conifers", flush=True)

# Drawn unlit with baked tones: normals and UVs would only add weight.
c.export(c.out_path(), export_normals=False, export_texcoords=False, export_gpu_instances=True)
