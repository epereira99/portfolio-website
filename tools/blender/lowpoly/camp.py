"""blender -b -P tools/blender/lowpoly/camp.py -- public/models/camp.glb

His camp by the road near the journey's end, as modelled geometry after art/references/campfire-art.png; the site
places it and brings it to life (src/about/Campfire.tsx). Built in the camp's own frame, in Blender's axes: he sits at
the origin, x runs to the right as the camp's camera sees it, -y toward the road and the camera, z up; the glTF export
turns that into the site's frame (x, z, -y).

Every part lands on a named node: the scenery all on one, each flame tongue on its own so the site can lick it up and
down. Colours are fixed, for the journey's last light, the only light the camp is ever seen in; the soft shadow of
joints, corners and contacts is baked into them, as in the village (village.py). Unlit parts (flames, embers, glowing
cracks) carry their own colour, base to tip, in the vertex colours over a white material, and take no shadow.
"""

import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, os.path.dirname(__file__))
import common as c  # noqa: E402
import village as v  # noqa: E402

FIRE = (1.15, -0.95)  # where the fire burns (Campfire.tsx had it at [1.15, 0, 0.95])
GROUND = 0.012  # the camp's earth, a little over the meadow; what lies on it lies at this height

# sRGB, for the sunset palette (src/journey/lowpoly/daylight.ts, personal); each part tints its own shade of these.
COLOURS = {
    "stone": "#9b9894",
    "bark": "#5e4331",
    "wood": "#d6b083",  # cut ends and split faces
    "char": "#2c2623",
    "ash": "#b3aca5",
    "earth": "#6b5640",
    "iron": "#34302e",
    "steel": "#9aa0a6",
    "leaf": "#c58a45",
    "grass": "#77803f",
    "moss": "#6d7a39",
    "cloth": "#776a5f",  # the lean-to's canvas: a warm grey-brown, as its model sheet's (art/references/tent.png)
    "canvas": "#8f7f5c",  # the bedroll and the backpack
    "leather": "#5c3f2b",
    "rope": "#b39a6b",
    "enamel": "#ece6dc",
    "cabinet": "#7a5a3a",  # the TV's wood, as Campfire.tsx had it
    "plastic": "#2a2622",
    "board": "#2b7a9a",  # the snowboard, as Campfire.tsx had it
    "shirt": "#f2f0ea",  # the shirts and the ball: white, their greens and blacks tints of it
    "screen": "#cfe3ff",  # unlit: the TV's snow, which the site paints live
    "glow": "#ffffff",  # unlit: its colour is in the vertex colours
}
UNLIT = ("glow", "screen")
SOFT = ("sporting", "kit")  # nodes of smooth cloth: no faceted tone, a lighter soft shadow (build())
LEAVES = [(0.82, 0.68, 0.48), (0.72, 0.5, 0.34), (0.8, 0.56, 0.36), (0.6, 0.42, 0.3)]  # dry yellow to brown


def linear(*srgb):
    """A colour picked by eye (sRGB) as the vertex colours hold it: linear light, as Blender's .color and the glTF's
    COLOR_0 both are."""
    return tuple(ch ** 2.2 for ch in srgb)


GREEN, BLACK = linear(0.13, 0.43, 0.24), linear(0.1, 0.1, 0.1)  # Sporting's green and the kit's black, on white
FONT = "/System/Library/Fonts/Supplemental/Arial Black.ttf"  # the kit's lettering, as the site drew it

parts = []  # (node, verts, faces, mats, tints, shades, closed): camp frame; mats, tints per face; shades per point
ORIGINS = {}  # node -> its pivot, where the site turns and scales it from
UVS = {}  # node -> (camp-frame point -> (u, v)): the TV's screen, which the site paints its snow on


def add(node, geom, mat, tint=1.0, shade=None, closed=True):
    """A part on a node. mat and tint: for all its faces, or a list, one per face; shade: None or one per point (a
    number or an RGB), multiplied in after the tone. Open parts (closed=False) keep the facing they're drawn with."""
    verts, faces = geom
    mats = mat if isinstance(mat, list) else [mat] * len(faces)
    tints = tint if isinstance(tint, list) else [tint] * len(faces)
    tints = [t if isinstance(t, tuple) else (t, t, t) for t in tints]
    parts.append((node, [tuple(p) for p in verts], [tuple(f) for f in faces], mats, tints, shade, closed))


def placed(geom, at=(0.0, 0.0, 0.0), turn=(0.0, 0.0, 0.0), scale=1.0):
    """Geometry turned (Euler XYZ: tilt about x, then y, then a turn about z), scaled, and moved to at."""
    verts, faces = geom
    m = Matrix.Translation(at) @ Euler(turn).to_matrix().to_4x4() @ Matrix.Scale(scale, 4)
    return [tuple(m @ Vector(p)) for p in verts], faces


def centre(verts, face):
    return sum((Vector(verts[i]) for i in face), Vector()) / len(face)


def outward(geom, middle):
    """An open shell's faces each turned to face away from middle (a panel of the ball, say), since only a closed
    part has its facing worked out for it."""
    verts, faces = geom
    out = []
    for f in faces:
        a, b, d = (Vector(verts[i]) for i in f[:3])
        out.append(f if (b - a).cross(d - a).dot(centre(verts, f) - Vector(middle)) >= 0 else tuple(reversed(f)))
    return verts, out


def three_placed(geom, at, turn):
    """Geometry drawn in the site's axes (y up), turned as three.js turns an object (Euler XYZ: about z first, then y,
    then x) and moved to at, in the site's axes too; brought into Blender's, (x, -z, y)."""
    m = Matrix.Rotation(turn[0], 3, "X") @ Matrix.Rotation(turn[1], 3, "Y") @ Matrix.Rotation(turn[2], 3, "Z")
    out = []
    for p in geom[0]:
        q = m @ Vector(p) + Vector(at)
        out.append((q.x, -q.z, q.y))
    return out, geom[1]


# Shapes ---------------------------------------------------------------------------------------------------------------

def lathe(profile, seg=12):
    """A round thing turned on a lathe: profile is (radius, height) from the bottom up; a radius of 0 closes it."""
    verts, rings = [], []
    for r, z in profile:
        if r < 1e-6:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, z))
        else:
            rings.append(list(range(len(verts), len(verts) + seg)))
            verts += [(r * math.cos(math.tau * k / seg), r * math.sin(math.tau * k / seg), z) for k in range(seg)]
    faces = []
    for a, b in zip(rings, rings[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            faces += [(a[0], b[(k + 1) % seg], b[k]) for k in range(seg)]
        elif len(b) == 1:
            faces += [(a[k], a[(k + 1) % seg], b[0]) for k in range(seg)]
        else:
            faces += [(a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]) for k in range(seg)]
    return verts, faces


def tube(points, radii, sides=6, caps=True):
    """A tube swept along points (a spout, a handle, a twig), radii one per point or one for all."""
    pts = [Vector(p) for p in points]
    n = len(pts)
    radii = list(radii) if isinstance(radii, (list, tuple)) else [radii] * n
    t0 = (pts[1] - pts[0]).normalized()
    u = t0.cross(Vector((0, 0, 1)) if abs(t0.z) < 0.9 else Vector((1, 0, 0))).normalized()
    verts = []
    for i in range(n):
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        u = (u - t * u.dot(t)).normalized()  # carried along, so the tube never twists
        w = t.cross(u)
        verts += [tuple(pts[i] + (u * math.cos(math.tau * k / sides) + w * math.sin(math.tau * k / sides)) * radii[i])
                  for k in range(sides)]
    faces = [(i * sides + k, i * sides + (k + 1) % sides, (i + 1) * sides + (k + 1) % sides, (i + 1) * sides + k)
             for i in range(n - 1) for k in range(sides)]
    if caps:
        faces += [tuple(range(sides - 1, -1, -1)), tuple((n - 1) * sides + k for k in range(sides))]
    return verts, faces


def icosphere(subdiv=2):
    """A unit ball of even triangles (an icosahedron, each face split in four subdiv times): no seams or poles, so a
    stone made from it shows no stripes."""
    p = (1 + 5 ** 0.5) / 2
    verts = [Vector(q).normalized() for q in ((-1, p, 0), (1, p, 0), (-1, -p, 0), (1, -p, 0), (0, -1, p), (0, 1, p),
                                              (0, -1, -p), (0, 1, -p), (p, 0, -1), (p, 0, 1), (-p, 0, -1), (-p, 0, 1))]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
             (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
             (8, 6, 7), (9, 8, 1)]
    for _ in range(subdiv):
        mids, split = {}, []

        def mid(a, b):
            if (min(a, b), max(a, b)) not in mids:
                mids[min(a, b), max(a, b)] = len(verts)
                verts.append(((verts[a] + verts[b]) / 2).normalized())
            return mids[min(a, b), max(a, b)]

        for a, b, d in faces:
            ab, bd, da = mid(a, b), mid(b, d), mid(d, a)
            split += [(a, ab, da), (b, bd, ab), (d, da, bd), (ab, bd, da)]
        faces = split
    return [tuple(q) for q in verts], faces


def pebble(rng, rx, ry, rz, subdiv=2, rough=0.12, seat=0.45):
    """A rounded stone, faceted: a ball pushed out and in by a few broad lumps, so no two are alike, its underside
    flattened seat of the way up from the bottom, where it beds into the ground."""
    verts, faces = icosphere(subdiv)
    lumps = [(Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))).normalized() * rng.uniform(1.5, 3.2),
              rng.uniform(0, math.tau), rng.uniform(0.4, 1.0)) for _ in range(4)]
    out = []
    for p in verts:
        d = Vector(p)
        k = (1 + rough * sum(a * math.sin(d.dot(f) + ph) for f, ph, a in lumps) / 2) * rng.uniform(0.985, 1.015)
        out.append((p[0] * rx * k, p[1] * ry * k, max(p[2] * rz * k, -rz * (1 - seat))))
    return out, faces


def tile(corners, out, thick, gap, rng):
    """A scale on a surface (a flake of char on a log): the quad's corners drawn in toward its middle by about gap, a
    share of its size, each by its own amount so no two cracks run true; raised thick along out, its top drawn in
    further so its edges slope."""
    mid = sum(corners, Vector()) / len(corners)
    bottom = [mid + (p - mid) * (1 - gap * rng.uniform(0.5, 1.5)) for p in corners]
    top = [mid + (b - mid) * (1 - gap * rng.uniform(0.5, 1.0)) + out * thick * rng.uniform(0.7, 1.2) for b in bottom]
    return [tuple(q) for q in bottom + top], [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6),
                                             (3, 0, 4, 7)]


def speckled(rng, tint, faces, spread=0.06):
    """One tint per face, each a little off the next, so a surface reads as grained rather than flat."""
    return [tuple(ch * rng.uniform(1 - spread, 1.0) for ch in tint) for _ in faces]


def bark_tint(rng):
    s = rng.uniform(0.78, 1.0)
    return s, s * rng.uniform(0.94, 1.0), s * rng.uniform(0.88, 1.0)


def glow_tint(rng, heat=1.0):
    """An ember's colour: deep red-orange when it smoulders (heat 0), bright orange-yellow at its hottest (1)."""
    h = min(max(heat * rng.uniform(0.7, 1.15), 0.0), 1.0)
    return linear(1.0, 0.3 + 0.5 * h, 0.06 + 0.24 * h)


# Wood -----------------------------------------------------------------------------------------------------------------

def section(rng, r, kind="round", sides=16):
    """A log's cross-section round its pith (the origin), counter-clockwise: [(x, y, kind of the edge on to the next
    point)]. round: bark all round, in ridges and furrows; half: split down the middle, a half-round of bark over the
    flat split face; quarter: a wedge, a quarter-round of bark between two split faces that meet at the pith."""
    def bark(a, k):  # ridges and furrows by turns, each its own depth
        rr = r * (rng.uniform(1.0, 1.09) if k % 2 else rng.uniform(0.86, 0.96))
        return rr * math.cos(a), rr * math.sin(a), "bark"

    if kind == "round":
        return [bark(math.tau * k / sides, k) for k in range(sides)]
    if kind == "half":
        n = sides // 2
        return ([(r, 0.0, "bark")] + [bark(math.pi * k / n, k) for k in range(1, n)] + [(-r, 0.0, "split")]
                + [(-r + 2 * r * j / 4, 0.0, "split") for j in range(1, 4)])
    n = sides // 4 + 1
    return ([(r, 0.0, "bark")] + [bark(math.pi / 2 * k / n, k) for k in range(1, n)]
            + [(0.0, r, "split"), (0.0, r * 2 / 3, "split"), (0.0, r / 3, "split"), (0.0, 0.0, "split"),
               (r / 3, 0.0, "split"), (r * 2 / 3, 0.0, "split")])


def log(node, rng, p0, p1, r, kind="round", cut=(True, True), burnt=0.0, glow=0.0, bow=None, taper=1.0):
    """A log from p0 to p1, r its radius, kind its section (section()). Its bark in ridges and furrows that zigzag into
    plates down its length, each plate its own brown; its split faces pale, streaked with grain along it. Each end sawn
    (growth rings round the pith inside a rim of bark) or, if not cut, burnt to a glowing stump. burnt: the share of
    its length, from p1, the fire has charred: there it is black, cracked into flakes of char that lift off it, and
    glows in the cracks where it's hot (more of it toward p1, the more so the higher glow, 0 to 1). bow: how far its
    middle bends off the straight (a branch); taper: its radius at p1, as a share of r."""
    p0, p1 = Vector(p0), Vector(p1)
    axis = p1 - p0
    t = axis.normalized()
    u = t.cross(Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))).normalized()
    w = t.cross(u)
    roll = rng.uniform(0, math.tau)
    u, w = u * math.cos(roll) + w * math.sin(roll), w * math.cos(roll) - u * math.sin(roll)
    sec = section(rng, r, kind)
    n = len(sec)
    mx, my = sum(p[0] for p in sec) / n, sum(p[1] for p in sec) / n  # the section's middle: char shrinks toward it
    n_len = max(3, round(axis.length / 0.05))
    i_char = n_len - max(1, round(n_len * burnt)) if burnt else n_len + 1  # the first ring the fire has charred
    grain = [rng.uniform(0.8, 1.0) for _ in range(n)]
    verts = []
    for i in range(n_len + 1):
        at = p0 + axis * (i / n_len) + (Vector(bow) * math.sin(math.pi * i / n_len) if bow else Vector())
        zig = (i % 2 - 0.5) * 0.2 * math.tau / n if kind == "round" and 0 < i < n_len else 0.0
        thin = 1 + (taper - 1) * i / n_len
        for x, y, edge in sec:
            x, y = x * thin, y * thin
            if i >= i_char:
                x, y = mx + (x - mx) * 0.88, my + (y - my) * 0.88
            turn = zig + (rng.uniform(-0.15, 0.15) * math.tau / n if zig else 0.0)  # plates of bark, no two alike
            x, y = x * math.cos(turn) - y * math.sin(turn), x * math.sin(turn) + y * math.cos(turn)
            j = rng.uniform(0.97, 1.03) if edge == "bark" else 1.0
            verts.append(tuple(at + (u * x + w * y) * j))
    faces, mats, tints, flakes = [], [], [], []

    def put(face, mat, tint):
        faces.append(face)
        mats.append(mat)
        tints.append(tint)

    middle = p0 + u * mx + w * my
    for i in range(n_len):
        heat = (i + 0.5 - i_char) / (n_len - i_char) if i >= i_char else -1.0
        streak = rng.uniform(0.92, 1.0)
        for k in range(n):
            q = (i * n + k, i * n + (k + 1) % n, (i + 1) * n + (k + 1) % n, (i + 1) * n + k)
            if heat < 0:
                if sec[k][2] == "bark":
                    dark = rng.uniform(0.62, 0.8) if rng.random() < 0.3 else 1.0
                    put(q, "bark", tuple(ch * dark for ch in bark_tint(rng)))
                else:
                    put(q, "wood", tuple(ch * grain[k] * streak for ch in (1.0, 0.95, 0.88)))
                continue
            hot = rng.random() < glow * (0.35 + 0.65 * heat)
            put(q, "glow" if hot else "char", glow_tint(rng, 0.2 * heat) if hot else 0.5)
    # The flakes of char over the burnt part: two rings long, each column a ring out of step with the next, as char
    # cracks, in staggered blocks; now and then one gone, burnt through, toward the hot end.
    if burnt:
        for k in range(n):
            i = i_char
            while i < n_len:
                i1 = min(i + (1 if i == i_char and k % 2 else 2), n_len)
                heat = (i - i_char) / (n_len - i_char)
                if rng.random() >= 0.12 * heat:
                    corners = [Vector(verts[j]) for j in (i * n + k, i * n + (k + 1) % n, i1 * n + (k + 1) % n,
                                                          i1 * n + k)]
                    mid = sum(corners, Vector()) / 4
                    out = (corners[1] - corners[0]).cross(corners[3] - corners[0]).normalized()
                    if out.dot(mid - (middle + t * (mid - middle).dot(t))) < 0:
                        out = -out
                    flakes.append(tile(corners, out, rng.uniform(0.004, 0.009), 0.1, rng))
                i = i1
    for i_end, at_end, sawn in ((0, p0, cut[0]), (n_len, p1, cut[1])):
        burning = not sawn or i_end >= i_char
        about = Vector((mx, my)) if burning else Vector((0.0, 0.0))  # growth rings centre on the pith
        pivot = at_end + u * about.x + w * about.y
        recess = -t * (0.005 if i_end else -0.005)  # the face sits a little inside the rim of bark
        prev = [i_end * n + k for k in range(n)]
        for j, f in enumerate((0.88, 0.76, 0.64, 0.52, 0.4, 0.28, 0.16)):
            ring = list(range(len(verts), len(verts) + n))
            verts += [tuple(pivot + recess + (Vector(verts[q]) - pivot) * f) for q in prev]
            for k in range(n):
                quad = (prev[k], prev[(k + 1) % n], ring[(k + 1) % n], ring[k])
                if burning:
                    hot = j >= 2 and rng.random() < 0.8
                    put(quad, "glow" if hot else "char", glow_tint(rng, 0.4 + 0.1 * j) if hot else rng.uniform(0.6, 0.9))
                elif j == 0 and sec[k][2] == "bark":
                    put(quad, "bark", 0.62)
                else:
                    put(quad, "wood", (1.0, 0.96, 0.9) if j % 2 else (0.8, 0.71, 0.6))
            prev = ring
        put(tuple(prev), "glow" if burning else "wood", glow_tint(rng, 1.0) if burning else (0.6, 0.48, 0.38))
    add(node, (verts, faces), mats, tints)
    for flake in flakes:
        ashen = rng.random() < 0.14
        add(node, flake, "ash" if ashen else "char", rng.uniform(0.5, 0.7) if ashen else rng.uniform(0.55, 1.0))


# The fire -------------------------------------------------------------------------------------------------------------

def ring_of_stones(node, rng, x, y, r=0.66):
    """Rounded stones laid touching round the fire, each its own size and speckled grey, sooted black on the side
    facing the flames; now and then a small stone wedged into the gap behind two of them."""
    a0 = rng.uniform(0, math.tau)
    a = a0
    while a < a0 + math.tau - 0.12:
        rx = rng.uniform(0.11, 0.165)
        if a + 2 * rx * 0.9 / r > a0 + math.tau + 0.05:  # the last stone, sized to close the ring
            rx = max(0.08, (a0 + math.tau - a) * r / 1.8)
        step = 2 * rx * 0.9 / r
        ma = a + step / 2
        ry, rz = rx * rng.uniform(0.75, 0.92), rx * rng.uniform(0.7, 0.85)
        rr = r + rng.uniform(-0.02, 0.03)
        mid = Vector((x + rr * math.cos(ma), y + rr * math.sin(ma), GROUND + rz * 0.45))
        geom = placed(pebble(rng, rx, ry, rz, subdiv=3), mid,
                      (rng.uniform(-0.12, 0.12), rng.uniform(-0.12, 0.12), ma + math.pi / 2 + rng.uniform(-0.25, 0.25)))
        tint = v.stone_tint(rng)
        inward = Vector((-math.cos(ma), -math.sin(ma), 0.0))
        tints = []
        for f in geom[1]:
            out = (centre(geom[0], f) - mid).normalized()
            soot = 1.0 - 0.75 * max(0.0, out.dot(inward)) * (0.45 + 0.55 * max(0.0, out.z))
            tints.append(tuple(ch * soot * rng.uniform(0.95, 1.0) for ch in tint))
        add(node, geom, "stone", tints)
        if rng.random() < 0.6:
            ga, gr = a + step, rng.uniform(0.035, 0.055)
            add(node, placed(pebble(rng, gr, gr * 0.85, gr * 0.7), (x + (r + 0.1) * math.cos(ga),
                                                                   y + (r + 0.1) * math.sin(ga), GROUND + gr * 0.3),
                             (0.0, 0.0, rng.uniform(0, math.tau))), "stone", v.stone_tint(rng))
        a += step


def bed_height(x, y, at):
    """The ash bed's top at a point at from the fire's middle (x, y)."""
    d = (Vector(at[:2]) - Vector((x, y))).length
    return GROUND + 0.085 * max(0.0, 1 - (d / 0.42) ** 2)


def ember_bed(node, rng, x, y):
    """The fire's bed: a low mound of grey ash, smouldering red in its middle and patched with charcoal; coals heaped
    on it, glowing on their sides under a crust of white ash or black char; sticks of charcoal glowing at their broken
    ends; flakes of white ash, some blown out past the stones."""
    mound = placed(pebble(rng, 0.42, 0.4, 0.085, subdiv=3, rough=0.2), (x, y, GROUND))
    mats, tints = [], []
    for f in mound[1]:
        p = centre(mound[0], f)
        d = (p.xy - Vector((x, y))).length
        blot = math.sin(p.x * 23 + 1.3) * math.sin(p.y * 19 + 0.4) + 0.5 * math.sin((p.x + p.y) * 31)  # smooth patches
        if d < 0.17 + 0.03 * blot:  # its smouldering heart
            mats.append("glow")
            tints.append(glow_tint(rng, 0.3 * (1 - d / 0.2)))
        elif blot > 0.7:  # patches of charcoal
            mats.append("char")
            tints.append(rng.uniform(0.7, 0.8))
        else:  # grey near the fire, paler out toward the stones
            mats.append("ash")
            tints.append(min(1.0, (0.6 + 0.3 * d / 0.42 + 0.05 * blot) * rng.uniform(0.97, 1.0)))
    add(node, mound, mats, tints)
    for _ in range(48):
        a, d = rng.uniform(0, math.tau), 0.32 * math.sqrt(rng.random())
        s = rng.uniform(0.025, 0.06)
        at = Vector((x + d * math.cos(a), y + d * math.sin(a), 0.0))
        at.z = bed_height(x, y, at) + s * 0.2
        geom = placed(v.cbox(-s, s, -s * 0.7, s * 0.7, -s * 0.5, s * 0.5, s * 0.25, rng, s * 0.3), at,
                      (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), rng.uniform(0, math.pi)))
        heat = max(0.0, 1.0 - d / 0.24)
        hot = heat > 0 and rng.random() < 0.9
        mats, tints = [], []
        for f in geom[1]:
            up = (centre(geom[0], f) - at).normalized().z > 0.55
            if up and rng.random() < (0.55 if hot else 0.3):
                mats.append("ash")
                tints.append(rng.uniform(0.75, 1.0))
            elif hot and not up:
                mats.append("glow")
                tints.append(glow_tint(rng, heat))
            else:
                mats.append("char")
                tints.append(rng.uniform(0.65, 1.0))
        add(node, geom, mats, tints)
    for _ in range(7):
        a, d, h = rng.uniform(0, math.tau), rng.uniform(0.05, 0.3), rng.uniform(0, math.tau)
        length, rad = rng.uniform(0.08, 0.16), rng.uniform(0.012, 0.02)
        p = Vector((x + d * math.cos(a), y + d * math.sin(a), 0.0))
        p.z = bed_height(x, y, p) + rad * 0.6
        q = p + Vector((math.cos(h), math.sin(h), rng.uniform(-0.1, 0.1))) * length
        geom = tube([p, p.lerp(q, 0.5) + Vector((0, 0, rng.uniform(-0.005, 0.01))), q], rad, sides=5)
        add(node, geom, ["char"] * 10 + ["glow", "char"], [rng.uniform(0.6, 0.9) for _ in range(10)]
            + [glow_tint(rng, 0.6), 0.7])
    for _ in range(30):
        a, d, s = rng.uniform(0, math.tau), rng.uniform(0.0, 0.8), rng.uniform(0.008, 0.02)
        p = (x + d * math.cos(a), y + d * math.sin(a))
        add(node, placed(v.cbox(-s, s, -s * 0.7, s * 0.7, 0.0, 0.004, 0.0015), (*p, bed_height(x, y, p) + 0.001),
                         (0.0, 0.0, rng.uniform(0, math.pi))), "ash", rng.uniform(0.85, 1.0))


def kindling(node, rng, x, y):
    """The fire's logs, leaning together in a cone over the embers, some round, some split or quartered so their pale
    split faces show: their feet sawn, their tops charred black, flaking, and glowing through the cracks. Returns each
    log's (foot, top, radius), for the flames that lick up them."""
    logs = []
    for k, (kind, r) in enumerate((("round", 0.08), ("half", 0.1), ("round", 0.075), ("quarter", 0.115),
                                   ("round", 0.085), ("half", 0.095))):
        a = math.tau * (k + rng.uniform(-0.15, 0.15)) / 6 + 0.3
        foot = (x + 0.44 * math.cos(a), y + 0.44 * math.sin(a), GROUND + r * 0.8)
        top = (x + 0.06 * math.cos(a + 0.9), y + 0.06 * math.sin(a + 0.9), GROUND + rng.uniform(0.48, 0.58))
        log(node, rng, foot, top, r, kind, cut=(True, False), burnt=0.5, glow=0.5)
        logs.append((foot, top, r))
    return logs


FLAME = {  # base, middle and tip colours of the three kinds of tongue
    "outer": ((1.0, 0.62, 0.16), (1.0, 0.44, 0.08), (0.92, 0.25, 0.05)),
    "mid": ((1.0, 0.88, 0.42), (1.0, 0.64, 0.15), (1.0, 0.44, 0.08)),
    "core": ((1.0, 0.97, 0.78), (1.0, 0.9, 0.5), (1.0, 0.8, 0.3)),
}


def tongue(h, r, bend, twist, flat=0.85, seg=12, rings=16):
    """A flame's tongue, its base at the origin: a fat teardrop round a spine that leans a little one way and then
    curls over the other way (toward +x) at its tip, its section flattened a little and twisting as it rises. Also each
    point's height, 0 to 1, for its colour."""
    verts = [(0.0, 0.0, -0.02)]
    for i in range(1, rings):
        t = i / rings
        rr = r * math.sin(math.pi * (0.3 + 0.7 * t)) ** 0.5 * (1 - t ** 1.5) ** 0.6
        cx, sp = bend * (t ** 2.5 - 0.25 * math.sin(math.pi * t)), twist * t
        for k in range(seg):
            px, py = rr * math.cos(math.tau * k / seg), rr * flat * math.sin(math.tau * k / seg)
            verts.append((cx + px * math.cos(sp) - py * math.sin(sp), px * math.sin(sp) + py * math.cos(sp), h * t))
    verts.append((bend, 0.0, h))
    top = len(verts) - 1
    faces = [(0, 1 + (k + 1) % seg, 1 + k) for k in range(seg)]
    for i in range(rings - 2):
        r0, r1 = 1 + i * seg, 1 + (i + 1) * seg
        faces += [(r0 + k, r0 + (k + 1) % seg, r1 + (k + 1) % seg, r1 + k) for k in range(seg)]
    last = 1 + (rings - 2) * seg
    faces += [(last + k, last + (k + 1) % seg, top) for k in range(seg)]
    return (verts, faces), [max(p[2], 0.0) / h for p in verts]


def gradient(stops, t):
    a, b, s = (stops[0], stops[1], t * 2) if t < 0.5 else (stops[1], stops[2], t * 2 - 1)
    return tuple(p + (q - p) * s for p, q in zip(a, b))


def flames(rng, x, y, logs, base=GROUND + 0.07):
    """The flames: a crown of orange tongues leaning out round taller yellow ones, one tall body in the middle, a pale
    heart low down on the road's side, and small flames licking up the burning logs. Each on a node of its own
    (flame_0, flame_1, ...), pivoting at its base, for the site to set licking."""
    tongues = []  # (kind, base point, height, radius, lean, heading)

    def crown(kind, count, d, heights, r, lean, spin=0.0):
        for k in range(count):
            a = spin + math.tau * k / count + rng.uniform(-0.2, 0.2)
            tongues.append((kind, (x + d * math.cos(a), y + d * math.sin(a), base), rng.uniform(*heights), r, lean, a))

    crown("outer", 7, 0.12, (0.45, 0.62), 0.15, 0.2)
    crown("mid", 4, 0.05, (0.6, 0.78), 0.14, 0.1, 0.4)
    tongues.append(("mid", (x, y, base), 0.95, 0.19, 0.0, rng.uniform(0, math.tau)))
    for s in (-1.0, 0.15, 1.0):  # toward the road and the camera
        a = -math.pi / 2 + s * 0.5
        tongues.append(("core", (x + 0.1 * math.cos(a), y + 0.1 * math.sin(a), base), rng.uniform(0.3, 0.42), 0.1,
                        0.08, a))
    for k, (foot, top, r) in enumerate(logs[:5]):
        p = Vector(foot).lerp(Vector(top), rng.uniform(0.55, 0.7))
        tongues.append(("outer" if k % 2 else "mid", (p.x, p.y, p.z + r * 0.7), rng.uniform(0.12, 0.2),
                        rng.uniform(0.045, 0.06), 0.0, rng.uniform(0, math.tau)))
    for k, (kind, at, h, r, lean, a) in enumerate(tongues):
        geom, heights = tongue(h, r, h * rng.uniform(0.18, 0.32), rng.uniform(-1.2, 1.2))
        node = f"flame_{k}"
        ORIGINS[node] = at
        add(node, placed(geom, at, (0.0, lean, a)), "glow", 1.0, [linear(*gradient(FLAME[kind], s)) for s in heights])


def kettle(node, rng, x, y, z, turn):
    """A soot-blackened iron kettle: a squat body with a bead round its belly, a lid with a turned knob, a curved
    spout, and a wire handle in two lugs, with a wooden grip at the top."""
    body = lathe([(0.0, 0.0), (0.075, 0.0), (0.1, 0.006), (0.115, 0.02), (0.124, 0.042), (0.127, 0.066),
                  (0.124, 0.088), (0.114, 0.108), (0.097, 0.126), (0.078, 0.139), (0.066, 0.146), (0.064, 0.152),
                  (0.0, 0.152)], seg=20)
    bead = tube([(0.128 * math.cos(math.tau * k / 24), 0.128 * math.sin(math.tau * k / 24), 0.064) for k in range(25)],
                0.0045, sides=5, caps=False)
    lid = lathe([(0.0, 0.15), (0.067, 0.15), (0.069, 0.155), (0.06, 0.16), (0.045, 0.171), (0.025, 0.179),
                 (0.012, 0.181), (0.0, 0.181)], seg=20)
    knob = lathe([(0.0, 0.18), (0.009, 0.18), (0.012, 0.188), (0.021, 0.194), (0.022, 0.2), (0.016, 0.206),
                  (0.0, 0.207)], seg=12)
    spout = tube([(0.095, 0.0, 0.045), (0.135, 0.0, 0.06), (0.168, 0.0, 0.09), (0.19, 0.0, 0.122), (0.205, 0.0, 0.145),
                  (0.214, 0.0, 0.156)], [0.028, 0.022, 0.017, 0.014, 0.0125, 0.0135], sides=10)
    lugs = [v.cbox(-0.012, 0.012, s * 0.068 - 0.006, s * 0.068 + 0.006, 0.136, 0.162, 0.003) for s in (-1, 1)]
    arc = [(0.0, -0.072 * math.cos(math.pi * k / 12), 0.155 + 0.115 * math.sin(math.pi * k / 12)) for k in range(13)]
    for geom in [body, bead, lid, knob, spout, tube(arc, 0.0045, sides=6)] + lugs:
        g = placed(geom, (x, y, z), (0.0, 0.0, turn))
        add(node, g, "iron", [(0.5 + 0.5 * min(max((centre(g[0], f).z - z) / 0.2, 0.0), 1.0)) * rng.uniform(0.93, 1.0)
                              for f in g[1]])
    add(node, placed(tube(arc[4:9], 0.011, sides=8), (x, y, z), (0.0, 0.0, turn)), "wood", (0.5, 0.38, 0.27))


def twig(rng, x, y, length):
    """A fallen twig: a thin, kinked stick tapering to its tip, with one short fork."""
    h = rng.uniform(0, math.tau)
    d, r = Vector((math.cos(h), math.sin(h), 0.0)), rng.uniform(0.006, 0.01)
    side = Vector((-d.y, d.x, 0.0))
    p0, kink = Vector((x, y, GROUND + r)), side * rng.uniform(-0.02, 0.02)
    fork_at = p0 + d * length * rng.uniform(0.3, 0.6) + kink * 0.6
    fd = (d + side * rng.choice((-1, 1)) * 0.8).normalized()
    return [tube([p0, p0 + d * length * 0.5 + kink, p0 + d * length], [r, r * 0.85, r * 0.6], sides=5),
            tube([fork_at, fork_at + fd * length * rng.uniform(0.25, 0.4)], [r * 0.7, r * 0.45], sides=5)]


def leaf(rng, x, y):
    """A fallen leaf, curled up a little along its middle."""
    s = rng.uniform(0.7, 1.2)
    outline = [(0.0, 0.0), (0.028, 0.022), (0.042, 0.05), (0.034, 0.08), (0.0, 0.105), (-0.034, 0.08), (-0.042, 0.05),
               (-0.028, 0.022)]
    verts = [(0.0, 0.05 * s, 0.01)] + [(px * s, py * s, 0.004 + 0.006 * (1 - abs(px) / 0.042)) for px, py in outline]
    return placed((verts, [(0, 1 + k, 1 + (k + 1) % 8) for k in range(8)]), (x, y, GROUND),
                  (0.0, 0.0, rng.uniform(0, math.tau)))


def litter(node, rng, x, y, inner, outer):
    """What lies round a fire: flakes of charcoal, smudges of ash, pebbles, twigs and fallen leaves; none of it on
    anything else that stands there (free())."""
    def spot(lo, hi):
        a, d = rng.uniform(0, math.tau), rng.uniform(lo, hi)
        return x + d * math.cos(a), y + d * math.sin(a)

    for _ in range(40):
        (px, py), s = spot(inner, outer), rng.uniform(0.012, 0.03)
        chip = placed(v.cbox(-s, s, -s * 0.6, s * 0.6, 0.0, s * 0.5, s * 0.25, rng, s * 0.3), (px, py, GROUND),
                      (0.0, 0.0, rng.uniform(0, math.pi)))
        if free(px, py, (x, y)):
            add(node, chip, "char", rng.uniform(0.7, 1.0))
    for _ in range(6):
        (px, py), sr, n = spot(inner, outer), rng.uniform(0.05, 0.1), 9
        rim = [(sr * rng.uniform(0.6, 1.0) * math.cos(math.tau * k / n), sr * rng.uniform(0.6, 1.0) *
                math.sin(math.tau * k / n), 0.0) for k in range(n)]
        if free(px, py, (x, y)):
            add(node, placed(([(0.0, 0.0, 0.001)] + rim, [(0, 1 + k, 1 + (k + 1) % n) for k in range(n)]),
                             (px, py, GROUND + 0.002)), "ash", rng.uniform(0.55, 0.75), closed=False)
    for _ in range(14):
        (px, py), s = spot(inner, outer * 1.4), rng.uniform(0.02, 0.045)
        stone = placed(pebble(rng, s, s * 0.8, s * 0.55, subdiv=1), (px, py, GROUND + s * 0.2))
        if free(px, py, (x, y)):
            add(node, stone, "stone", v.stone_tint(rng))
    for _ in range(6):
        (px, py) = spot(inner + 0.1, outer * 1.6)
        sticks = twig(rng, px, py, rng.uniform(0.14, 0.28))
        if free(px, py, (x, y)):
            for g in sticks:
                add(node, g, "bark", bark_tint(rng))
    for _ in range(10):
        (px, py) = spot(inner + 0.15, outer * 1.8)
        fallen = leaf(rng, px, py)
        if free(px, py, (x, y)):
            add(node, fallen, "leaf", rng.choice(LEAVES), closed=False)


def fire(x=FIRE[0], y=FIRE[1]):
    """The campfire, after the reference: charcoal, ash, twigs and leaves round it (the earth under it scorched, by
    earth()); a ring of stones; an ash bed of coals; six logs leaning together; the flames; a kettle on a flat stone at
    its edge."""
    rng = random.Random(7)
    litter("camp", rng, x, y, 0.8, 1.05)
    ring_of_stones("camp", rng, x, y)
    ember_bed("camp", rng, x, y)
    flames(rng, x, y, kindling("camp", rng, x, y))
    sx, sy = x + 0.94, y - 0.16  # the flat stone, at the ring's right, and the kettle on it
    slab = pebble(rng, 0.21, 0.17, 0.06, subdiv=3, rough=0.1)
    slab = ([(p[0], p[1], min(p[2], 0.03)) for p in slab[0]], slab[1])  # its top worn flat
    add("camp", placed(slab, (sx, sy, GROUND + 0.02), (0.0, 0.0, 0.4)), "stone", speckled(rng, v.stone_tint(rng), slab[1]))
    kettle("camp", rng, sx, sy, GROUND + 0.05, -0.25)  # its spout to the right, seen side on from the road


# The camp -------------------------------------------------------------------------------------------------------------
# Everything where Campfire.tsx had it, in Blender's axes (the site's x, -z).

EARTH = (0.5, -0.3, 2.4)  # the trodden earth the camp stands on: its middle and its radius
TENT = False  # the lean-to (lean_to()), set aside for now, to come back to (Eduardo, 2026-11-15)
POLE = (-1.15, 1.0)  # the lean-to's pole, at its foot; it leans 0.08 toward +x and stands 2.8 tall
POST = (1.75, 2.15)  # the lean-to's thin post, at its foot: at the camp's right end, behind the snowboard
STAKE = (2.12, 0.18)  # the short thick stake in front of the canvas's right edge
WOODPILE, STUMP, TV = (-1.85, 0.3, 0.4), (-1.25, -0.45), (-1.9, -1.3, 0.5)  # (x, y[, turn])
SNOWBOARD = ((2.3, 0.62, -1.1), (0.0, -0.3, -0.15))  # Campfire.tsx's place and turn for it, in the site's axes
SHIRTS = (("sporting", 1.7, -2.2, -0.3), ("kit", 2.7, -1.5, 0.35))  # (node, x, y, turn)
BALL = (2.3, -2.6, 0.17)  # (x, y, radius)
# Ground things stand on, so nothing strewn lands under them: (x, y, radius).
TAKEN = [(0.0, 0.05, 0.75), (0.0, -0.4, 0.4), (FIRE[0], FIRE[1], 1.1), (2.09, -1.11, 0.3), (-1.9, -1.3, 0.55),
         (-1.85, 0.3, 0.62), (-1.25, -0.45, 0.35), (1.7, -2.2, 0.55), (2.7, -1.5, 0.55), (2.3, -2.6, 0.25),
         (2.3, 1.1, 0.3), (-1.15, 1.0, 0.25), (-0.55, 1.1, 0.45), (0.5, 0.78, 0.35), (1.75, 2.15, 0.2),
         (2.12, 0.18, 0.2), (2.4, -0.05, 0.15), (-2.1, 1.7, 0.15), (2.3, 2.85, 0.15), (2.25, 0.62, 0.15),
         (-0.95, 2.72, 0.15), (0.7, 1.75, 0.15),  # the lean-to's posts and pegs
         *[(gx, gy, 0.45) for gx in (-0.55, 0.45) for gy in (0.8, 1.4)],  # its groundsheet
         (2.2, -1.85, 0.4)]  # the gap between the shirts: no grass there to shadow them


def free(x, y, but=None):
    """Whether (x, y) is clear of everything that stands in the camp (but the thing standing at but, if given)."""
    return all((x - tx) ** 2 + (y - ty) ** 2 > tr ** 2 for tx, ty, tr in TAKEN if (tx, ty) != but)


def grass_tint(rng):
    s = rng.uniform(0.72, 1.05)
    return min(1.0, s * rng.uniform(0.92, 1.05)), min(1.0, s), min(1.0, s * rng.uniform(0.85, 1.0))


def tuft(rng, x, y, h):
    """A tuft of grass: blades fanning out from a point, each a tapering strip that curves over as it rises, drawn on
    both of its sides."""
    out = []
    for _ in range(rng.randint(5, 8)):
        a, lean = rng.uniform(0, math.tau), rng.uniform(0.2, 0.6)
        hh, w = h * rng.uniform(0.55, 1.0), rng.uniform(0.012, 0.02)
        dx, dy = math.cos(a), math.sin(a)
        verts = []
        for j in range(4):
            t = j / 3
            off, half = lean * t * t * hh + 0.01, w * (1 - t * 0.95) / 2
            px, py = x + dx * off, y + dy * off
            verts += [(px + dy * half, py - dx * half, GROUND + hh * t), (px - dy * half, py + dx * half, GROUND + hh * t)]
        front = [(2 * j, 2 * j + 1, 2 * j + 3, 2 * j + 2) for j in range(3)]
        out += [(verts, front), (list(verts), [tuple(reversed(f)) for f in front])]
    return out


def earth(node, rng):
    """The camp's patch of trodden earth: a ragged round, a little uneven, dusty in places and darker where trodden,
    scorched black round the fire and fading out from it, its rim sloping down into the meadow; grass creeping in at
    the rim; pebbles, twigs and fallen leaves strewn over it."""
    cx, cy, big = EARTH
    fx, fy = FIRE
    ph = [rng.uniform(0, math.tau) for _ in range(6)]

    def rim(a):
        return big * (1 + 0.07 * math.sin(3 * a + ph[0]) + 0.05 * math.sin(5 * a + ph[1]) + 0.025 * math.sin(11 * a + ph[2]))

    def shade(x, y):
        dust = 0.9 + 0.06 * math.sin(x * 3.1 + ph[5]) * math.cos(y * 2.7 + ph[0]) + 0.04 * math.sin(x * 7.3 + y * 5.1)
        a = math.atan2(y - fy, x - fx)
        reach = 1.05 * (1 + 0.1 * math.sin(5 * a + ph[3]) + 0.06 * math.sin(9 * a + ph[4]))
        burnt = min(1.0, max(0.0, (math.hypot(x - fx, y - fy) / reach - 0.25) / 0.75)) ** 1.4
        return min(1.0, dust) * (0.28 + 0.72 * burnt)

    n, rings = 96, 20
    verts, shades = [(cx, cy, GROUND)], [shade(cx, cy)]
    for i in range(1, rings + 1):
        for k in range(n):
            a = math.tau * k / n
            x, y = cx + rim(a) * i / rings * math.cos(a), cy + rim(a) * i / rings * math.sin(a)
            verts.append((x, y, 0.0 if i == rings else GROUND + rng.uniform(-0.003, 0.003)))
            shades.append(shade(x, y))
    faces = [(0, 1 + k, 1 + (k + 1) % n) for k in range(n)]
    for i in range(rings - 1):
        a0, a1 = 1 + i * n, 1 + (i + 1) * n
        faces += [(a0 + k, a1 + k, a1 + (k + 1) % n, a0 + (k + 1) % n) for k in range(n)]
    add(node, (verts, faces), "earth", 1.0, shades, closed=False)
    for k in range(80):
        a = math.tau * (k + rng.uniform(-0.4, 0.4)) / 80
        rr = rim(a) * rng.uniform(0.9, 1.04)
        tx, ty = cx + rr * math.cos(a), cy + rr * math.sin(a)
        blades = tuft(rng, tx, ty, rng.uniform(0.12, 0.26))
        if free(tx, ty):
            for g in blades:
                add(node, g, "grass", grass_tint(rng), closed=False)
    strewn = 0
    while strewn < 48:
        a, d = rng.uniform(0, math.tau), big * 0.92 * math.sqrt(rng.random())
        x, y = cx + d * math.cos(a), cy + d * math.sin(a)
        if not free(x, y):
            continue
        strewn += 1
        kind = rng.random()
        if kind < 0.5:
            s = rng.uniform(0.02, 0.05)
            add(node, placed(pebble(rng, s, s * 0.8, s * 0.55, subdiv=1), (x, y, GROUND + s * 0.2)), "stone",
                v.stone_tint(rng))
        elif kind < 0.75:
            for g in twig(rng, x, y, rng.uniform(0.14, 0.3)):
                add(node, g, "bark", bark_tint(rng))
        else:
            add(node, leaf(rng, x, y), "leaf", rng.choice(LEAVES), closed=False)


def seat(node, rng):
    """The log he sits on: thick, its bark in plates, two knots, two branch stubs sawn off short, moss on its ends,
    pale sawn ends showing their rings; its top 26 cm up, where Campfire.tsx sits him (SIT)."""
    r, y = 0.135, 0.05
    z = GROUND + r - 0.012
    log(node, rng, (-0.56, y, z), (0.56, y, z), r)
    for sx, ang in ((-0.46, 2.1), (0.44, 0.95)):  # stubs, clear of where he sits
        d = Vector((0.0, math.cos(ang), math.sin(ang)))
        mid = Vector((sx, y, z))
        log(node, rng, mid + d * r * 0.6, mid + d * (r + 0.075), 0.03)
    for kx, kz in ((-0.16, 0.02), (0.22, -0.03)):  # knots on its front
        add(node, placed(pebble(rng, 0.024, 0.012, 0.02, subdiv=1), (kx, y - r * 0.98, z + kz)), "bark", 0.5)
    for mx in (-0.43, -0.36, 0.4, 0.47):  # moss on its ends
        add(node, placed(pebble(rng, rng.uniform(0.06, 0.09), 0.07, 0.016, subdiv=2, rough=0.3),
                         (mx, y + rng.uniform(-0.04, 0.03), z + r * 0.98)), "moss", grass_tint(rng))


def mug(node, rng, x, y, turn):
    """An enamel mug: white, rimmed in navy, a chip or two knocked out of it, its handle a loop."""
    body = lathe([(0.0, 0.0), (0.036, 0.0), (0.04, 0.004), (0.04, 0.084), (0.042, 0.088), (0.04, 0.092),
                  (0.035, 0.089), (0.034, 0.084), (0.034, 0.01), (0.0, 0.01)], seg=16)
    g = placed(body, (x, y, GROUND), (0.0, 0.0, turn))
    tints = []
    for f in g[1]:
        h = centre(g[0], f).z - GROUND
        tints.append((0.18, 0.24, 0.4) if h > 0.083 else (0.22, 0.22, 0.24) if rng.random() < 0.04 else 1.0)
    add(node, g, "enamel", tints)
    loop = [(0.038, 0.0, 0.072), (0.064, 0.0, 0.07), (0.074, 0.0, 0.05), (0.064, 0.0, 0.028), (0.038, 0.0, 0.024)]
    add(node, placed(tube(loop, 0.006, sides=6), (x, y, GROUND), (0.0, 0.0, turn)), "enamel", 0.95)


def stake(node, rng, at):
    """A wooden peg hammered into the ground, whittled pale, leaning back from its rope."""
    top = at + Vector((rng.uniform(-0.03, 0.03), rng.uniform(-0.03, 0.03), 0.22))
    add(node, tube([at - Vector((0, 0, 0.06)), at.lerp(top, 0.5), top], [0.012, 0.02, 0.022], sides=6), "wood",
        (0.72, 0.62, 0.5))


def dash(at, along, normal, length=0.018, width=0.003, height=0.0015):
    """A stitch: a tiny bar lying on a surface at at, along a direction on it."""
    a, n = along.normalized(), normal.normalized()
    s = n.cross(a)
    pts = [at + a * (i - 0.5) * length + s * (j - 0.5) * width + n * k * height for k in (0, 1) for j in (0, 1)
           for i in (0, 1)]
    return [tuple(p) for p in pts], [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (1, 3, 7, 5), (3, 2, 6, 7), (2, 0, 4, 6)]


def slab(surface, n, m, side, thick=0.006):
    """A sheet of cloth: surface(u, v) sampled on an n by m grid, thick (its back drawn behind it, against side: the
    side it shows, one direction or a function of (u, v)), its rim closed. Also the indices of its edge's points, for
    its hems, and of its first back point."""
    def at(i, j):
        return j * (n + 1) + i

    normal = side if callable(side) else (lambda u, v: side)
    verts = [tuple(surface(i / n, j / m)) for j in range(m + 1) for i in range(n + 1)]
    front = [(at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)) for j in range(m) for i in range(n)]
    k = len(verts)
    verts += [tuple(Vector(verts[at(i, j)]) - normal(i / n, j / m) * thick) for j in range(m + 1) for i in range(n + 1)]
    edge = [at(i, 0) for i in range(n + 1)] + [at(n, j) for j in range(1, m + 1)] + \
        [at(i, m) for i in range(n - 1, -1, -1)] + [at(0, j) for j in range(m - 1, -1, -1)]
    rim = [(p, q, k + q, k + p) for p, q in zip(edge, edge[1:])]
    return (verts, front + [tuple(k + q for q in reversed(f)) for f in front] + rim), set(edge), k


CAM = Vector((0.6, -7.6, 3.1))  # the camp's camera (src/about/camp.ts), whose side of a thing gets its detail


def sail(node, rng, a, b, c, d):
    """The lean-to's canvas, pitched as the reference pitches it (art/references/campfire-art.png): a square of heavy
    canvas with one corner (a) tied high on the pole, the next (b) tied to the shorter post across from it, the third
    (c) pegged to the ground in front of b and the last (d) pegged behind a; so it twists into a sail, folded along its
    diagonal from a to c. On one side of the fold it faces the camp in the light; on the other it shelters the bedroll
    and the backpack in its own shade. Heavy: sagging between its corners and in its middle, tension wrinkles fanning
    from its tied corners, its edges rolled into thick hems. A seam down the fold; hems and seam stitched; two patches
    on its shady side, stitched round and crossed at their corners; iron grommets at its corners. Returns its surface,
    (u from a's side to b's, v from its top edge down to its bottom) -> point."""
    ph = [rng.uniform(0, math.tau) for _ in range(5)]

    def base(u, v):  # folded along u = v (a to c) into two panels, each nearly flat, sagging between its edges
        if u >= v:  # the panel from the fold up to the post: a, b, c
            p, belly = a + (b - a) * (u - v) + (c - a) * v, 27 * v * (1 - u) * (u - v)
        else:  # the panel from the fold down to the ground behind the pole: a, c, d
            p, belly = a + (d - a) * (v - u) + (c - a) * u, 27 * u * (1 - v) * (v - u)
        p.z -= 0.13 * belly
        p.z -= 0.06 * math.sin(math.pi * u) * (1 - v) ** 3  # its top edge, sagging between the pole and the post
        return p

    def normal(u, v):
        e = 1e-3
        du = base(min(u + e, 1.0), v) - base(max(u - e, 0.0), v)
        dv = base(u, min(v + e, 1.0)) - base(u, max(v - e, 0.0))
        return du.cross(dv).normalized()

    def surface(u, v):
        ra, rc = math.hypot(u, v), math.hypot(1 - u, 1 - v)
        calm = min(1.0, abs(u - v) * 8) * math.sin(math.pi * u) * math.sin(math.pi * v)  # none at the fold or edges
        wrinkles = (0.014 * math.sin(math.atan2(v, u) * 14 + ph[0]) * math.exp(-ra * 3) * min(1.0, ra * 6)
                    + 0.014 * math.sin(math.atan2(1 - v, 1 - u) * 14 + ph[1]) * math.exp(-rc * 3) * min(1.0, rc * 6)
                    + 0.02 * math.sin(5 * u + 4 * v + ph[2])) * calm
        p = base(u, v) + normal(u, v) * wrinkles
        p.z = max(p.z, GROUND + 0.012)  # where it reaches the ground, it lies on it
        return p

    def facing(u, v):  # its normal on the side the camera sees there
        n = normal(u, v)
        return n if n.dot(CAM - surface(u, v)) > 0 else -n

    def skin(u, v):  # the face of the cloth the camera sees there: its front, or its back a thickness behind
        n = normal(u, v)
        return surface(u, v) if n.dot(CAM - surface(u, v)) > 0 else surface(u, v) - n * 0.006

    n_side = 56
    geom, edge, k = slab(surface, n_side, n_side, normal)
    tints = []
    for i, f in enumerate(geom[1]):
        c0 = centre(geom[0], f)
        wear = 0.84 + 0.1 * math.sin(c0.x * 4 + ph[3]) * math.cos(c0.y * 3 + c0.z * 2 + ph[4])
        if i < 2 * n_side * n_side:  # its faces: lit from the sky where they face up, in shade where they face down
            p0, p1, p3 = (Vector(geom[0][q]) for q in (f[0], f[1], f[3]))
            up = (p1 - p0).cross(p3 - p0).normalized().z  # as drawn: the front layer's way out, the back layer's too
            wear *= 0.3 + 0.65 * max(0.0, up)  # strong enough to hold against the low evening sun from the front
        tints.append(wear * (0.78 if any(q % k in edge for q in f) else 1.0) * rng.uniform(0.96, 1.0))
    add(node, geom, "cloth", tints)
    for line in ([(i / 40, 0.004) for i in range(41)], [(0.996, j / 40) for j in range(41)],
                 [(i / 40, 0.996) for i in range(41)], [(0.004, j / 40) for j in range(41)]):  # its rolled hems
        add(node, tube([surface(u, v) for u, v in line], 0.011, sides=6), "cloth", 0.78)

    def stitches(uvs, lift=0.0015):
        for (u0, v0), (u1, v1) in zip(uvs, uvs[1:]):
            p, q, um, vm = skin(u0, v0), skin(u1, v1), (u0 + u1) / 2, (v0 + v1) / 2
            n = facing(um, vm)
            add(node, dash((p + q) / 2 + n * lift, q - p, n), "rope", 0.95)

    m = 0.028
    for line in ([(i / 60, m) for i in range(61)], [(1 - m, j / 60) for j in range(61)],
                 [(i / 60, 1 - m) for i in range(61)], [(m, j / 60) for j in range(61)],
                 [(t / 60 + 0.012, t / 60) for t in range(59)], [(t / 60, t / 60 + 0.012) for t in range(59)]):
        stitches(line)
    for u0, u1, v0, v1 in ((0.13, 0.27, 0.45, 0.59), (0.56, 0.68, 0.36, 0.48)):  # two patches, one each side of the fold
        grid = [[(u0 + (u1 - u0) * i / 4, v0 + (v1 - v0) * j / 4) for j in range(5)] for i in range(5)]
        pv = [tuple(skin(u, v) + facing(u, v) * 0.003) for row in grid for u, v in row]
        pf = [(i * 5 + j, i * 5 + j + 1, (i + 1) * 5 + j + 1, (i + 1) * 5 + j) for i in range(4) for j in range(4)]
        mid_uv = ((u0 + u1) / 2, (v0 + v1) / 2)
        add(node, outward((pv, pf), skin(*mid_uv) - facing(*mid_uv) * 0.1), "cloth", 0.5, closed=False)
        ring = [grid[0][j] for j in range(5)] + [grid[i][4] for i in range(1, 5)] + \
            [grid[4][j] for j in range(3, -1, -1)] + [grid[i][0] for i in range(3, -1, -1)]
        stitches(ring, 0.0045)
        for cu, cv in ((u0, v0), (u1, v0), (u0, v1), (u1, v1)):  # a cross stitched at each corner
            su, sv = (0.012 if cu == u0 else -0.012), (0.012 if cv == v0 else -0.012)
            stitches([(cu, cv), (cu + su, cv + sv)], 0.0045)
            stitches([(cu + su, cv), (cu, cv + sv)], 0.0045)
    for u, v in ((0.015, 0.015), (0.985, 0.015), (0.985, 0.985), (0.015, 0.985), (0.55, 0.985)):  # grommets
        mid, n = skin(u, v), facing(u, v)
        along = (surface(min(u + 0.01, 1), v) - surface(max(u - 0.01, 0), v)).normalized()
        across = n.cross(along)
        ring = [mid + n * 0.004 + (along * math.cos(math.tau * t / 10) + across * math.sin(math.tau * t / 10)) * 0.012
                for t in range(11)]
        add(node, tube(ring, 0.0035, sides=4, caps=False), "iron", 0.9)
    return surface


def lantern(node, rng, hook):
    """A hurricane lantern hanging from hook: an iron tank, a glass globe glowing warm inside four wire guards, an iron
    cap, a wire bail."""
    at = hook - Vector((0.0, 0.0, 0.35))
    shapes = [(lathe([(0.0, 0.0), (0.066, 0.0), (0.07, 0.012), (0.066, 0.045), (0.05, 0.055), (0.0, 0.055)], 16), "iron"),
              (lathe([(0.0, 0.055), (0.042, 0.055), (0.056, 0.085), (0.06, 0.12), (0.052, 0.16), (0.03, 0.185),
                      (0.0, 0.188)], 16), "glow"),
              (lathe([(0.0, 0.182), (0.056, 0.182), (0.06, 0.192), (0.04, 0.215), (0.018, 0.226), (0.0, 0.228)], 16),
               "iron")]
    for k in range(4):
        a = math.tau * k / 4 + 0.4
        shapes.append((tube([(0.064 * math.cos(a), 0.064 * math.sin(a), 0.05), (0.07 * math.cos(a), 0.07 * math.sin(a), 0.12),
                             (0.058 * math.cos(a), 0.058 * math.sin(a), 0.186)], 0.0035, sides=4), "iron"))
    shapes.append((tube([(-0.062 * math.cos(math.pi * k / 10), 0.0, 0.2 + 0.15 * math.sin(math.pi * k / 10))
                         for k in range(11)], 0.003, sides=4), "iron"))
    for geom, mat in shapes:
        add(node, placed(geom, at), mat, linear(1.0, 0.86, 0.5) if mat == "glow" else rng.uniform(0.8, 1.0))


def branch_post(node, rng, foot, height, lean, r, bow):
    """A post cut from a crooked branch, standing on foot and leaning by lean (x, y) over its height; returns where its
    middle is h up it."""
    foot = Vector(foot)
    top = foot + Vector((lean[0], lean[1], height))
    bow = Vector(bow)
    log(node, rng, foot, top, r, bow=bow, taper=0.7)
    return lambda h: foot + (top - foot) * (h / height) + bow * math.sin(math.pi * h / height)


def lashing(node, rng, mid, r):
    """Rope lashed round a post at mid: three turns, a little apart."""
    for dz in (-0.03, 0.0, 0.03):
        add(node, tube([(mid.x + r * math.cos(math.tau * k / 12), mid.y + r * math.sin(math.tau * k / 12),
                         mid.z + dz + 0.006 * math.sin(math.tau * k / 12)) for k in range(13)], 0.008, sides=5,
                       caps=False), "rope", rng.uniform(0.85, 1.0))


def guy(node, rng, start, peg):
    """A guy rope from start down to a peg, sagging a little, and the peg."""
    knot = peg + Vector((0.0, 0.0, 0.15))
    add(node, tube([start, start.lerp(knot, 0.5) - Vector((0.0, 0.0, 0.03)), knot], 0.007, sides=5), "rope", 0.9)
    stake(node, rng, peg)


def lean_to(node, rng):
    """The lean-to behind him, pitched as its model sheet has it (art/references/tent.png, after campfire-art.png): a
    tall pole cut from a crooked branch (stubs where its twigs were, the lantern hanging from its top), a thin post
    further back across from it, and the canvas between them (sail()): tied high on the pole and to the post, pegged
    down at its two low corners and its bottom edge's middle, and lashed to a short thick stake in front of its right
    edge; guy ropes from the pole and the post out to pegs; under its shady side, his bedroll and backpack on a
    groundsheet."""
    pole = branch_post(node, rng, (*POLE, -0.05), 2.45, (math.sin(0.08) * 2.4, 0.0), 0.058, (0.09, -0.06, 0.0))
    for h, twig in ((1.0, Vector((0.1, -0.05, 0.08))), (1.35, Vector((0.08, 0.04, 0.12))), (0.7, Vector((-0.08, -0.04, 0.05)))):
        log(node, rng, pole(h), pole(h) + twig, 0.022)  # stubs where its twigs were
    lashing(node, rng, pole(2.25), 0.048)
    hook = Vector((-0.6, -0.75, 0.0)).normalized()  # the lantern hangs off its top, on the side away from the canvas
    add(node, tube([pole(2.23) + hook * 0.05, pole(2.15) + hook * 0.12, pole(2.05) + hook * 0.13], 0.006, sides=5),
        "rope", 0.9)
    lantern(node, rng, pole(2.05) + hook * 0.13)
    post = branch_post(node, rng, (*POST, -0.05), 1.85, (0.02, 0.0), 0.042, (-0.02, 0.02, 0.0))
    # As the reference has it (art/references/campfire-art.png): the backdrop to the whole camp, the fire and his log
    # in front of it, its fold running from the pole's top down behind his head to its low corner at the camp's
    # right end, behind the fire; its shady side over his bedroll and backpack (Eduardo, 2026-11-15).
    a, b = pole(2.25) + Vector((0.06, 0.02, 0.0)), post(1.68) + Vector((-0.04, 0.0, 0.0))
    c, d = Vector((1.95, 0.42, GROUND + 0.1)), Vector((-0.8, 2.45, GROUND + 0.08))  # d well back: a roof, not a wall
    surface = sail(node, rng, a, b, c, d)
    lashing(node, rng, post(1.68), 0.04)
    add(node, tube([pole(2.25) + Vector((0.05, 0.0, 0.0)), surface(0.015, 0.015)], 0.008, sides=5), "rope", 0.9)
    add(node, tube([post(1.68) + Vector((-0.04, 0.0, 0.0)), surface(0.985, 0.015)], 0.008, sides=5), "rope", 0.9)
    stump = Vector((*STAKE, 0.0))  # the short thick stake in front of its right edge, lashed to it
    log(node, rng, stump - Vector((0.0, 0.0, 0.05)), stump + Vector((0.0, 0.0, 0.85)), 0.065)
    lashing(node, rng, stump + Vector((0.0, 0.0, 0.74)), 0.07)
    add(node, tube([stump + Vector((0.06, 0.03, 0.74)), surface(0.99, 0.72)], 0.008, sides=5), "rope", 0.9)
    guy(node, rng, stump + Vector((0.05, -0.03, 0.72)), Vector((2.4, -0.05, 0.0)))
    guy(node, rng, pole(2.3), Vector((-2.1, 1.7, 0.0)))
    guy(node, rng, post(1.8), Vector((2.3, 2.85, 0.0)))
    for (u, v), peg in (((0.985, 0.985), (2.25, 0.62)), ((0.015, 0.985), (-0.95, 2.72)), ((0.55, 0.985), (0.7, 1.75))):
        guy(node, rng, surface(u, v) + Vector((0.0, 0.0, 0.01)), Vector((*peg, 0.0)))
    groundsheet(node, rng, (-1.05, 0.95), (0.55, 1.75))  # under its shady side

def groundsheet(node, rng, xs, ys):
    """A groundsheet under the lean-to, as the reference has one: canvas spread on the ground from xs[0] to xs[1] and
    ys[0] to ys[1], a little rumpled, its hems stitched; the canvas over it shades it (the baked soft shadow)."""
    ph = [rng.uniform(0, math.tau) for _ in range(3)]

    def surface(u, v):
        x, y = xs[0] + (xs[1] - xs[0]) * u, ys[0] + (ys[1] - ys[0]) * v
        rumple = 0.004 * math.sin(x * 9 + ph[0]) * math.cos(y * 7 + ph[1]) + 0.003 * math.sin((x + y) * 17 + ph[2])
        return Vector((x, y, GROUND + 0.008 + rumple))

    geom, edge, k = slab(surface, 30, 14, Vector((0.0, 0.0, 1.0)), 0.004)
    add(node, geom, "canvas", [(0.8, 0.8, 0.74) if any(q % k in edge for q in f) else (0.92, 0.92, 0.86)
                               for f in geom[1]])
    up = Vector((0.0, 0.0, 1.0))
    for line in ([(i / 40, 0.04) for i in range(41)], [(i / 40, 0.96) for i in range(41)],
                 [(0.02, j / 20) for j in range(21)], [(0.98, j / 20) for j in range(21)]):
        pts = [surface(u, v) for u, v in line]
        for p, q in zip(pts, pts[1:]):
            add(node, dash((p + q) / 2 + up * 0.001, q - p, up), "rope", 0.9)


def bedroll(node, rng, x, y, turn):
    """A bedroll, rolled tight: canvas outside, its ends showing the layers of the roll, two leather straps round it,
    each with an iron buckle."""
    r, half = 0.12, 0.31
    profile = [(0.0, -half - 0.004), (0.03, -half), (0.06, -half - 0.006), (0.09, -half), (0.112, -half - 0.004),
               (r, -half + 0.03), (r, half - 0.03), (0.112, half + 0.004), (0.09, half), (0.06, half + 0.006),
               (0.03, half), (0.0, half + 0.004)]
    mid, axis = Vector((x, y, GROUND + r * 0.95)), Vector((math.cos(turn), math.sin(turn), 0.0))
    g = placed(lathe(profile, 20), mid, (0.0, math.pi / 2, turn))
    tints = []
    for f in g[1]:
        rel = centre(g[0], f) - mid
        if abs(rel.dot(axis)) > half - 0.02:  # an end: the roll's layers, light and dark by turns outward
            tints.append(0.78 if int((rel - axis * rel.dot(axis)).length / 0.03) % 2 else 1.0)
        else:
            tints.append(rng.uniform(0.92, 1.0))
    add(node, g, "canvas", tints)
    for s in (-0.17, 0.17):
        band = [(s, (r + 0.004) * math.cos(math.tau * k / 16), (r + 0.004) * math.sin(math.tau * k / 16)) for k in range(17)]
        add(node, placed(tube(band, 0.008, sides=4, caps=False), (x, y, GROUND + r * 0.95), (0.0, 0.0, turn)), "leather", 0.9)
        add(node, placed(v.cbox(s - 0.018, s + 0.018, -0.02, 0.02, r - 0.004, r + 0.018, 0.003), (x, y, GROUND + r * 0.95),
                         (0.0, 0.0, turn)), "iron", 0.9)


def backpack(node, rng, x, y, turn):
    """A canvas backpack on the ground, leaning back a little: its body, a top flap fastened by two leather straps
    with buckles, a front pocket with its own flap and buckle, a loop on top."""
    pieces = [(v.cbox(-0.16, 0.16, -0.1, 0.1, 0.0, 0.42, 0.05, rng, 0.008), "canvas", 1.0),
              (v.cbox(-0.166, 0.166, -0.106, 0.106, 0.405, 0.445, 0.02), "canvas", 0.86),
              (v.cbox(-0.15, 0.15, -0.124, -0.098, 0.29, 0.44, 0.012), "canvas", 0.86),
              (v.cbox(-0.12, 0.12, -0.16, -0.098, 0.06, 0.24, 0.02, rng, 0.004), "canvas", 0.94),
              (v.cbox(-0.125, 0.125, -0.168, -0.11, 0.2, 0.25, 0.012), "canvas", 0.82),
              (v.cbox(-0.012, 0.012, -0.172, -0.162, 0.15, 0.23, 0.003), "leather", 0.9),
              (v.cbox(-0.016, 0.016, -0.176, -0.166, 0.16, 0.18, 0.003), "iron", 1.0)]
    for sx in (-0.075, 0.075):
        pieces += [(v.cbox(sx - 0.016, sx + 0.016, -0.13, -0.122, 0.2, 0.43, 0.003), "leather", 0.9),
                   (v.cbox(sx - 0.02, sx + 0.02, -0.136, -0.126, 0.25, 0.275, 0.003), "iron", 1.0)]
    pieces.append((tube([(-0.04, 0.0, 0.44), (0.0, 0.0, 0.49), (0.04, 0.0, 0.44)], 0.009, sides=5), "leather", 0.9))
    for geom, mat, tint in pieces:
        add(node, placed(geom, (x, y, GROUND - 0.01), (-0.12, 0.0, turn)), mat, tint)  # leaning back, away from us


def woodpile(node, rng):
    """Firewood stacked crosswise like the reference's: split logs, some round, in a pyramid of three layers, their
    sawn ends to the front, each showing its rings."""
    x, y, turn = WOODPILE
    cs, sn = math.cos(turn), math.sin(turn)
    world = lambda lx, ly, z: Vector((x + lx * cs - ly * sn, y + lx * sn + ly * cs, z))  # noqa: E731
    z = GROUND
    for count in (4, 3, 2):
        r = 0.082
        for k in range(count):
            lx = (k - (count - 1) / 2) * 0.17 + rng.uniform(-0.01, 0.01)
            half = rng.uniform(0.27, 0.32)
            kind = rng.choice(("half", "quarter", "round", "half"))
            log(node, rng, world(lx, -half, z + r), world(lx, half + rng.uniform(-0.03, 0.03), z + r),
                r * (1.15 if kind == "quarter" else 1.0), kind)
        z += r * 1.75


def axe(node, rng, at, heading):
    """An axe struck into wood at at: its iron head, the edge ground bright, buried a little; its handle in pale wood,
    swelling to its end, rising away along heading."""
    handle = (Vector((math.cos(heading), math.sin(heading), 0.0)) + Vector((0.0, 0.0, 0.6))).normalized()
    side = handle.cross(Vector((0.0, 0.0, 1.0))).normalized()
    down = side.cross(handle).normalized()
    if down.z > 0:
        down = -down
    eye = at - down * 0.11
    outline = [(-0.035, -0.024), (0.04, -0.024), (0.1, -0.06), (0.14, -0.068), (0.145, 0.0), (0.14, 0.068), (0.1, 0.06),
               (0.04, 0.024), (-0.035, 0.024)]
    head = v.prism(outline, lambda p, k: tuple(eye + down * p[0] + handle * p[1] + side * (k - 0.5) * 0.036 *
                                                (1 - 0.85 * max(0.0, p[0]) / 0.145)))
    add(node, head, ["steel" if centre(head[0], f).dot(down) - eye.dot(down) > 0.11 else "iron" for f in head[1]], 1.0)
    pts = [eye + handle * s + down * (-0.012 * math.sin(math.pi * s / 0.62)) for s in (-0.03, 0.15, 0.3, 0.45, 0.6)]
    add(node, tube(pts, [0.017, 0.016, 0.015, 0.016, 0.019], sides=8), "wood", (0.82, 0.7, 0.54))


def chopping(node, rng):
    """A chopping stump beside the woodpile: a short, thick round of a trunk, its top sawn flat and scored by the axe,
    the axe struck into it, its handle up toward the road."""
    x, y = STUMP
    log(node, rng, (x, y, -0.03), (x, y, GROUND + 0.36), 0.2)
    for k in range(2):
        a = rng.uniform(0, math.pi)
        add(node, placed(v.cbox(-0.07, 0.07, -0.004, 0.004, 0.0, 0.003, 0.001), (x + rng.uniform(-0.06, 0.06),
                                                                                y + rng.uniform(-0.06, 0.06),
                                                                                GROUND + 0.363), (0.0, 0.0, a)),
            "bark", 0.5)
    axe(node, rng, Vector((x + 0.03, y - 0.02, GROUND + 0.364)), math.atan2(0.8, 0.6))  # its handle back toward the log


def tv(rng):
    """His old television, on the grass (Campfire.tsx's Tv): a cabinet veneered in strips of wood, rounded at its edges,
    on four splayed legs; a dark bezel round a bulging screen (on a node of its own, tv_screen, for the site to paint
    its snow on); two knobs and a speaker grille beside it; the tube's hump at the back; rabbit ears on a little dome on
    top. Drawn facing -y, then turned to face the camp."""
    x, y, turn = TV
    ORIGINS["tv"] = ORIGINS["tv_screen"] = (x, y, 0.0)

    def put(geom, mat, tint=1.0, node="tv", closed=True):
        add(node, placed(geom, (x, y, 0.0), (0.0, 0.0, turn)), mat, tint, closed=closed)

    put(v.cbox(-0.39, 0.39, -0.27, 0.23, 0.07, 0.6, 0.035), "cabinet", 0.92)
    for k in range(6):
        u = -0.375 + k * 0.125
        put(v.cbox(u, u + 0.123, -0.255, 0.215, 0.598, 0.603, 0.001), "cabinet", v.wood_tint(rng))
        for sx in (-1, 1):
            put(v.cbox(sx * 0.388 - 0.0025, sx * 0.388 + 0.0025, -0.255 + k * 0.078, -0.255 + (k + 1) * 0.078 - 0.002,
                       0.085, 0.585, 0.001), "cabinet", v.wood_tint(rng))
    put(v.cbox(-0.355, 0.165, -0.282, -0.266, 0.115, 0.555, 0.03), "plastic", 0.9)
    # The screen: a curved pane, u along it and v up it, its middle bulging out of the bezel.
    nu, nv = 14, 12
    sv = [(-0.32 + 0.45 * i / nu, -0.283 - 0.022 * (1 - (2 * i / nu - 1) ** 2) * (1 - (2 * j / nv - 1) ** 2),
           0.15 + 0.37 * j / nv) for j in range(nv + 1) for i in range(nu + 1)]
    sf = [(j * (nu + 1) + i, j * (nu + 1) + i + 1, (j + 1) * (nu + 1) + i + 1, (j + 1) * (nu + 1) + i)
          for j in range(nv) for i in range(nu)]
    put((sv, sf), "screen", [rng.uniform(0.55, 1.0) for _ in sf], node="tv_screen", closed=False)
    cs, sn = math.cos(-turn), math.sin(-turn)
    UVS["tv_screen"] = lambda p: (((p.x - x) * cs - (p.y - y) * sn + 0.32) / 0.45, (p.z - 0.15) / 0.37)
    for k in range(7):  # the speaker grille
        put(v.cbox(0.21, 0.35, -0.281, -0.268, 0.13 + k * 0.022, 0.142 + k * 0.022, 0.003), "plastic", 0.55)
    knob = lathe([(0.0, 0.0), (0.032, 0.0), (0.034, 0.012), (0.028, 0.028), (0.0, 0.03)], 14)
    for zk in (0.46, 0.36):
        put(placed(knob, (0.28, -0.268, zk), (math.pi / 2, 0.0, 0.0)), "plastic", 0.95)
        put(v.cbox(0.277, 0.283, -0.302, -0.296, zk - 0.026, zk + 0.004, 0.001), "steel", 1.0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            put(tube([(sx * 0.33, sy * 0.17, 0.08), (sx * 0.37, sy * 0.2, 0.0)], [0.02, 0.013], sides=6), "cabinet", 0.7)
    hump = ([(-0.3, 0.23, 0.12), (0.3, 0.23, 0.12), (0.3, 0.23, 0.55), (-0.3, 0.23, 0.55),
             (-0.17, 0.42, 0.22), (0.17, 0.42, 0.22), (0.17, 0.42, 0.45), (-0.17, 0.42, 0.45)],
            [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
    put(hump, "cabinet", (0.5, 0.42, 0.36))
    put(lathe([(0.0, 0.6), (0.05, 0.6), (0.045, 0.62), (0.025, 0.635), (0.0, 0.638)], 12), "plastic", 0.95)
    for s in (-1, 1):
        tip = (s * 0.46 * math.sin(0.45), 0.0, 0.63 + 0.46 * math.cos(0.45))
        put(tube([(s * 0.01, 0.0, 0.625), tip], [0.005, 0.003], sides=5), "steel", 1.0)
        put(placed(pebble(rng, 0.011, 0.011, 0.011, subdiv=1, rough=0.0), tip), "steel", 1.0)


def snowboard(rng):
    """His snowboard, standing on its tail where Campfire.tsx stood it: a board with its sidecut and its nose and tail
    turned up, metal edges, a mountain range on its top sheet under snow, a band across its tail; two bindings, each a
    disc, a baseplate, a highback and two straps with ratchets. Drawn in the site's axes as the site drew it (along y,
    its top sheet toward +z), then turned and placed as the site placed it."""
    at, turn = SNOWBOARD
    ORIGINS["snowboard"] = (at[0], -at[2], at[1])

    def put(geom, mat, tint=1.0, closed=True):
        add("snowboard", three_placed(geom, at, turn), mat, tint, closed=closed)

    ys = [-0.695, -0.68, -0.66, -0.63, -0.6] + [-0.56 + 1.12 * k / 24 for k in range(25)] + [0.6, 0.63, 0.66, 0.68, 0.695]
    cols = (-1.0, -0.6, -0.2, 0.2, 0.6, 1.0)

    def width(y):
        if abs(y) <= 0.56:
            return 0.122 + 0.018 * (y / 0.56) ** 2
        return 0.14 * math.sqrt(max(0.0, 1 - ((abs(y) - 0.56) / 0.14) ** 2))

    def lift(y):
        return 0.05 * max(0.0, (abs(y) - 0.5) / 0.2) ** 2

    verts = [(width(y) * c, y, lift(y) + h) for h in (0.008, -0.008) for y in ys for c in cols]
    nc, nr = len(cols), len(ys)
    top = [(r * nc + c, r * nc + c + 1, (r + 1) * nc + c + 1, (r + 1) * nc + c) for r in range(nr - 1) for c in range(nc - 1)]
    base = [tuple(nr * nc + i for i in reversed(f)) for f in top]
    rim = []
    loop = [r * nc for r in range(nr)] + [(nr - 1) * nc + c for c in range(1, nc)] + \
        [r * nc + nc - 1 for r in range(nr - 2, -1, -1)] + [c for c in range(nc - 2, 0, -1)] + [0]
    for p, q in zip(loop, loop[1:]):
        rim.append((q, p, nr * nc + p, nr * nc + q))
    put((verts, top + base + rim), ["board"] * len(top) + ["plastic"] * len(base) + ["steel"] * len(rim),
        [1.0] * len(top) + [0.9] * len(base) + [0.85] * len(rim))
    # The top sheet's graphic, raised a hair: a range of three peaks with snow on them, and a band across the tail.
    rng_pts = [(-0.118, 0.1), (0.118, 0.1), (0.118, 0.22), (0.07, 0.31), (0.035, 0.26), (-0.02, 0.4), (-0.07, 0.29),
               (-0.118, 0.24)]
    put(v.prism(rng_pts, lambda p, k: (p[0], p[1], 0.008 + 0.001 * k)), "shirt", (0.55, 0.76, 0.84))
    for peak in (((0.07, 0.31), (0.052, 0.285), (0.088, 0.285)), ((-0.02, 0.4), (-0.045, 0.36), (0.005, 0.36))):
        put(v.prism(list(peak), lambda p, k: (p[0], p[1], 0.0092 + 0.001 * k)), "shirt", 1.0)
    put(v.prism([(-0.13, -0.47), (0.13, -0.47), (0.13, -0.41), (-0.13, -0.41)],
                lambda p, k: (p[0] * width(p[1]) / 0.13, p[1], 0.008 + 0.001 * k)), "plastic", 0.85)
    for by, stance in ((0.25, 0.26), (-0.25, -0.17)):  # the bindings: front, back
        cs, sn = math.cos(stance), math.sin(stance)
        here = lambda p, by=by, cs=cs, sn=sn: (p[0] * cs - p[1] * sn, by + p[0] * sn + p[1] * cs, p[2])  # noqa: E731

        def bind(geom, mat, tint=1.0, here=here):
            put(([here(p) for p in geom[0]], geom[1]), mat, tint)

        bind(placed(lathe([(0.0, 0.008), (0.05, 0.008), (0.05, 0.016), (0.0, 0.016)], 16), (0.0, 0.0, 0.0)), "plastic", 0.8)
        bind(v.cbox(-0.12, 0.12, -0.055, 0.055, 0.016, 0.028, 0.004), "plastic", 0.9)
        back = v.prism([(-0.055, 0.0), (0.055, 0.0), (0.05, 0.16), (0.03, 0.21), (-0.03, 0.21), (-0.05, 0.16)],
                       lambda p, k: (-0.12 + 0.008 * k - math.sin(0.25) * p[1], p[0], 0.028 + p[1] * math.cos(0.25)))
        bind(back, "plastic", 1.0)
        for sx, peak in ((-0.05, 0.085), (0.075, 0.06)):  # the ankle strap and the toe strap, and their ratchets
            arch = [(sx, 0.058 * math.cos(math.pi * k / 8), 0.028 + (peak - 0.028) * math.sin(math.pi * k / 8))
                    for k in range(9)]
            bind(tube(arch, 0.011, sides=4), "plastic", 0.6)
            bind(v.cbox(sx - 0.012, sx + 0.012, 0.045, 0.07, 0.035, 0.055, 0.003), "steel", 0.9)


def text_mesh(text, height, step=0.012):
    """Text as geometry (verts, faces), its capitals height tall, centred on the origin, lying flat (z up), a hair
    thick; cut into triangles no longer than step, so laid on a crease it follows the cloth instead of cutting under
    it."""
    cu = bpy.data.curves.new(text, "FONT")
    cu.body, cu.extrude, cu.resolution_u = text, 0.0008, 4
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    if os.path.exists(FONT):
        cu.font = bpy.data.fonts.load(FONT, check_existing=True)
    ob = bpy.data.objects.new(text, cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.convert(target="MESH")
    ob = bpy.context.active_object
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bpy.data.objects.remove(ob)
    xs, ys = [q.co.x for q in bm.verts], [q.co.y for q in bm.verts]
    k, mx, my = height / (max(ys) - min(ys)), (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    for q in bm.verts:
        q.co.x, q.co.y = (q.co.x - mx) * k, (q.co.y - my) * k
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    while True:
        long = [e for e in bm.edges if e.calc_length() > step]
        if not long:
            break
        bmesh.ops.subdivide_edges(bm, edges=long, cuts=1, use_grid_fill=True)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.index_update()
    verts, faces = [tuple(q.co) for q in bm.verts], [tuple(q.index for q in f.verts) for f in bm.faces]
    bm.free()
    return verts, faces


def rounded(points, r=0.035, steps=5):
    """A closed outline (x, y) with each corner rounded off by a curve r along each side of it."""
    out, n = [], len(points)
    for i in range(n):
        p0, p1, p2 = (Vector(points[(i + k) % n]) for k in (-1, 0, 1))
        a = p1 + (p0 - p1).normalized() * min(r, (p0 - p1).length / 2)
        b = p1 + (p2 - p1).normalized() * min(r, (p2 - p1).length / 2)
        for k in range(steps + 1):
            t = k / steps
            q = a * (1 - t) ** 2 + p1 * 2 * t * (1 - t) + b * t * t
            if not out or (q - Vector(out[-1])).length > 1e-3:
                out.append((q.x, q.y))
    return out if (Vector(out[0]) - Vector(out[-1])).length > 1e-3 else out[:-1]


def shirt(node, rng, x, y, turn):
    """One of his shirts, laid out flat on the ground (the site's two, which you can click), as the reference lays
    them: a clean T-shirt, its corners rounded, soft cloth puffed up from its edges (front over back), in a few broad,
    gentle folds; a collar, cuffs. sporting: Sporting's green and white hoops, its front up, a white collar. kit: his
    own, white, its back up, a black collar and cuffs, and EDUARDO 19 on its back in raised black letters."""
    kit = node == "kit"
    ORIGINS[node] = (x, y, GROUND)
    outline = rounded([(-0.11, 0.42), (-0.27, 0.385), (-0.46, 0.25), (-0.38, 0.11), (-0.265, 0.19), (-0.27, -0.42),
                       (0.27, -0.42), (0.265, 0.19), (0.38, 0.11), (0.46, 0.25), (0.27, 0.385), (0.11, 0.42),
                       (0.0, 0.4 if kit else 0.35)])
    hoops = [0.3, 0.18, 0.06, -0.06, -0.18, -0.3]  # Sporting's: green from the top down, every other band
    folds = [(rng.uniform(0, math.tau), rng.uniform(4, 7), rng.uniform(4, 7)) for _ in range(2)]
    segs = list(zip(outline, outline[1:] + outline[:1]))
    cuffs = []  # each sleeve's cuff line: a point on it and its normal, toward the body
    for (ax, ay), (bx, by) in (((-0.46, 0.25), (-0.38, 0.11)), ((0.38, 0.11), (0.46, 0.25))):
        nx, ny = by - ay, ax - bx
        k = math.hypot(nx, ny) * (1 if nx * (0 - ax) + ny * (0 - ay) > 0 else -1)
        nx, ny = nx / k, ny / k
        cuffs.append((((ax + bx) / 2 + nx * 0.035, (ay + by) / 2 + ny * 0.035, 0.0), (nx, ny, 0.0)))

    def rim(px, py):  # how far in from its edge
        best = 9.0
        for (ax, ay), (bx, by) in segs:
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
            best = min(best, math.hypot(px - ax - t * dx, py - ay - t * dy))
        return best

    def fold(px, py):  # its height: up from its edge to the puff of two layers of cloth, a little folded
        puff = 1 - math.exp(-rim(px, py) / 0.022)
        lay = 0.0035 * sum(math.sin(px * fx + ph) * math.cos(py * fy + ph * 0.7) for ph, fx, fy in folds)
        if kit:  # flat under the lettering
            lay *= min(1.0, math.hypot(max(0.0, abs(px) - 0.2), max(0.0, -0.14 - py, py - 0.31)) / 0.06)
        return 0.003 + (0.017 + lay) * puff

    bm = bmesh.new()
    bm.faces.new([bm.verts.new((px, py, 0.0)) for px, py in outline])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    for cut in [(-0.45 + 0.03 * k, 0) for k in range(31)] + [(-0.42 + 0.03 * k, 1) for k in range(29)] + \
            [(h, 1) for h in hoops]:
        no = (1.0, 0.0, 0.0) if cut[1] == 0 else (0.0, 1.0, 0.0)
        co = (cut[0], 0.0, 0.0) if cut[1] == 0 else (0.0, cut[0], 0.0)
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)
    for co, no in cuffs:  # a straight line where each cuff meets its sleeve
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    for q in bm.verts:
        q.co.z = fold(q.co.x, q.co.y)
    ret = bmesh.ops.extrude_edge_only(bm, edges=[e for e in bm.edges if e.is_boundary])
    for q in ret["geom"]:
        if isinstance(q, bmesh.types.BMVert):
            q.co.z = -0.003
    bm.verts.index_update()
    verts, faces = [tuple(q.co) for q in bm.verts], [tuple(q.index for q in f.verts) for f in bm.faces]
    bm.free()

    def cuff(px, py):  # beyond a cuff's line, at a sleeve's open end (its line runs on across the body: not there)
        return any(side * px > 0.3 and (px - co[0]) * no[0] + (py - co[1]) * no[1] < 0
                   for side, (co, no) in zip((-1, 1), cuffs))

    assert cuff(-0.44, 0.2) and cuff(0.44, 0.2) and not cuff(-0.25, -0.4) and not cuff(0.25, -0.4), "cuffs: sleeves only"

    tints = []
    for f in faces:  # clean colours, no grain: the reference's shirts are smooth cloth
        c = centre(verts, f)
        if kit:
            tints.append(BLACK if cuff(c.x, c.y) else (1.0, 1.0, 1.0))
        else:
            green = c.y > hoops[0] or any(lo < c.y < hi for hi, lo in zip(hoops[1::2], hoops[2::2])) or c.y < -0.3
            tints.append(GREEN if green else (1.0, 1.0, 1.0))

    def on(geom):  # laid on the shirt's creases and placed where the shirt lies
        return placed(([(p[0], p[1], fold(p[0], p[1]) + p[2]) for p in geom[0]], geom[1]), (x, y, GROUND),
                      (0.0, 0.0, turn))

    add(node, placed(outward((verts, faces), (0.0, 0.0, -0.6)), (x, y, GROUND), (0.0, 0.0, turn)), "shirt", tints,
        closed=False)
    neck = [(-0.11, 0.42), (-0.05, 0.405), (0.0, 0.4), (0.05, 0.405), (0.11, 0.42)] if kit else \
        [(-0.11, 0.42), (-0.06, 0.38), (0.0, 0.34), (0.06, 0.38), (0.11, 0.42)]
    if not kit:  # inside the V of the neck, the shirt's back
        add(node, on(([(-0.11, 0.42, -0.001), (0.11, 0.42, -0.001), (0.0, 0.34, -0.001)], [(0, 2, 1)])), "shirt", 0.9,
            closed=False)
    collar = [neck] + ([] if kit else [[(-0.11, 0.42), (-0.05, 0.435), (0.0, 0.44), (0.05, 0.435), (0.11, 0.42)]])
    for line in collar:  # a band, flatter than it is wide
        band = tube([(px, py, 0.0) for px, py in line], 0.014, sides=6)
        add(node, on(([(p[0], p[1], 0.005 + p[2] * 0.4) for p in band[0]], band[1])), "shirt", BLACK if kit else 0.97)
    if kit:
        for text, height, ty in (("EDUARDO", 0.05, 0.26), ("19", 0.2, 0.03)):
            tv_, tf = text_mesh(text, height)
            add(node, on(([(p[0], p[1] + ty, 0.0025 + p[2]) for p in tv_], tf)), "shirt", BLACK)


def football(node, rng):
    """The ball: twelve black pentagons and twenty white hexagons, each panel puffed out a little, the seams between
    them sunk into the dark ball underneath."""
    x, y, r = BALL
    middle = Vector((x, y, GROUND + r - 0.006))
    ico, tris = icosphere(0)
    ico = [Vector(p) for p in ico]
    ring = {}
    for a, b, d in tris:
        for p, q, s in ((a, b, d), (b, d, a), (d, a, b)):
            ring.setdefault(p, {})[q] = s  # round p, q is followed by s

    def third(a, b):
        return ico[a] + (ico[b] - ico[a]) / 3

    panels = []
    for a in range(12):
        first = next(iter(ring[a]))
        order, q = [first], ring[a][first]
        while q != first:
            order.append(q)
            q = ring[a][q]
        panels.append(([third(a, q) for q in order], BLACK))
    for a, b, d in tris:
        panels.append(([third(a, b), third(b, a), third(b, d), third(d, b), third(d, a), third(a, d)],
                       rng.uniform(0.94, 1.0)))
    for corners, tint in panels:
        mid = sum(corners, Vector()) / len(corners)
        rims = [(mid + (p - mid) * 0.93).normalized() * r * 0.996 for p in corners]
        halfway = [(mid + (p - mid) * 0.5).normalized() * r * 1.008 for p in corners]
        feet = [q * 0.97 for q in rims]
        top = mid.normalized() * r * 1.012
        n = len(corners)
        pv = [tuple(middle + p) for p in [top] + halfway + rims + feet]
        pf = [(0, 1 + k, 1 + (k + 1) % n) for k in range(n)]
        pf += [(1 + k, 1 + n + k, 1 + n + (k + 1) % n, 1 + (k + 1) % n) for k in range(n)]
        pf += [(1 + n + k, 1 + 2 * n + k, 1 + 2 * n + (k + 1) % n, 1 + n + (k + 1) % n) for k in range(n)]
        add(node, outward((pv, pf), middle), "shirt", tint, closed=False)
    add(node, placed(icosphere(2), middle, scale=r * 0.975), "shirt", 0.22)


def camp():
    """The whole camp: its earth, the fire, his seat and two mugs, the lean-to with the lantern, his bedroll and
    backpack under it, the woodpile and the chopping stump, and his things: the TV, the snowboard, two shirts and a
    ball. Each draws on its own random stream, so changing one leaves the rest as they are."""
    earth("camp", random.Random(11))
    fire()
    seat("camp", random.Random(12))
    mug("camp", random.Random(13), 0.62, -0.32, 0.6)
    mug("camp", random.Random(14), -0.66, -0.2, 2.4)
    if TENT:
        lean_to("camp", random.Random(15))
    bedroll("camp", random.Random(16), -0.55, 1.1, 0.08)  # under the canvas's shady side, as in the reference
    backpack("camp", random.Random(17), 0.5, 0.78, 0.2)
    woodpile("camp", random.Random(18))
    chopping("camp", random.Random(19))
    tv(random.Random(20))
    snowboard(random.Random(21))
    for k, (node, x, y, turn) in enumerate(SHIRTS):
        shirt(node, random.Random(22 + k), x, y, turn)
    football("camp", random.Random(24))


# The meshes -----------------------------------------------------------------------------------------------------------

def build(materials, occluders=()):
    """The parts as one mesh per node, its faces turned out, each face toned by the scene's light and tinted, the
    shades of its points multiplied in, and then the soft shadow, where nearby geometry (the camp's own, the ground)
    hides the sky. Unlit faces skip the tone and the shadow; the flames cast no soft shadow either."""
    by_node = {}
    for part in parts:
        by_node.setdefault(part[0], []).append(part)
    obs = []
    for node, group in by_node.items():
        origin = Vector(ORIGINS.get(node, (0.0, 0.0, 0.0)))
        verts, faces, fmats, ftints, vshades, closed = [], [], [], [], [], []
        for _, vs, fs, ms, ts, sh, cl in group:
            k = len(verts)
            verts += [tuple(Vector(p) - origin) for p in vs]
            faces += [tuple(k + i for i in f) for f in fs]
            fmats += ms
            ftints += ts
            vshades += sh if sh else [None] * len(vs)
            closed += [cl] * len(fs)
        names = sorted(set(fmats))
        ob = c.mesh(node, verts, faces, [materials[n] for n in names], [names.index(m) for m in fmats])
        ob.location = origin
        if node in UVS:
            uv = ob.data.uv_layers.new(name="UVMap")
            for loop in ob.data.loops:
                uv.data[loop.index].uv = UVS[node](Vector(verts[loop.vertex_index]) + origin)
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.recalc_face_normals(bm, faces=[f for f in bm.faces if closed[f.index]])
        bm.to_mesh(ob.data)
        bm.free()
        c.tone(ob, fixed=(lambda poly: 1.0) if node in SOFT else None)
        col = ob.data.color_attributes["Col"]
        for poly in ob.data.polygons:
            t, unlit = ftints[poly.index], fmats[poly.index] in UNLIT
            for li in poly.loop_indices:
                s = vshades[ob.data.loops[li].vertex_index] or 1.0
                s = s if isinstance(s, tuple) else (s, s, s)
                r, g, b, a = (1.0, 1.0, 1.0, 1.0) if unlit else col.data[li].color
                col.data[li].color = (r * t[0] * s[0], g * t[1] * s[1], b * t[2] * s[2], a)
        obs.append(ob)
    shaded = [o for o in obs if not o.name.startswith("flame_")]
    glowing = {}
    for ob in shaded:
        col = ob.data.color_attributes["Col"]
        glowing[ob.name] = [(li, tuple(col.data[li].color)) for poly in ob.data.polygons
                            if ob.data.materials[poly.material_index].name in UNLIT for li in poly.loop_indices]
    hard, soft = [o for o in shaded if o.name not in SOFT], [o for o in shaded if o.name in SOFT]
    v.shade_hidden(hard, list(occluders) + soft, reach=0.8, strength=0.8)
    if soft:  # cloth takes a lighter soft shadow, and no faceted tone (above)
        v.shade_hidden(soft, list(occluders) + hard, reach=0.8, strength=0.3)
    for ob in shaded:  # what glows is lit from within: no shadow on it
        col = ob.data.color_attributes["Col"]
        for li, colour in glowing[ob.name]:
            col.data[li].color = colour
    return obs


if __name__ == "__main__":
    c.setup()
    mats = {name: c.material(name, hex_color) for name, hex_color in COLOURS.items()}
    camp()
    ground = c.mesh("ground", [(-20, -20, 0), (20, -20, 0), (20, 20, 0), (-20, 20, 0)], [(0, 1, 2, 3)], [mats["earth"]])
    build(mats, occluders=[ground])
    bpy.data.objects.remove(ground)  # only there to shade what stands on it
    c.export(c.out_path(), export_normals=False)  # the site works them out (Campfire.tsx), as for the scene
