"""Braga's hamlet, as modelled geometry, after art/references/upgrade-path-behind.png: whitewashed cottages (some cream
or pale ochre, some of two storeys) on plinths of laid stone; crossed panes set back in deep wooden frames, plank
shutters standing open, stone sills or boxes of flowers; plank doors up a stone step, now and then under a little tiled
porch; stone chimneys; roofs of barrel tiles under round ridge tiles, with a thick verge; front gardens behind dry-stone
walls (stone gateposts, an arched wooden gate) or picket fences; and the church, with arched windows, a clock on its
tower and a bell in an open belfry. The soft shadow of corners, eaves and the joints between stones is baked into the
colours.

scene.py places the buildings (and walks its own random stream through them unchanged, so the hamlet's layout keeps
still); every detail draws on each building's own stream. Parts are collected in world space, then made into two
meshes: the plain volumes, bevelled, and the detail, whose stones, boards and tiles carry their own chamfers.
"""

import math
import random

import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import common as c

# The colour slots the hamlet uses (src/journey/lowpoly/daylight.ts), by material index.
MATERIALS = ["wall", "roof", "wood", "rock", "path", "glass", "flower_white", "flower_yellow", "flower_lavender",
             "letters", "sign_dark", "ground", "flower_pink", "fruit_orange", "fruit_red", "fruit_green", "fruit_purple",
             "tree"]
(WALL, ROOF, WOOD, STONE, PAVING, GLASS, F_WHITE, F_YELLOW, F_LAVENDER, WHITE, DARK, LEAF, F_PINK, ORANGE, RED, GREEN,
 PURPLE, FOLIAGE) = range(len(MATERIALS))  # FOLIAGE: the woods' colour, which the web sets swaying in the wind
BRONZE = F_YELLOW  # the bell, handles and finial, darkened: not flag_yellow, which the web sets fluttering like a flag
FLOWER = (F_WHITE, F_YELLOW, F_LAVENDER, F_PINK)
# Wall tints, multiplied into the wall's colour: whitewash, cream, pale ochre.
WASH = [((1.0, 1.0, 1.0), 0.55), ((1.0, 0.95, 0.84), 0.25), ((1.0, 0.85, 0.64), 0.2)]
SINK = 0.4  # every building stands this deep in the ground, so its foot never floats on a slope
MORTAR = 0.42  # the dark core behind laid stone, seen in its joints

parts = []  # (verts, faces, material, tint, fine): world space; fine parts skip the bevel
KEEP = []  # ground the hamlet covers, (x, y, yaw, half length, half width) rectangles in world space, for the meadow
CHIMNEYS = []  # the tops of the chimneys that smoke, in world space: scene.py marks them for the web's smoke
MIRROR = None  # while an x, whatever is built (and the ground it covers, its smoke) is flipped across the line x = MIRROR


def keep(cx, cy, yaw, x0, x1, y0, y1):
    """Mark x0 to x1 by y0 to y1, in the axes of a building centred at (cx, cy) and turned yaw, as covered ground."""
    cs, sn = math.cos(yaw), math.sin(yaw)
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    kx, ky = cx + mx * cs - my * sn, cy + mx * sn + my * cs
    if MIRROR is not None:
        kx, yaw = 2 * MIRROR - kx, -yaw
    KEEP.append((kx, ky, yaw, (x1 - x0) / 2, (y1 - y0) / 2))


def blocked(x, y, margin=0.3):
    """Whether (x, y) is on ground the hamlet covers, or within margin of it: nothing of the meadow grows there."""
    for kx, ky, yaw, hx, hy in KEEP:
        cs, sn = math.cos(yaw), math.sin(yaw)
        u, v = (x - kx) * cs + (y - ky) * sn, -(x - kx) * sn + (y - ky) * cs
        if abs(u) < hx + margin and abs(v) < hy + margin:
            return True
    return False


def piece(cx, cy, z, yaw, local, faces, mat, tint=(1.0, 1.0, 1.0), fine=False):
    cs, sn = math.cos(yaw), math.sin(yaw)
    pts = [(cx + x * cs - y * sn, cy + x * sn + y * cs, z + h) for x, y, h in local]
    if MIRROR is not None:  # its faces turn inside out; build() turns them back
        pts = [(2 * MIRROR - x, y, h) for x, y, h in pts]
    parts.append((pts, faces, mat, tint, fine))


def box(x0, x1, y0, y1, z0, z1):
    return ([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1),
             (x0, y1, z1)], [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])


def cbox(x0, x1, y0, y1, z0, z1, ch=0.02, rng=None, jitter=0.0):
    """A box with its edges and corners chamfered (a stone, a board, a sill), each corner knocked up to jitter out of
    true so stones come out uneven: 24 points, 26 faces."""
    lo, hi = (x0, y0, z0), (x1, y1, z1)
    ch = min(ch, *((hi[a] - lo[a]) / 3 for a in range(3)))
    corners = [(i, j, k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    verts, at = [], {}
    for cn in corners:
        p = [(hi if s else lo)[a] + (rng.uniform(-jitter, jitter) if jitter else 0.0) for a, s in enumerate(cn)]
        for a in range(3):  # the corner's point on the face across axis a: drawn in along the other two
            at[cn, a] = len(verts)
            verts.append(tuple(p[b] if b == a else p[b] + (-ch if cn[b] else ch) for b in range(3)))

    def corner(a, sa, b, sb, e, se):
        cn = [0, 0, 0]
        cn[a], cn[b], cn[e] = sa, sb, se
        return tuple(cn)

    faces = []
    for a in range(3):
        b, e = [k for k in range(3) if k != a]
        for s in (0, 1):  # the face across axis a
            faces.append(tuple(at[corner(a, s, b, sb, e, se), a] for sb, se in ((0, 0), (1, 0), (1, 1), (0, 1))))
        for sb in (0, 1):  # the chamfers on the edges that run along axis a
            for se in (0, 1):
                c0, c1 = corner(a, 0, b, sb, e, se), corner(a, 1, b, sb, e, se)
                faces.append((at[c0, b], at[c1, b], at[c1, e], at[c0, e]))
    faces += [tuple(at[cn, a] for a in range(3)) for cn in corners]
    return verts, faces


def mapped(geom, f):
    """Geometry with every point sent through f: a box drawn in a wall's, a slope's or a shutter's own axes."""
    verts, faces = geom
    return [f(*p) for p in verts], faces


def prism(outline, depth_axis):
    """A flat outline (convex, in order) extruded: depth_axis maps (point, depth) to a local (x, y, z)."""
    n = len(outline)
    verts = [depth_axis(p, 0) for p in outline] + [depth_axis(p, 1) for p in outline]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i)
                                                                       for i in range(n)]
    return verts, faces


def wall_xyz(wall, w, d, u, o, z):
    """A point on one of a w-by-d building's walls: u along it, o out from it, z up. Walls: front (local -y, along
    +x), back (+y), left (-x), right (+x)."""
    if wall == "front":
        return u, -d / 2 - o, z
    if wall == "back":
        return -u, d / 2 + o, z
    if wall == "left":
        return -w / 2 - o, -u, z
    return w / 2 + o, u, z


def on_wall(wall, w, d, outline, o0, o1):
    """An outline drawn on one of a w-by-d building's walls, as (along, up) points, standing o0 to o1 off it (negative
    sinks it in)."""
    return prism(outline, lambda p, k: wall_xyz(wall, w, d, p[0], o0 + (o1 - o0) * k, p[1]))


def wall_box(add, wall, w, d, u0, u1, o0, o1, z0, z1, mat, tint=1.0, ch=0.012, rng=None, jitter=0.0):
    """A chamfered box on one of a w-by-d building's walls: u0 to u1 along it, o0 to o1 out from it, z0 to z1 up."""
    add(mapped(cbox(u0, u1, o0, o1, z0, z1, ch, rng, jitter), lambda u, o, z: wall_xyz(wall, w, d, u, o, z)), mat,
        tint)


def rect(u0, u1, z0, z1):
    return [(u0, z0), (u1, z0), (u1, z1), (u0, z1)]


def arch(u, z0, width, height, segments=6):
    """A doorway or window with a round head: straight sides, then a half circle."""
    r = width / 2
    top = z0 + height - r
    return [(u - r, z0), (u + r, z0)] + [(u + r * math.cos(math.pi * k / segments), top + r * math.sin(math.pi * k / segments))
                                         for k in range(segments + 1)][:-1] + [(u - r, top)]


def stone_tint(rng):
    """Each stone its own grey, some a little warm."""
    s = rng.uniform(0.72, 1.0)
    return s, s * rng.uniform(0.95, 1.0), s * rng.uniform(0.86, 0.98)


def wood_tint(rng, dim=1.0):
    """Each board its own brown."""
    s = rng.uniform(0.8, 1.0) * dim
    return s, s * rng.uniform(0.95, 1.0), s * rng.uniform(0.9, 1.0)


# Laid stone ---------------------------------------------------------------------------------------------------------

def courses(rng, z0, z1, rows):
    """Course heights from z0 to z1: even, give or take a fifth of a course."""
    h = (z1 - z0) / rows
    return [z0] + [z0 + k * h + rng.uniform(-0.2, 0.2) * h for k in range(1, rows)] + [z1]


def lay(add, rng, f, u0, u1, za, zb, skip=(), size=(0.26, 0.55), proud=(0.035, 0.075), back=0.03, gap=0.022):
    """One course of stones along a face, u0 to u1 (leaving the spans in skip open), za to zb up it; f maps (along,
    out, up) to the building's space. Each stone runs from back inside the face to a little proud of it: a block of
    its own grey, its corners knocked uneven."""
    runs = [(u0, u1)]
    for s0, s1 in skip:
        runs = [r for a, b in runs for r in ((a, min(b, s0)), (max(a, s1), b)) if r[1] - r[0] > 0.06]
    for a, end in runs:
        while a < end - 0.06:
            b = min(a + rng.uniform(*size), end)
            if end - b < 0.15:  # no sliver at the end of a run
                b = end
            add(mapped(cbox(a + gap / 2, b - gap / 2, -back, rng.uniform(*proud), za + gap / 2, zb - gap / 2, 0.03,
                            rng, 0.012), f), STONE, stone_tint(rng))
            a = b


def masonry(add, rng, x0, x1, y0, y1, zs, skip=()):
    """Laid stone round a box (a plinth, a chimney), a course between each pair of heights in zs. At each corner the
    stones of one face run on past it and the next face's stop short, swapping course by course, as a mason bonds a
    corner. skip: (face, u0, u1) spans left open, faces numbered front, right, back, left."""
    faces = [(lambda u, o, z: (u, y0 - o, z), x0, x1), (lambda u, o, z: (x1 + o, u, z), y0, y1),
             (lambda u, o, z: (-u, y1 + o, z), -x1, -x0), (lambda u, o, z: (x0 - o, -u, z), -y1, -y0)]
    for r in range(len(zs) - 1):
        for i, (f, u0, u1) in enumerate(faces):
            ext = 0.075 if (r + i) % 2 == 0 else -0.03  # past the corner, or short of the stone that is
            lay(add, rng, f, u0 - ext, u1 + ext, zs[r], zs[r + 1], [(a, b) for k, a, b in skip if k == i])


def dry_wall(add, rng, xa, xb, y, top, thick=0.32):
    """A dry-stone wall along local x at y, xa to xb: a dark core, laid stone on both faces (its lowest course mostly
    buried, for the slope), flat capstones along the top."""
    t = thick / 2
    add(box(xa, xb, y - t + 0.02, y + t - 0.02, 0, top - 0.06), STONE, MORTAR, fine=False)
    zs = [0.0] + courses(rng, SINK + 0.06, top - 0.08, 2)
    for r in range(len(zs) - 1):
        lay(add, rng, lambda u, o, z: (u, y - t - o, z), xa, xb, zs[r], zs[r + 1])
        lay(add, rng, lambda u, o, z: (-u, y + t + o, z), -xb, -xa, zs[r], zs[r + 1])
    a = xa
    while a < xb - 0.06:
        b = min(a + rng.uniform(0.3, 0.55), xb)
        if xb - b < 0.15:
            b = xb
        add(cbox(a + 0.012, b - 0.012, y - t - 0.04, y + t + 0.04, top - 0.08, top + rng.uniform(-0.01, 0.02), 0.03,
                 rng, 0.012), STONE, stone_tint(rng))
        a = b


def gatepost(add, rng, x, y, top, s=0.19):
    """A gatepost: big stones one on another round a dark core, a flat one on top."""
    add(box(x - s + 0.04, x + s - 0.04, y - s + 0.04, y + s - 0.04, 0, top), STONE, MORTAR, fine=False)
    zs = [0.0] + courses(rng, SINK + 0.1, top, 3)
    for r in range(len(zs) - 1):
        k = s - rng.uniform(0.0, 0.025)
        add(cbox(x - k, x + k, y - k, y + k, zs[r] + 0.011, zs[r + 1] - 0.011, 0.035, rng, 0.014), STONE,
            stone_tint(rng))
    add(cbox(x - s - 0.04, x + s + 0.04, y - s - 0.04, y + s + 0.04, top, top + 0.1, 0.03, rng, 0.01), STONE,
        stone_tint(rng))


# Wood ---------------------------------------------------------------------------------------------------------------

def picket(add, rng, p0, p1, height=0.74, rise=0.0):
    """A picket fence from p0 to p1 (local x, y): boards on two rails, flat-topped, or rising by rise in an arch over a
    gate. The rails run on the left of p0 to p1: that side is the garden."""
    (x0, y0), (x1, y1) = p0, p1
    run = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / run, (y1 - y0) / run
    f = lambda s, t, z: (x0 + ux * s - uy * t, y0 + uy * s + ux * t, z)  # noqa: E731  along, to the left, up
    n = max(2, round(run / 0.12))
    pitch = run / n
    for i in range(n):
        s = (i + 0.5) * pitch
        top = SINK + height + rng.uniform(-0.015, 0.015) + rise * (1 - (2 * s / run - 1) ** 2)
        add(mapped(cbox(s - pitch * 0.36, s + pitch * 0.36, -0.012, 0.012, 0.0, top, 0.012), f), WOOD, wood_tint(rng))
    for zr in (SINK + 0.16, SINK + height - 0.2):
        add(mapped(cbox(0.02, run - 0.02, 0.012, 0.046, zr, zr + 0.065, 0.012), f), WOOD, wood_tint(rng, 0.85))


def post(add, rng, x, y, top):
    add(cbox(x - 0.05, x + 0.05, y - 0.05, y + 0.05, 0.0, top, 0.015), WOOD, wood_tint(rng, 0.9))


def window(add, rng, wall, w, d, u, zb, ww, wh, flowers=False):
    """A window: crossed panes set back in a deep wooden frame, the upper panes catching more sky; plank shutters
    standing a little open; under it a stone sill, or a box of flowers spilling over."""
    def on(u0, u1, o0, o1, z0, z1, mat, tint=1.0, ch=0.012, jitter=0.0):
        wall_box(add, wall, w, d, u0, u1, o0, o1, z0, z1, mat, tint, ch, rng, jitter)

    fw, cross = 0.075, zb + wh * 0.55
    on(u - ww / 2, u + ww / 2, -0.05, 0.025, zb, cross, GLASS, 0.8)
    on(u - ww / 2, u + ww / 2, -0.05, 0.025, cross, zb + wh, GLASS)
    for u0, u1, z0, z1 in ((u - ww / 2 - fw, u - ww / 2, zb - fw, zb + wh + fw),
                           (u + ww / 2, u + ww / 2 + fw, zb - fw, zb + wh + fw),
                           (u - ww / 2, u + ww / 2, zb + wh, zb + wh + fw), (u - ww / 2, u + ww / 2, zb - fw, zb)):
        on(u0, u1, -0.05, 0.1, z0, z1, WOOD, wood_tint(rng))
    on(u - 0.022, u + 0.022, -0.05, 0.065, zb, zb + wh, WOOD, wood_tint(rng))
    on(u - ww / 2, u + ww / 2, -0.05, 0.065, cross - 0.022, cross + 0.022, WOOD, wood_tint(rng))
    # The shutters, hinged at the frame's outer edges, four planks each, opened to stand a little off the wall.
    for side in (-1, 1):
        hinge, ajar, tint = u + side * (ww / 2 + fw), rng.uniform(0.15, 0.4), wood_tint(rng)
        es, et = (side * math.cos(ajar), math.sin(ajar)), (-side * math.sin(ajar), math.cos(ajar))
        swing = lambda s, t, z: wall_xyz(wall, w, d, hinge + es[0] * s + et[0] * t, 0.02 + es[1] * s + et[1] * t, z)  # noqa: E731,B023
        sw = ww / 2 + 0.06
        for k in range(4):
            add(mapped(cbox(k * sw / 4 + 0.005, (k + 1) * sw / 4 - 0.005, 0.0, 0.032, zb - fw + rng.uniform(0, 0.012),
                            zb + wh + fw - rng.uniform(0, 0.012), 0.008), swing),
                WOOD, tuple(x * rng.uniform(0.92, 1.0) for x in tint))
    if flowers:  # geraniums, mostly: leaves heaped in the box and trailing over its front, blossoms all over them
        top, main = zb - fw + 0.02, rng.choice((F_PINK, F_PINK, F_LAVENDER, F_WHITE))
        on(u - ww / 2 - 0.04, u + ww / 2 + 0.04, 0.0, 0.22, top - 0.17, top, WOOD, wood_tint(rng, 0.9), 0.02)
        on(u - ww / 2 - 0.02, u + ww / 2 + 0.02, 0.01, 0.25, top - 0.03, top + 0.08, LEAF, rng.uniform(0.75, 0.95), 0.03,
           0.015)
        for k in range(7):
            lu, s = u - ww / 2 + ww * (k + rng.random()) / 7, rng.uniform(0.03, 0.05)
            on(lu - s, lu + s, 0.2, 0.27, top - 0.07 - rng.uniform(0, 0.06), top + 0.01, LEAF, rng.uniform(0.7, 0.9),
               0.015, 0.012)
        for k in range(16):
            fu = u - ww / 2 + ww * (k + rng.random()) / 16
            fo, fz, s = rng.uniform(0.04, 0.27), top + rng.uniform(0.0, 0.13), rng.uniform(0.04, 0.06)
            on(fu - s, fu + s, fo - s, fo + s, fz - s, fz + s, main if rng.random() < 0.75 else F_WHITE, 1.0, 0.015, 0.01)
    else:
        on(u - ww / 2 - 0.15, u + ww / 2 + 0.15, -0.05, 0.17, zb - fw - 0.075, zb - fw, STONE, stone_tint(rng), 0.025)


def front_door(add, rng, w, d, u, porch, base=SINK):
    """A plank door set back in a deep frame, a handle, up a stone step (its floor at base: raised, up a flight of
    steps between low stone walls); perhaps a little tiled porch on two posts."""
    def on(u0, u1, o0, o1, z0, z1, mat, tint=1.0, ch=0.012, jitter=0.0):
        wall_box(add, "front", w, d, u0, u1, o0, o1, z0, z1, mat, tint, ch, rng, jitter)

    dw, dh = 0.94, 1.98
    for u0, u1, z0, z1 in ((u - dw / 2 - 0.08, u - dw / 2, base, base + dh + 0.09),
                           (u + dw / 2, u + dw / 2 + 0.08, base, base + dh + 0.09),
                           (u - dw / 2, u + dw / 2, base + dh, base + dh + 0.09)):
        on(u0, u1, -0.05, 0.1, z0, z1, WOOD, wood_tint(rng, 0.85))
    for k in range(5):
        on(u - dw / 2 + k * dw / 5 + 0.004, u - dw / 2 + (k + 1) * dw / 5 - 0.004, -0.05, 0.035, base + 0.01, base + dh,
           WOOD, wood_tint(rng))
    on(u + dw / 2 - 0.15, u + dw / 2 - 0.11, 0.035, 0.075, base + 0.98, base + 1.05, BRONZE, 0.7)
    if base - SINK < 0.1:
        on(u - 0.68, u + 0.68, 0.0, 0.44, 0.0, SINK + 0.14, STONE, stone_tint(rng), 0.03, 0.012)
    else:  # a flight: each step a slab from the ground up to its tread, between walls sloping down with it
        n = max(2, round((base - SINK) / 0.17))
        for k in range(n):
            on(u - 0.6, u + 0.6, 0.0, (n - k) * 0.3 + 0.02, 0.0, SINK + (base - SINK) * (k + 1) / n, STONE,
               stone_tint(rng), 0.025, 0.008)
        for s in (-1, 1):
            u0 = u + (0.6 if s > 0 else -0.82)
            add(prism([(0.0, 0.0), (n * 0.3 + 0.08, 0.0), (n * 0.3 + 0.08, SINK + 0.22), (0.0, base + 0.25)],
                      lambda p, k: wall_xyz("front", w, d, u0 + 0.22 * k, p[0], p[1])), STONE, stone_tint(rng))  # noqa: B023
    if porch:
        y_wall, z_eave = -d / 2, base + dh + 0.12
        slope(add, rng, u - 0.9, u + 0.9, y_wall - 0.95, y_wall, z_eave, z_eave + 0.32, ends=False)
        add(cbox(u - 0.86, u + 0.86, y_wall - 0.92, y_wall - 0.8, z_eave - 0.1, z_eave, 0.015), WOOD, wood_tint(rng, 0.85))
        for side in (-1, 1):
            add(cbox(u + side * 0.78 - 0.05, u + side * 0.78 + 0.05, y_wall - 0.91, y_wall - 0.81, 0.0, z_eave - 0.1,
                     0.015), WOOD, wood_tint(rng, 0.85))


# Tiles --------------------------------------------------------------------------------------------------------------

def slope(add, rng, x0, x1, ya, yb, za, zb, ends=True):
    """A tiled slope from its eave at (ya, za) up to (yb, zb), x0 to x1 along it: a dark underlay, then barrel tiles in
    columns down it, each course's foot flared and lifted proud of the course below so the rows read, the lowest
    hanging past the eave for a wavy edge; and at its ends, a thick verge."""
    run, rise = yb - ya, zb - za
    length = math.hypot(run, rise)
    sy, sz = run / length, rise / length  # up the slope
    ny, nz = -sz * math.copysign(1, run), abs(sy)  # out of it
    at = lambda x, t, h: (x, ya + sy * t + ny * h, za + sz * t + nz * h)  # noqa: E731  along, up the slope, out of it
    add(mapped(box(x0, x1, -0.04, length, -0.12, 0.0), at), ROOF, 0.5, fine=False)
    cols, rows = max(3, round((x1 - x0) / 0.24)), max(2, round(length / 0.36))
    pitch, course = (x1 - x0) / cols, length / rows
    arc = [(pitch * 0.47 * math.cos(math.pi * k / 6), 0.075 * math.sin(math.pi * k / 6)) for k in range(7)]
    for j in range(cols):
        xc, shade = x0 + (j + 0.5) * pitch, rng.uniform(0.9, 1.0)
        for i in range(rows):
            t0, t1 = i * course - (0.07 if i == 0 else 0.0), min((i + 1) * course + 0.05, length)
            add(prism(arc, lambda p, k: at(xc + p[0] * (1.08 - 0.08 * k), t0 + (t1 - t0) * k,  # noqa: B023
                                           p[1] * (1.08 - 0.08 * k) + 0.03 * (1 - k))), ROOF, shade * rng.uniform(0.85, 1.0))
    if ends:
        for xe, inward in ((x0, 1), (x1, -1)):
            add(mapped(cbox(0.0, 0.17, -0.07, length, -0.13, 0.13, 0.03),
                       lambda a, t, h: at(xe + inward * a, t, h)), ROOF, 0.88)  # noqa: B023


def ridge(add, rng, x0, x1, ym, z):
    """Round ridge tiles along the top, each lapping the next."""
    n = max(2, round((x1 - x0) / 0.42))
    seg = (x1 - x0) / n
    arc = [(0.16 * math.cos(math.pi * k / 6), 0.12 * math.sin(math.pi * k / 6)) for k in range(7)]
    for i in range(n):
        a, b = x0 + i * seg, min(x0 + (i + 1) * seg + 0.05, x1)
        add(prism(arc, lambda p, k: (a + (b - a) * k, ym + p[0] * (1.07 - 0.07 * k),  # noqa: B023
                                     z + p[1] * (1.07 - 0.07 * k) + 0.025 * (1 - k))), ROOF, rng.uniform(0.82, 0.94))


def gable_roof(add, rng, x0, x1, y0, y1, z, rise):
    """A roof ridged along local x from x0 to x1, its eaves at y0 and y1 at height z, rising rise to the ridge."""
    ym = (y0 + y1) / 2
    for ya in (y0, y1):
        slope(add, rng, x0, x1, ya, ym, z, z + rise)
    ridge(add, rng, x0, x1, ym, z + rise)


# Buildings ----------------------------------------------------------------------------------------------------------

def clump(add, rng, x, y):
    """A clump of garden flowers: a mound of leaves, blossoms of one colour on it."""
    s, kind = rng.uniform(0.1, 0.16), rng.choice(FLOWER)
    add(cbox(x - s, x + s, y - s, y + s, 0.0, SINK + rng.uniform(0.08, 0.14), 0.03, rng, 0.02), LEAF,
        rng.uniform(0.75, 0.95))
    for _ in range(rng.randint(3, 5)):
        fx, fy, fz, b = x + rng.uniform(-s, s), y + rng.uniform(-s, s), SINK + rng.uniform(0.13, 0.28), rng.uniform(0.03, 0.045)
        add(cbox(fx - b, fx + b, fy - b, fy + b, fz - b, fz + b, 0.012, rng, 0.008), kind)


def spans(lo, hi, reach):
    """A window's centre in the free wall from lo to hi, if one fits there with its open shutters (reach each side)."""
    return [(lo + hi) / 2] if hi - lo >= 2 * reach else []


def barrel(add, rng, x, y):
    """A wooden barrel on the ground: two eight-sided drums, bellied at its middle, a dark hoop near each end."""
    eight = [(math.cos(a * math.tau / 8), math.sin(a * math.tau / 8)) for a in range(8)]
    tint = wood_tint(rng)
    for z0, z1, r0, r1 in ((SINK - 0.02, SINK + 0.36, 0.22, 0.26), (SINK + 0.36, SINK + 0.74, 0.26, 0.22)):
        add(prism(eight, lambda p, k: (x + p[0] * (r0 + (r1 - r0) * k), y + p[1] * (r0 + (r1 - r0) * k),  # noqa: B023
                                       z0 + (z1 - z0) * k)), WOOD, tint)  # noqa: B023
    for zh in (SINK + 0.1, SINK + 0.6):
        add(prism(eight, lambda p, k: (x + p[0] * 0.245, y + p[1] * 0.245, zh + 0.045 * k)), DARK, 0.9)  # noqa: B023


# The first three houses up the road's +x side (which scene.py then mirrors across the road, to stand on the screen's
# right from where the walk starts), after art/references/upgrade-path-behind.png (Eduardo, 2026-11-14), each with how
# far it stands back from the usual line: a two-storey house stepping down to a one-storey wing, and an ochre cottage
# under a roof of four slopes, in line 5.5 m back behind large walled gardens that reach to the road. The third, a
# white house up a flight of steps, wide enough for a window each side of its door, stands instead beside the house
# closing the square, facing up the road too (set back None).
LEFT_ROW = [
    (5.5, {"storeys": 2, "wing": 3.2, "porch": True, "garden": "stone", "deep": 6.8, "door": 0.9,
           "tint": (1.0, 0.95, 0.84), "boxes": 1.0, "tree": False}),
    (5.5, {"storeys": 1, "hip": True, "porch": False, "garden": "stone", "deep": 6.8, "tint": (1.0, 0.8, 0.56),
           "boxes": 1.0, "width": 5.7, "door": 0.0, "tree": False}),  # wide enough for a window each side of its door
    (None, {"storeys": 1, "raised": 0.6, "porch": False, "garden": None, "door": 0.0, "tint": (1.0, 1.0, 1.0),
            "width": 5.8, "face": math.pi}),
]


def house(cx, cy, z, yaw, w, d, h, rng, plan=None):
    """A cottage whose front (local -y) faces along yaw. rng is the hamlet's stream: it draws exactly what it always
    drew (the roof's rise, then the door's place), so the layout keeps still; the rest comes from the house's own.
    plan fixes any of its choices: storeys, porch, garden ("stone", "picket" or None), door (where along the front);
    and, for a house with a part to play: tint (its wash), deep (its garden's depth), wing (a one-storey wing this
    long off its -x end), hip (a roof of four slopes), raised (its floor, up a flight of steps), boxes (flowers under
    all its front windows and at its -x end), width (its own), face (its own yaw), tree (False: none in its garden)."""
    rise, door = rng.uniform(1.2, 1.7), rng.uniform(-w / 4, w / 4)
    own = random.Random(hash((round(cx, 2), round(cy, 2))))
    pick = {"tint": own.choices([t for t, _ in WASH], [p for _, p in WASH])[0],
            "storeys": 2 if w > 4.3 and own.random() < 0.4 else 1, "porch": own.random() < 0.35,
            "garden": ("stone" if own.random() < 0.6 else "picket") if own.random() < 0.55 else None, "door": door,
            "deep": 1.6, "wing": 0.0, "hip": False, "raised": 0.0, "boxes": None, "width": w, "face": yaw, "tree": True}
    pick.update(plan or {})
    tint, storeys, porch, garden, door, deep, wing, hip, raised, boxes, w, yaw, tree = (pick[k] for k in (
        "tint", "storeys", "porch", "garden", "door", "deep", "wing", "hip", "raised", "boxes", "width", "face", "tree"))
    floor = SINK + raised  # the ground floor's level
    top, plinth = h + floor + 2.5 * (storeys - 1), floor + 0.47
    odds = 0.8 if boxes is None else boxes  # of a flower box under a front window
    keep(cx, cy, yaw, -w / 2 - wing - 0.4, w / 2 + 0.4, -d / 2 - (deep + 0.3 if garden else 1.3), d / 2 + 0.4)

    def add(geom, mat, shade=1.0, fine=True):
        rgb = shade if isinstance(shade, tuple) else (shade,) * 3
        piece(cx, cy, z, yaw, *geom, mat, tuple(t * s for t, s in zip(tint, rgb)) if mat == WALL else rgb, fine)

    def moved(dx):  # add, for a part drawn as a building of its own dx along x (the wing)
        return lambda geom, mat, shade=1.0, fine=True: add(mapped(geom, lambda x, y, zz: (x + dx, y, zz)), mat, shade,
                                                            fine)

    stones = [0.0] + courses(own, SINK + 0.02, plinth, 2 + round(raised / 0.25))
    dw = d - 0.6  # the wing's depth
    # The walls, on a plinth of laid stone (open where the door stands, and where the wing joins), up to meet the
    # roof's underside (its 12 cm underlay, measured straight down): under a gable roof, up into the gables.
    eave = d / 2 + 0.35
    under = 0.12 * math.hypot(eave, rise) / eave
    meet = top if hip else top + rise * (1 - d / 2 / eave) - under - 0.005
    add(box(-w / 2, w / 2, -d / 2, d / 2, plinth - 0.05, meet), WALL, fine=False)
    add(box(-w / 2 - 0.02, w / 2 + 0.02, -d / 2 - 0.02, d / 2 + 0.02, 0, plinth), STONE, MORTAR, fine=False)
    masonry(add, own, -w / 2 - 0.02, w / 2 + 0.02, -d / 2 - 0.02, d / 2 + 0.02, stones,
            skip=[(0, door - 0.56, door + 0.56)] + ([(3, -dw / 2 - 0.02, dw / 2 + 0.02)] if wing else []))
    if hip:
        hip_roof(add, own, w / 2 + 0.35, d / 2 + 0.35, top, rise)
    else:
        add(prism([(-d / 2, top), (d / 2, top), (d / 2, meet), (0, top + rise - under - 0.005), (-d / 2, meet)],
                  lambda p, k: (-w / 2 + w * k, p[0], p[1])), WALL, fine=False)
        gable_roof(add, own, -w / 2 - 0.35, w / 2 + 0.35, -d / 2 - 0.35, d / 2 + 0.35, top, rise)
    if storeys > 1:  # a wooden band round it, along the floor between the storeys
        for wall, length in (("front", w), ("back", w), ("left", d), ("right", d)):
            wall_box(add, wall, w, d, -length / 2 - 0.03, length / 2 + 0.03, -0.02, 0.035, floor + 2.4, floor + 2.48,
                     WOOD, wood_tint(own, 0.85))
    # A stone chimney through the roof, near the ridge (at the wing's end, if it has one), under a capstone.
    x_ch = own.choice((-1, 1)) * own.uniform(w / 6, w / 3)
    if wing:
        x_ch = -w / 2 + 0.55
    z_hi = top + rise + 0.6
    add(box(x_ch - 0.24, x_ch + 0.24, -0.58, -0.08, top + rise * 0.3, z_hi), STONE, MORTAR, fine=False)
    masonry(add, own, x_ch - 0.24, x_ch + 0.24, -0.58, -0.08, courses(own, top + rise * 0.5, z_hi, 4))
    add(cbox(x_ch - 0.36, x_ch + 0.36, -0.7, 0.04, z_hi, z_hi + 0.09, 0.025, own, 0.008), STONE, stone_tint(own))
    add(cbox(x_ch - 0.2, x_ch + 0.2, -0.53, -0.13, z_hi + 0.09, z_hi + 0.2, 0.02), STONE, stone_tint(own))
    if hash((round(cx, 2), round(cy, 2), 4)) % 2:  # about half of them smoke (no draw from its stream: its look keeps)
        cs, sn = math.cos(yaw), math.sin(yaw)
        tx = cx + x_ch * cs + 0.33 * sn
        CHIMNEYS.append((tx if MIRROR is None else 2 * MIRROR - tx, cy + x_ch * sn - 0.33 * cs, z + z_hi + 0.25))
    front_door(add, own, w, d, door, porch, floor)
    # Windows sized to the house, each centred in a free stretch of wall, its open shutters 35 cm clear of the corner
    # and clear of the door: to the front either side of the door (where one fits), two behind, one in each end
    # (none where the wing stands); upstairs, one over the door and one either side of it (where one fits).
    edge = w / 2 - 0.35
    for k in range(storeys):
        zb = floor + 1.0 + 2.5 * k
        ww = min(0.8 if w >= 5 else 0.7 if w >= 4.2 else 0.6, 0.7 if k else 0.8)
        reach = ww + 0.135  # half a window's span: its frame and an open shutter
        gap = reach + 0.05 if k else 0.6  # kept free beside the door, or the window over it
        if k:
            window(add, own, "front", w, d, door, zb, ww, 0.9, own.random() < odds)
        for u in spans(-edge, door - gap, reach) + spans(door + gap, edge, reach):
            window(add, own, "front", w, d, u, zb, ww, 0.95, own.random() < odds)
        for u in spans(-edge, -0.05, reach) + spans(0.05, edge, reach) or [0.0]:
            window(add, own, "back", w, d, u, zb, ww, 0.95)
        for wall in ("right",) if wing else ("left", "right"):
            window(add, own, wall, w, d, 0.0, zb, 0.7, 0.9, wall == "left" and own.random() < (boxes or 0.0))
    if wing:  # one storey off the -x end, narrower than the house, under its own gable roof, its end window to the road's start
        wadd = moved(-w / 2 - wing / 2)
        weave = dw / 2 + 0.3
        wrise = rise * weave / eave
        wunder = 0.12 * math.hypot(weave, wrise) / weave
        wtop = h + floor
        wmeet = wtop + wrise * (1 - dw / 2 / weave) - wunder - 0.005
        wadd(box(-wing / 2, wing / 2 + 0.02, -dw / 2, dw / 2, plinth - 0.05, wmeet), WALL, fine=False)
        wadd(box(-wing / 2 - 0.02, wing / 2 + 0.02, -dw / 2 - 0.02, dw / 2 + 0.02, 0, plinth), STONE, MORTAR, fine=False)
        masonry(wadd, own, -wing / 2 - 0.02, wing / 2 + 0.02, -dw / 2 - 0.02, dw / 2 + 0.02, stones, skip=[(1, -9.0, 9.0)])
        wadd(prism([(-dw / 2, wtop), (dw / 2, wtop), (dw / 2, wmeet), (0, wtop + wrise - wunder - 0.005), (-dw / 2, wmeet)],
                   lambda p, k: (-wing / 2 + (wing + 0.02) * k, p[0], p[1])), WALL, fine=False)
        gable_roof(wadd, own, -wing / 2 - 0.3, wing / 2, -weave, weave, wtop, wrise)
        window(wadd, own, "left", wing, dw, 0.0, floor + 1.0, 0.8, 0.95)
        window(wadd, own, "front", wing, dw, 0.0, floor + 1.0, 0.7, 0.95, own.random() < odds)
        window(wadd, own, "back", wing, dw, 0.0, floor + 1.0, 0.7, 0.95)
    # A front garden: along its front a dry-stone wall between stone gateposts, or a picket fence; an arched wooden
    # gate at the door; the same wall, or fence, back to the house at each side; flowers inside and stepping stones
    # up to the door. A deep one has barrels by the house and flowers along the road side of its wall too.
    if garden:
        # As wide as the house and its wing: its sides leave the front corners and run on into the plinth, so they
        # meet the house.
        gy, xa, xb = -d / 2 - deep, -w / 2 - wing + 0.2, w / 2 - 0.2
        back_a, back_b = (-dw / 2 if wing else -d / 2) + 0.02, -d / 2 + 0.02
        g0, g1 = door - 0.55, door + 0.55
        if garden == "stone":
            s, top_w = 0.19, SINK + 0.55
            corners = [x for x, gate in ((xa, g0 - s), (xb, g1 + s)) if abs(gate - x) > 2 * s + 0.05]  # clear of a gatepost
            for x in corners + [g0 - s, g1 + s]:
                gatepost(add, own, x, gy, SINK + 0.82)
            for a, b in ((xa + s, g0 - 2 * s), (g1 + 2 * s, xb - s)):
                if b - a > 0.3:
                    dry_wall(add, own, a, b, gy, top_w)
            for xs, back_to in ((xa, back_a), (xb, back_b)):  # the sides: the same wall, turned to run back to the house
                dry_wall(lambda geom, mat, shade=1.0, fine=True: add(mapped(geom, lambda x, y, z: (xs + y, x, z)), mat,  # noqa: B023
                                                                      shade, fine),
                         own, gy + (s if xs in corners else 0.0), back_to, 0.0, top_w)
        else:
            corners = [x for x, gate in ((xa, g0 - 0.05), (xb, g1 + 0.05)) if abs(gate - x) > 0.15]
            for a, b in ((xa, g0 - 0.05), (g1 + 0.05, xb)):
                if b - a > 0.3:
                    picket(add, own, (a, gy), (b, gy))
            for x in corners + [g0 - 0.05, g1 + 0.05]:
                post(add, own, x, gy, SINK + 0.84)
            picket(add, own, (xa, back_a), (xa, gy + 0.05))
            picket(add, own, (xb, gy + 0.05), (xb, back_b))
        picket(add, own, (g0, gy), (g1, gy), 0.68, 0.16)
        x = xa + 0.35
        while x < xb - 0.35:
            if abs(x - door) > 0.75:
                clump(add, own, x, gy + 0.4)
                if deep > 2.5:
                    clump(add, own, x + own.uniform(-0.1, 0.1), gy - 0.5)
            x += own.uniform(0.35, 0.6)
        if deep > 2.5:  # beds along the inside of its side walls too
            for xs, back_to in ((xa + 0.4, back_a), (xb - 0.4, back_b)):
                y = gy + 0.9
                while y < back_to - 0.6:
                    clump(add, own, xs, y)
                    y += own.uniform(0.4, 0.65)
        if deep > 2.5:
            for bx in (door - 1.15, door - 1.7):
                barrel(add, own, bx, -d / 2 - 0.45)
        n = max(3, round(deep / 0.55))
        for k in range(n):
            y = gy + 0.45 + k * (-d / 2 - 0.55 - gy - 0.45) / (n - 1)
            add(cbox(door - 0.24, door + 0.24, y - 0.18, y + 0.18, SINK - 0.1, SINK + 0.03, 0.03, own, 0.03), STONE,
                stone_tint(own))
        if deep > 2.5:
            garden_life(add, own, xa, xb, gy, -d / 2, door, tree)


def jambs(add, rng, wall, w, d, u, r, z0, z1, o1=0.08):
    """Dressed stones up both sides of an opening from u - r to u + r, z0 to z1: long and short in turn."""
    zs = courses(rng, z0, z1, max(2, round((z1 - z0) / 0.32)))
    for side in (-1, 1):
        for k, (a, b) in enumerate(zip(zs, zs[1:])):
            edge, wide = u + side * r, 0.24 if (k + (side > 0)) % 2 else 0.16
            wall_box(add, wall, w, d, min(edge, edge + side * wide), max(edge, edge + side * wide), -0.05, o1, a + 0.007,
                     b - 0.007, STONE, stone_tint(rng), 0.02, rng, 0.006)


def voussoirs(add, rng, wall, w, d, u, spring, r, depth=0.17, o1=0.08, n=7):
    """The wedge stones of a round arch over u, springing at spring with inner radius r; the keystone stands out."""
    gap = 0.012 / r  # a joint, as an angle
    for i in range(n):
        a0, a1, key = math.pi * i / n + gap, math.pi * (i + 1) / n - gap, i == n // 2
        ro = r + depth + (0.05 if key else 0.0)
        quad = [(u + r * math.cos(a0), spring + r * math.sin(a0)), (u + ro * math.cos(a0), spring + ro * math.sin(a0)),
                (u + ro * math.cos(a1), spring + ro * math.sin(a1)), (u + r * math.cos(a1), spring + r * math.sin(a1))]
        add(on_wall(wall, w, d, quad, -0.05, o1 + (0.02 if key else 0.0)), STONE, stone_tint(rng))


def arched_window(add, rng, wall, w, d, u, z0, width, height, bars=True):
    """A round-headed window: glass set well back, stone jambs and an arch of wedge stones round it, a wooden mullion
    and transom, a stone sill."""
    r = width / 2
    spring = z0 + height - r
    add(on_wall(wall, w, d, arch(u, z0, width, height), -0.05, 0.015), GLASS)
    jambs(add, rng, wall, w, d, u, r, z0, spring)
    voussoirs(add, rng, wall, w, d, u, spring, r)
    if bars:
        wall_box(add, wall, w, d, u - 0.025, u + 0.025, -0.05, 0.045, z0, z0 + height - 0.03, WOOD, wood_tint(rng))
        wall_box(add, wall, w, d, u - r, u + r, -0.05, 0.045, spring - 0.025, spring + 0.025, WOOD, wood_tint(rng))
    wall_box(add, wall, w, d, u - r - 0.2, u + r + 0.2, -0.05, 0.16, z0 - 0.09, z0 - 0.005, STONE, stone_tint(rng), 0.025)


def ridge_line(add, rng, p0, p1, rx=0.13, ry=0.1):
    """Round ridge tiles up a hip from p0 to p1, each lapping the one below."""
    p0, p1 = Vector(p0), Vector(p1)
    run = (p1 - p0).length
    along = (p1 - p0) / run
    side = along.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = side.cross(along)
    if up.z < 0:
        up = -up
    arc = [(rx * math.cos(math.pi * k / 6), ry * math.sin(math.pi * k / 6)) for k in range(7)]
    n = max(2, round(run / 0.4))
    for i in range(n):
        a, b = run * i / n, min(run * (i + 1) / n + 0.05, run)
        add(prism(arc, lambda p, k: tuple(p0 + along * (a + (b - a) * k) + side * (p[0] * (1.07 - 0.07 * k))  # noqa: B023
                                          + up * (p[1] * (1.07 - 0.07 * k) + 0.025 * (1 - k)))),
            ROOF, rng.uniform(0.82, 0.94))


def hip_roof(add, rng, a, b, z, rise):
    """A roof of four slopes over a rectangle a by b to each side of the middle (a >= b), eaves at z, rising rise to a
    ridge along x (to a point, when a == b): a dark core with a 12 cm skirt at the eaves; on each slope, barrel tiles in
    columns that stop against the hips; round tiles up the hips and along the ridge."""
    r = a - b  # half the ridge
    low = [(-a, -b, z - 0.12), (a, -b, z - 0.12), (a, b, z - 0.12), (-a, b, z - 0.12),
           (-a, -b, z), (a, -b, z), (a, b, z), (-a, b, z)]
    sides = [(0, 3, 2, 1), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    if r < 0.01:
        add((low + [(0.0, 0.0, z + rise)], sides + [(4, 5, 8), (5, 6, 8), (6, 7, 8), (7, 4, 8)]), ROOF, 0.5, fine=False)
    else:
        add((low + [(-r, 0.0, z + rise), (r, 0.0, z + rise)], sides + [(4, 5, 9, 8), (6, 7, 8, 9), (5, 6, 9), (7, 4, 8)]),
            ROOF, 0.5, fine=False)
    length = math.hypot(b, rise)
    sy, sz = b / length, rise / length  # up a slope: every one runs b in to the ridge
    rows = max(2, round(length / 0.34))
    course = length / rows
    for face in range(4):
        half, eave = (a, b) if face % 2 == 0 else (b, a)  # the long slopes run along x, the ends along y
        cs, sn = math.cos(face * math.pi / 2), math.sin(face * math.pi / 2)
        cols = max(3, round(2 * half / 0.24))
        pitch = 2 * half / cols
        arc = [(pitch * 0.47 * math.cos(math.pi * k / 6), 0.07 * math.sin(math.pi * k / 6)) for k in range(7)]

        def at(x, t, h):
            py = -eave + sy * t - sz * h  # noqa: B023
            return x * cs - py * sn, x * sn + py * cs, z + sz * t + sy * h  # noqa: B023

        for j in range(cols):
            xc, shade = -half + (j + 0.5) * pitch, rng.uniform(0.9, 1.0)
            end = length * min(1.0, (half - abs(xc) - pitch * 0.47) / b)  # where the column runs into a hip
            i = 0
            while i * course < end - 0.05:
                t0, t1 = i * course - (0.07 if i == 0 else 0.0), min((i + 1) * course + 0.05, end)
                add(prism(arc, lambda p, k: at(xc + p[0] * (1.08 - 0.08 * k), t0 + (t1 - t0) * k,  # noqa: B023
                                               p[1] * (1.08 - 0.08 * k) + 0.03 * (1 - k))), ROOF, shade * rng.uniform(0.85, 1.0))
                i += 1
    for sx, sy_ in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        ridge_line(add, rng, (sx * a, sy_ * b, z), (sx * r, 0.0, z + rise))
    if r >= 0.01:
        ridge(add, rng, -r, r, 0.0, z + rise)


def church(cx, cy, z):
    """The church: its nave along local x, the gable end and door facing +x (the road); the bell tower at its front
    corner on the +y side (up the road)."""
    own = random.Random(hash((round(cx, 2), round(cy, 2), 2)))  # numbers only: a word's hash changes run to run
    keep(cx, cy, 0.0, -5.4, 6.2, -3.4, 3.4)  # the nave and the step before its door
    keep(cx + 3.7, cy + 4.3, 0.0, -1.6, 1.6, -1.6, 1.6)  # the tower

    def add(geom, mat, shade=1.0, fine=True, at=(0.0, 0.0)):
        piece(cx + at[0], cy + at[1], z, 0, *geom, mat, shade if isinstance(shade, tuple) else (shade,) * 3, fine)

    # The nave on a plinth of laid stone (open at the door, and where the tower stands against it), its gables up to
    # the roof's underside, under barrel tiles.
    plinth, rise = SINK + 0.55, 2.0
    under = 0.12 * math.hypot(3.3, rise) / 3.3
    meet = 4.6 + rise * (1 - 3 / 3.3) - under - 0.005
    add(box(-5, 5, -3, 3, plinth - 0.05, meet), WALL, fine=False)
    add(box(-5.02, 5.02, -3.02, 3.02, 0, plinth), STONE, MORTAR, fine=False)
    masonry(add, own, -5.02, 5.02, -3.02, 3.02, [0.0] + courses(own, SINK + 0.02, plinth, 2),
            skip=[(1, -1.0, 1.0), (2, -5.1, -2.36)])
    add(prism([(-3, 4.6), (3, 4.6), (3, meet), (0, 4.6 + rise - under - 0.005), (-3, meet)],
              lambda p, k: (-5 + 10 * k, p[0], p[1])), WALL, fine=False)
    gable_roof(add, own, -5.3, 5.3, -3.3, 3.3, 4.6, rise)
    # Its door: planks under a round head, set back in an arch of wedge stones, iron straps, a ring; a stone step.
    r, spring = 0.65, SINK + 2.75 - 0.65
    jambs(add, own, "right", 10, 6, 0.0, r, SINK, spring, 0.1)
    voussoirs(add, own, "right", 10, 6, 0.0, spring, r, 0.2, 0.1, 9)
    head = lambda u: spring + math.sqrt(max(r * r - u * u, 0.0))  # noqa: E731
    for k in range(7):
        a, b = -r + 2 * r * k / 7 + 0.004, -r + 2 * r * (k + 1) / 7 - 0.004
        add(on_wall("right", 10, 6, [(a, SINK), (b, SINK), (b, head(b)), (a, head(a))], -0.05, 0.03), WOOD,
            wood_tint(own))
    for zs in (SINK + 0.45, SINK + 1.55):
        wall_box(add, "right", 10, 6, -r + 0.06, r - 0.06, 0.03, 0.05, zs, zs + 0.06, DARK)
    wall_box(add, "right", 10, 6, 0.28, 0.36, 0.03, 0.08, SINK + 1.0, SINK + 1.1, BRONZE, 0.7)
    wall_box(add, "right", 10, 6, -1.05, 1.05, 0.0, 0.6, 0.0, SINK + 0.15, STONE, stone_tint(own), 0.03, own, 0.012)
    # A round-headed window over it, and more down both sides.
    arched_window(add, own, "right", 10, 6, 0.0, 3.75, 0.9, 1.5, bars=False)
    for wall, spots in (("front", (-3.2, -0.6, 2.0)), ("back", (-1.6, 0.9, 3.4))):  # back: clear of the tower
        for u in spots:
            arched_window(add, own, wall, 10, 6, u, 1.8, 0.8, 1.8)
    # The tower: plain walls up to the belfry, its clock just over the nave's eaves (raised once to clear a house in
    # front, back to this once the church moved beside the market with nothing in front of it: Eduardo, 2026-11-14); the belfry stands open on four corner pillars round a bronze bell; a clock face on the two sides
    # that look up the road and over it, a stone band at each stage, a tiled spire.
    at, shaft = (3.7, 4.3), 6.4
    clock = shaft - 1.0

    def tower(geom, mat, shade=1.0, fine=True):
        add(geom, mat, shade, fine, at)

    tower(box(-1.3, 1.3, -1.3, 1.3, plinth - 0.05, shaft), WALL, fine=False)
    tower(box(-1.32, 1.32, -1.32, 1.32, 0, plinth), STONE, MORTAR, fine=False)
    masonry(tower, own, -1.32, 1.32, -1.32, 1.32, [0.0] + courses(own, SINK + 0.02, plinth, 2), skip=[(0, -2.0, 2.0)])
    for zb in (4.4, shaft):
        tower(cbox(-1.4, 1.4, -1.4, 1.4, zb - 0.12, zb + 0.06, 0.03), STONE, stone_tint(own))
    for sx in (-1, 1):
        for sy in (-1, 1):
            tower(box(sx * 1.3 - (0.42 if sx > 0 else 0), sx * 1.3 + (0.42 if sx < 0 else 0),
                      sy * 1.3 - (0.42 if sy > 0 else 0), sy * 1.3 + (0.42 if sy < 0 else 0), shaft, shaft + 1.85), WALL,
                  fine=False)
    tower(box(-1.38, 1.38, -1.38, 1.38, shaft + 1.85, shaft + 2.2), WALL, fine=False)
    tower(prism([(0.3 * math.cos(a * math.tau / 8), 0.3 * math.sin(a * math.tau / 8)) for a in range(8)],
                lambda p, k: (p[0] * (1 - 0.45 * k), p[1] * (1 - 0.45 * k), shaft + 0.45 + 0.6 * k)), BRONZE, 0.75)
    tower(box(-0.06, 0.06, -0.06, 0.06, shaft + 1.05, shaft + 1.85), WOOD)
    disc = lambda rr: [(rr * math.cos(a * math.tau / 16), clock + rr * math.sin(a * math.tau / 16)) for a in range(16)]  # noqa: E731
    for wall in ("back", "right"):  # the tower's +y face (up the road) and +x (over it)
        tower(on_wall(wall, 2.6, 2.6, disc(0.62), -0.05, 0.05), DARK)
        tower(on_wall(wall, 2.6, 2.6, disc(0.55), -0.05, 0.07), WHITE)
        for k in range(12):  # the hour marks
            hu, hz = 0.46 * math.cos(k * math.tau / 12), clock + 0.46 * math.sin(k * math.tau / 12)
            wall_box(tower, wall, 2.6, 2.6, hu - 0.022, hu + 0.022, 0.07, 0.085, hz - 0.022, hz + 0.022, DARK)
        tower(on_wall(wall, 2.6, 2.6, rect(-0.03, 0.03, clock - 0.02, clock + 0.42), -0.05, 0.09), DARK)
        tower(on_wall(wall, 2.6, 2.6, rect(-0.03, 0.3, clock - 0.03, clock + 0.03), -0.05, 0.09), DARK)
    hip_roof(tower, own, 1.5, 1.5, shaft + 2.2, 2.8)
    tower(cbox(-0.07, 0.07, -0.07, 0.07, shaft + 4.9, shaft + 5.3, 0.02), BRONZE, 0.75)  # the finial on its point


# Trees, gardens, the square -----------------------------------------------------------------------------------------

def eight(r):
    """An eight-sided outline, r to its corners, its flat sides square to the axes."""
    return [(r * math.cos((k + 0.5) * math.tau / 8), r * math.sin((k + 0.5) * math.tau / 8)) for k in range(8)]


def fruit_tree(add, rng, x, y, height=3.4, fruit=ORANGE):
    """A small fruit tree: a stout trunk leaning a little, two boughs, a round crown of leafy lumps (in the woods'
    colour, so it sways with them), fruit dotted over it."""
    lx, ly, fork = rng.uniform(-0.15, 0.15), rng.uniform(-0.15, 0.15), SINK + height * 0.45
    add(prism(eight(0.14), lambda p, k: (x + p[0] * (1 - 0.4 * k) + lx * k, y + p[1] * (1 - 0.4 * k) + ly * k, fork * k)),
        WOOD, wood_tint(rng, 0.6))
    tx, ty, a = x + lx, y + ly, rng.uniform(0, math.tau)
    for ang in (a, a + math.pi + rng.uniform(-0.5, 0.5)):
        bx, by = tx + 0.55 * math.cos(ang), ty + 0.55 * math.sin(ang)
        add(prism(eight(0.07), lambda p, k: (tx + (bx - tx) * k + p[0] * (1 - 0.5 * k),  # noqa: B023
                                             ty + (by - ty) * k + p[1] * (1 - 0.5 * k), fork + 0.75 * k)), WOOD,
            wood_tint(rng, 0.6))
    cz, r = SINK + height * 0.72, height * 0.24
    lumps = [(0.0, 0.0, 0.15, 1.0)] + [(0.7 * r * math.cos(a + k * math.tau / 5), 0.7 * r * math.sin(a + k * math.tau / 5),
                                        rng.uniform(-0.2, 0.15), rng.uniform(0.6, 0.78)) for k in range(5)]
    for dx, dy, dz, s in lumps:
        add(ball(tx + dx, ty + dy, cz + dz * r, r * s, seg=8, rings=5), FOLIAGE, rng.uniform(0.85, 1.0))
    for _ in range(12):  # round its crown, most on its upper half
        t, ph = rng.uniform(0, math.tau), rng.uniform(-0.3, 0.9)
        add(ball(tx + 1.02 * r * math.cos(ph) * math.cos(t), ty + 1.02 * r * math.cos(ph) * math.sin(t),
                 cz + 0.92 * r * math.sin(ph), 0.065, seg=6, rings=3), fruit, rng.uniform(0.85, 1.0))


def bench(add, rng, x, y, facing):
    """A wooden bench whose front faces along yaw facing (as a building's does): three planks to sit on, two to lean
    on, on stout legs."""
    cs, sn = math.cos(facing), math.sin(facing)
    f = lambda u, v, z: (x + u * cs - v * sn, y + u * sn + v * cs, z)  # noqa: E731
    pieces = [cbox(s * 0.68 - 0.05, s * 0.68 + 0.05, -0.2, 0.2, 0.0, SINK + 0.42, 0.012) for s in (-1, 1)]
    pieces += [cbox(-0.85, 0.85, -0.22 + k * 0.145, -0.09 + k * 0.145, SINK + 0.42, SINK + 0.47, 0.008) for k in range(3)]
    pieces += [cbox(s * 0.68 - 0.045, s * 0.68 + 0.045, 0.2, 0.26, SINK + 0.42, SINK + 0.88, 0.01) for s in (-1, 1)]
    pieces += [cbox(-0.85, 0.85, 0.21, 0.25, SINK + z0, SINK + z0 + 0.09, 0.008) for z0 in (0.6, 0.76)]
    tint = wood_tint(rng)
    for g in pieces:
        add(mapped(g, f), WOOD, tint)


def wheelbarrow(add, rng, x, y, facing):
    """A wooden wheelbarrow, its wheel to the front (facing as a building's does), two pumpkins in it."""
    cs, sn = math.cos(facing), math.sin(facing)
    f = lambda u, v, z: (x + u * cs - v * sn, y + u * sn + v * cs, z)  # noqa: E731
    tint = wood_tint(rng)
    add(mapped(prism([(-0.42, SINK + 0.34), (0.38, SINK + 0.34), (0.55, SINK + 0.64), (-0.6, SINK + 0.64)],
                     lambda p, k: (-0.3 + 0.6 * k, p[0], p[1])), f), WOOD, tint)  # the tray, flaring up
    add(mapped(prism(eight(0.18), lambda p, k: (-0.035 + 0.07 * k, -0.62 + p[0], SINK + 0.18 + p[1])), f), WOOD,
        wood_tint(rng, 0.55))  # the wheel
    for s in (-1, 1):
        add(mapped(cbox(s * 0.22 - 0.025, s * 0.22 + 0.025, 0.3, 1.05, SINK + 0.5, SINK + 0.55, 0.008), f), WOOD, tint)
        add(mapped(cbox(s * 0.22 - 0.025, s * 0.22 + 0.025, 0.3, 0.35, 0.0, SINK + 0.38, 0.008), f), WOOD, tint)
    for s in (-1, 1):
        add(mapped(ball(s * 0.11, -0.05, SINK + 0.72, 0.13, rz=0.09, seg=10, rings=4, rib=0.1), f), ORANGE,
            rng.uniform(0.85, 1.0))


def veg_bed(add, rng, x, y, lu, lv):
    """A raised bed lu by lv, centred on (x, y), square to the axes: a plank frame round dark soil and, in rows across
    it, cabbages, lettuces and the feathery tops of carrots."""
    x0, x1, y0, y1 = x - lu / 2, x + lu / 2, y - lv / 2, y + lv / 2
    add(cbox(x0 + 0.04, x1 - 0.04, y0 + 0.04, y1 - 0.04, 0.0, SINK + 0.17, 0.01), WOOD, (0.36, 0.28, 0.22))
    for a, b, c0, c1 in ((x0, x1, y0, y0 + 0.05), (x0, x1, y1 - 0.05, y1), (x0, x0 + 0.05, y0 + 0.05, y1 - 0.05),
                         (x1 - 0.05, x1, y0 + 0.05, y1 - 0.05)):
        add(cbox(a, b, c0, c1, 0.0, SINK + 0.22, 0.01), WOOD, wood_tint(rng, 0.85))
    rows = max(2, int((lv - 0.1) / 0.3))
    for i in range(rows):
        ry, kind = y0 + 0.05 + (i + 0.5) * (lv - 0.1) / rows, ("cabbage", "lettuce", "carrot")[i % 3]
        n = max(2, int((lu - 0.1) / 0.28))
        for j in range(n):
            rx = x0 + 0.05 + (j + 0.5) * (lu - 0.1) / n + rng.uniform(-0.02, 0.02)
            if kind == "carrot":
                for s in (-1, 1):
                    add(cbox(rx + s * 0.03 - 0.008, rx + s * 0.03 + 0.008, ry - 0.008, ry + 0.008, SINK + 0.17,
                             SINK + 0.17 + rng.uniform(0.12, 0.18), 0.002), LEAF, rng.uniform(0.85, 1.0))
            else:
                r = 0.1 if kind == "cabbage" else 0.085
                add(ball(rx, ry, SINK + 0.17 + r * 0.7, r, rz=r * 0.8, seg=7), GREEN,
                    rng.uniform(0.7, 0.8) if kind == "cabbage" else rng.uniform(0.9, 1.0))


def garden_life(add, rng, xa, xb, gy, gb, door, tree=True):
    """What grows and lies about in a large garden, in the house's axes (its front wall at gy, the house at gb, the
    path to the door at x = door): on the wider side of the path a fruit tree near the wall (if tree) and a vegetable
    bed nearer the house, a wheelbarrow across the path from the bed if there's room; a bench against the house."""
    sides = sorted([(xa + 0.45, door - 0.6), (door + 0.6, xb - 0.45)], key=lambda s: s[1] - s[0], reverse=True)
    (w0, w1), (n0, n1) = sides
    if w1 - w0 > 1.2:
        mid = (w0 + w1) / 2
        if tree:
            fruit_tree(add, rng, mid, gy + 2.1, rng.uniform(3.0, 3.6), rng.choice((ORANGE, RED, F_YELLOW)))
        veg_bed(add, rng, mid, gy + 4.3, min(w1 - w0 - 0.2, 2.2), 1.1)
        if n1 - n0 > 1.0:
            wheelbarrow(add, rng, (n0 + n1) / 2, gy + 4.3, rng.uniform(-0.5, 0.5))
    if xb - 0.3 - (door + 0.75) >= 1.7:  # beside the door, or past the barrels the other side of it
        bench(add, rng, door + 1.6, gb - 0.55, 0.0)
    elif door - 2.0 - (xa + 0.3) >= 1.7:
        bench(add, rng, door - 2.85, gb - 0.55, 0.0)


def fountain(add, rng, x, y):
    """A stone fountain: an eight-sided basin of dressed stone round still water, capstones along its rim; in its
    middle a column bearing a brimming bowl, a stone knob on top."""
    R, T, H = 1.5, 0.3, SINK + 0.5  # the basin's radius to the middle of a side, its wall's thickness, its rim
    add(prism(eight(R / math.cos(math.pi / 8)), lambda p, k: (x + p[0], y + p[1], (SINK + 0.06) * k)), STONE, MORTAR,
        fine=False)
    add(prism(eight((R - T) / math.cos(math.pi / 8) + 0.03), lambda p, k: (x + p[0], y + p[1], SINK + 0.06 + 0.3 * k)),
        GLASS)
    side = 2 * R * math.tan(math.pi / 8)
    for k in range(8):
        a = k * math.tau / 8
        f = lambda u, v, z: (x + (R - T / 2 + v) * math.cos(a) - u * math.sin(a),  # noqa: E731,B023
                             y + (R - T / 2 + v) * math.sin(a) + u * math.cos(a), z)  # noqa: B023
        add(mapped(cbox(-side / 2, side / 2, -T / 2, T / 2, 0.0, H, 0.025, rng, 0.006), f), STONE, stone_tint(rng))
        add(mapped(cbox(-side / 2 - 0.04, side / 2 + 0.04, -T / 2 - 0.05, T / 2 + 0.05, H, H + 0.09, 0.025), f), STONE,
            stone_tint(rng))
    add(prism(eight(0.2), lambda p, k: (x + p[0], y + p[1], SINK + 0.06 + 1.2 * k)), STONE, stone_tint(rng))
    add(prism(eight(0.7), lambda p, k: (x + p[0] * (0.35 + 0.65 * k), y + p[1] * (0.35 + 0.65 * k), SINK + 1.2 + 0.22 * k)),
        STONE, stone_tint(rng))
    add(prism(eight(0.6), lambda p, k: (x + p[0], y + p[1], SINK + 1.36 + 0.07 * k)), GLASS)
    add(prism(eight(0.07), lambda p, k: (x + p[0], y + p[1], SINK + 1.42 + 0.25 * k)), STONE, stone_tint(rng))
    add(ball(x, y, SINK + 1.75, 0.11, seg=8), STONE, stone_tint(rng))


def square(x0, x1, y0, y1, fx, fy, court=None):
    """The square, x0 to x1 by y0 to y1 in world space, on level ground at 0: granite setts in rows across it, each its
    own grey on a dark bed (its joints), leaving out wherever a house or garden already stands (so lay it after them);
    the fountain at (fx, fy), benches round it facing the water, and orange trees down its -x side. court, (edge, x1,
    y1): its setts carried on from its last row up to y1, each row from edge(y) (a road's side, say) to x1 (as up to a
    door off the square)."""
    rng = random.Random(hash((round(fx, 2), round(fy, 2), 3)))

    def add(geom, mat, shade=1.0, fine=True):
        piece(0.0, 0.0, -SINK, 0.0, *geom, mat, shade if isinstance(shade, tuple) else (shade,) * 3, fine)

    def setts(x0, x1, y, y1):  # rows from y up to y1, each from x0(its middle) to x1; returns where they stopped
        while y < y1 - 0.1:
            h = min(rng.uniform(0.38, 0.5), y1 - y)
            x = x0(y + h / 2)
            while x < x1 - 0.1:
                length = min(rng.uniform(0.42, 0.75), x1 - x)
                if x1 - (x + length) < 0.2:
                    length = x1 - x
                if not blocked(x + length / 2, y + h / 2, 0.05):
                    parts.append(([(x, y, 0.03), (x + length, y, 0.03), (x + length, y + h, 0.03), (x, y + h, 0.03)],
                                  [(0, 1, 2, 3)], PAVING, (0.5, 0.46, 0.42), True))
                    add(cbox(x + 0.015, x + length - 0.015, y + 0.015, y + h - 0.015, SINK + 0.02,
                             SINK + 0.08 + rng.uniform(0.0, 0.02), 0.025, rng, 0.008), STONE, stone_tint(rng))
                x += length
            y += h
        return y

    top = setts(lambda _: x0, x1, y0, y1)
    fountain(add, rng, fx, fy)
    for bx, by, facing in ((fx - 3.1, fy, math.pi / 2), (fx + 3.1, fy, -math.pi / 2), (fx, fy - 3.1, math.pi)):
        bench(add, rng, bx, by, facing)
    for ty in (y1 - 2.4, y0 + 1.8):
        fruit_tree(add, rng, x0 + 1.6, ty, 3.6, ORANGE)
    if court:  # on from the square's last row, so no seam between them
        edge, cx1, cy1 = court
        setts(edge, cx1, top, cy1)
        keep(0.0, 0.0, 0.0, edge(top), cx1, top, cy1)
    keep(0.0, 0.0, 0.0, x0, x1, y0, y1)


# The market ---------------------------------------------------------------------------------------------------------

def ball(x, y, z, rx, ry=None, rz=None, seg=7, rings=4, rib=0.0):
    """A faceted ball (a fruit, an onion, a garlic bulb; a pumpkin, with rib pulling every other meridian in): seg
    round its middle, rings from pole to pole, rx, ry and rz its radii."""
    ry, rz = ry or rx, rz or rx
    verts = [(x, y, z - rz)]
    for i in range(1, rings):
        a = math.pi * i / rings - math.pi / 2
        for k in range(seg):
            r = 1.0 - rib * (k % 2)
            verts.append((x + rx * r * math.cos(a) * math.cos(math.tau * k / seg),
                          y + ry * r * math.cos(a) * math.sin(math.tau * k / seg), z + rz * math.sin(a)))
    verts.append((x, y, z + rz))
    top, faces = len(verts) - 1, [(0, 1 + (k + 1) % seg, 1 + k) for k in range(seg)]
    for i in range(rings - 2):
        r0, r1 = 1 + i * seg, 1 + (i + 1) * seg
        faces += [(r0 + k, r0 + (k + 1) % seg, r1 + (k + 1) % seg, r1 + k) for k in range(seg)]
    last = 1 + (rings - 2) * seg
    return verts, faces + [(last + k, last + (k + 1) % seg, top) for k in range(seg)]


def crate(add, f, w, d, h, tint):
    """A slatted crate w wide, d deep and h tall, drawn in its own axes (a corner at the origin) and placed by f."""
    t, pieces = 0.014, [cbox(0.0, w, 0.0, d, 0.0, 0.018, 0.005)]
    for z0, z1 in ((0.018, h * 0.47), (h * 0.57, h)):  # two slats a side, a gap between
        pieces += [cbox(0.0, w, 0.0, t, z0, z1, 0.004), cbox(0.0, w, d - t, d, z0, z1, 0.004),
                   cbox(0.0, t, t, d - t, z0, z1, 0.004), cbox(w - t, w, t, d - t, z0, z1, 0.004)]
    for x, y in ((0.0, 0.0), (w - 0.03, 0.0), (0.0, d - 0.03), (w - 0.03, d - 0.03)):  # the corner posts
        pieces.append(cbox(x, x + 0.03, y, y + 0.03, 0.0, h, 0.006))
    for g in pieces:
        add(mapped(g, f), PAVING, tint)


def heap(add, rng, f, w, d, kind):
    """One kind of produce heaped in a crate (in the crate's axes, as crate() draws it): a layer on its floor and a
    smaller one on that, standing a little over the rim."""
    def put(geom, mat, tint=1.0):
        add(mapped(geom, f), mat, tint)

    floor = 0.018
    if kind == "carrot":  # lying front to back, points toward the front, their leaves standing up at the back
        for k in range(7):
            x, z = 0.035 + (w - 0.07) * (k + 0.5) / 7, floor + 0.02 + rng.uniform(0.0, 0.05)
            put(prism([(0.019 * math.cos(a * math.tau / 5), 0.019 * math.sin(a * math.tau / 5)) for a in range(5)],
                      lambda p, k_: (x + p[0] * (0.15 + 0.85 * k_), 0.02 + (d - 0.11) * k_, z + p[1] * (0.15 + 0.85 * k_))),  # noqa: B023
                ORANGE, rng.uniform(0.85, 1.0))
            for s in (-1, 1):
                put(cbox(x + s * 0.01 - 0.006, x + s * 0.01 + 0.006, d - 0.1, d - 0.075, z, z + rng.uniform(0.11, 0.16),
                         0.002), LEAF, rng.uniform(0.8, 1.0))
        return
    if kind == "grapes":  # bunches of small round grapes
        for bx, by in ((0.28, 0.3), (0.72, 0.32), (0.3, 0.72), (0.7, 0.7)):
            for dx, dy, dz in ((0, 0, 0.05), (-0.02, 0, 0.032), (0.02, 0, 0.032), (0, 0.02, 0.032), (0, -0.02, 0.032),
                               (-0.01, 0.012, 0.014), (0.012, -0.01, 0.014), (0, 0, -0.004)):
                put(ball(w * bx + dx, d * by + dy, floor + 0.035 + dz, 0.02, seg=5, rings=3), PURPLE, rng.uniform(0.82, 1.0))
        return
    if kind == "cabbage":  # two heads, a few loose outer leaves round them
        for bx in (0.27, 0.73):
            put(ball(w * bx, d * 0.5, floor + 0.07, 0.075, rz=0.068, seg=8), GREEN, rng.uniform(0.75, 0.85))
            for a in range(3):
                ang = a * math.tau / 3 + rng.uniform(0, 1)
                lx, ly = w * bx + 0.07 * math.cos(ang), d * 0.5 + 0.07 * math.sin(ang)
                put(cbox(lx - 0.04, lx + 0.04, ly - 0.04, ly + 0.04, floor + 0.01, floor + 0.05, 0.012, rng, 0.012), GREEN,
                    rng.uniform(0.62, 0.72))
        return
    r, rz, mat, base = {"orange": (0.045, 0.045, ORANGE, None), "lemon": (0.043, 0.032, F_YELLOW, None),
                        "apple": (0.044, 0.04, RED, None), "tomato": (0.038, 0.031, RED, None),
                        "pear": (0.034, 0.034, GREEN, None), "potato": (0.044, 0.03, PAVING, (0.74, 0.58, 0.4)),
                        "onion": (0.042, 0.04, ORANGE, (0.92, 0.66, 0.44))}[kind]
    pitch = 2 * r + 0.006
    nx, ny = max(1, int((w - 0.03) / pitch)), max(1, int((d - 0.03) / pitch))
    for layer in range(2):
        for i in range(nx - layer):
            for j in range(ny - layer):
                x = (w - (nx - 1) * pitch) / 2 + (i + 0.5 * layer) * pitch + rng.uniform(-0.005, 0.005)
                y = (d - (ny - 1) * pitch) / 2 + (j + 0.5 * layer) * pitch + rng.uniform(-0.005, 0.005)
                z = floor + rz + layer * rz * 1.45 + rng.uniform(0.0, 0.008)
                s = rng.uniform(0.82, 1.0)
                shade = tuple(c * s for c in base) if base else s
                put(ball(x, y, z, r, rz if kind in ("lemon", "potato") else r, rz), mat, shade)
                if kind == "pear":  # its narrower top
                    put(ball(x, y, z + rz * 1.15, r * 0.62), mat, shade)
                if kind == "tomato":  # the green star where its stalk was
                    put(cbox(x - 0.013, x + 0.013, y - 0.013, y + 0.013, z + rz - 0.004, z + rz + 0.008, 0.003), LEAF)


# The market's stalls: each its own awning (its colour in stripes with cream) and its own produce, front row then back
# row, left to right as seen from the road. The first as art/references/market-stand.png has it; the greengrocer's; the
# fruit seller's.
STALLS = [
    ((ROOF, 1.0), ("orange", "lemon", "apple", "grapes", "cabbage", "carrot"),
     ("orange", "tomato", "pear", "tomato", "grapes", "carrot")),
    ((GREEN, 0.7), ("cabbage", "carrot", "tomato", "potato", "onion", "cabbage"),
     ("carrot", "tomato", "onion", "potato", "cabbage", "carrot")),
    ((GLASS, 1.0), ("apple", "pear", "orange", "lemon", "grapes", "apple"),
     ("orange", "apple", "lemon", "pear", "grapes", "orange")),
]


def stall(cx, cy, z, yaw, look=0):
    """A market stall (art/references/market-stand.png): a wooden frame under a striped awning with a scalloped edge;
    a counter with a rack tilted toward the road, two rows of six crates of fruit and vegetables on it; a shelf below
    with a sack of potatoes, a basket of onions and a crate of apples; two crates stacked beside it, pumpkins on the
    grass, a braid of garlic at its corner. Its front (local -y) faces along yaw, give or take a little; it stands
    about 2.8 m wide. look picks its awning and produce from STALLS."""
    own = random.Random(hash((round(cx, 2), round(cy, 2), 1)))  # numbers only: a word's hash changes run to run
    yaw += own.uniform(-0.04, 0.04)
    (awning, shade), *rows = STALLS[look]
    keep(cx, cy, yaw, -1.45, 1.45, -1.15, 0.65)

    def add(geom, mat, shade=1.0, fine=True):
        piece(cx, cy, z, yaw, *geom, mat, shade if isinstance(shade, tuple) else (shade,) * 3, fine)

    g = SINK  # the ground
    # The frame: two tall posts behind under a beam, two shorter in front.
    back_top, front_top = g + 2.45, g + 2.1
    for x in (-1.15, 1.15):
        add(cbox(x - 0.06, x + 0.06, 0.42, 0.54, 0.0, back_top, 0.015), WOOD, wood_tint(own))
        add(cbox(x - 0.06, x + 0.06, -0.58, -0.46, 0.0, front_top, 0.015), WOOD, wood_tint(own))
    add(cbox(-1.38, 1.38, 0.4, 0.58, back_top - 0.02, back_top + 0.12, 0.02), WOOD, wood_tint(own, 0.9))
    # The awning: from the beam down past the front posts, in seven stripes, terracotta and cream, each ending in a
    # scalloped flap hanging along the front; rails under it along the sides.
    ya, za, yb, zb = 0.56, back_top + 0.12, -0.92, g + 1.98
    length = math.hypot(yb - ya, zb - za)
    sy, sz = (yb - ya) / length, (zb - za) / length  # down the awning
    at = lambda x, t, h: (x, ya + sy * t + sz * h, za + sz * t - sy * h)  # noqa: E731  along, down it, up out of it
    width = 2.64 / 7
    for k in range(7):
        x0, x1 = -1.32 + k * width, -1.32 + (k + 1) * width
        mat, tint = (awning, shade) if k % 2 == 0 else (WALL, (1.0, 0.93, 0.8))
        add(mapped(cbox(x0 + 0.002, x1 - 0.002, 0.0, length, -0.025, 0.0, 0.006), at), mat, tint)
        r, xm, zc = (x1 - x0) / 2, (x0 + x1) / 2, zb - 0.1
        flap = [(x0, zb), (x1, zb)] + [(xm + r * math.cos(math.pi * a / 6), zc - r * math.sin(math.pi * a / 6)) for a in range(7)]
        add(prism(flap, lambda p, k_: (p[0], yb - 0.012 + 0.024 * k_, p[1])), mat, tint)
    t_front = (ya - (-0.52)) / -sy  # how far down the awning the front posts stand
    for x in (-1.15, 1.15):
        add(mapped(cbox(x - 0.045, x + 0.045, 0.02, t_front + 0.05, -0.11, -0.025, 0.012), at), WOOD, wood_tint(own, 0.9))
    # The counter: planked ends, a planked back, a shelf low down; on top, the rack, tilted toward the road, with a
    # board along its front, and on it two rows of six crates, each of one kind.
    rise, deep = 0.42, 0.88
    tilt = math.atan2(rise, deep)
    rack_len = math.hypot(rise, deep)
    rack = lambda x, s, h: (x, -0.5 + s * math.cos(tilt) - h * math.sin(tilt), g + 0.9 + s * math.sin(tilt) + h * math.cos(tilt))  # noqa: E731
    for x in (-1.08, 1.08):
        for k in range(3):
            y0, y1 = -0.5 + k * 0.3, -0.5 + (k + 1) * 0.3 - 0.01
            add(cbox(x - 0.03, x + 0.03, y0, y1, 0.0, g + 0.9 + rise * (y0 + 0.5) / deep, 0.008), WOOD, wood_tint(own, 0.85))
    for k in range(7):
        x0 = -1.05 + k * 0.3
        add(cbox(x0 + 0.004, x0 + 0.296, 0.34, 0.38, 0.0, g + 1.28, 0.008), WOOD, wood_tint(own, 0.8))
    add(cbox(-1.05, 1.05, -0.44, 0.34, g + 0.26, g + 0.29, 0.008), WOOD, wood_tint(own, 0.9))
    add(mapped(cbox(-1.06, 1.06, -0.02, rack_len + 0.02, -0.035, 0.0, 0.008), rack), WOOD, wood_tint(own, 0.9))
    add(mapped(cbox(-1.06, 1.06, -0.045, -0.005, -0.12, 0.06, 0.008), rack), WOOD, wood_tint(own))
    cw, cd = (2.08 - 5 * 0.012) / 6, (rack_len - 0.04) / 2 - 0.01
    for r, kinds in enumerate(rows):
        for k, kind in enumerate(kinds):
            X, S = -1.04 + k * (cw + 0.012), 0.01 + r * (cd + 0.01)
            f = lambda x, y, h: rack(X + x, S + y, h)  # noqa: E731,B023
            crate(add, f, cw, cd, 0.12, own.uniform(0.9, 1.0))
            heap(add, own, f, cw, cd, kind)
    # On the shelf: a sack of potatoes, a basket of onions, a crate of apples.
    shelf = g + 0.29
    add(cbox(-0.8, -0.4, -0.3, 0.12, shelf, shelf + 0.34, 0.07, own, 0.02), PAVING, (0.92, 0.82, 0.66))
    for k in range(6):
        px, py = -0.72 + 0.12 * (k % 3) + own.uniform(-0.02, 0.02), -0.17 + 0.13 * (k // 3) + own.uniform(-0.02, 0.02)
        add(ball(px, py, shelf + 0.36, 0.04, 0.032, 0.028, seg=6, rings=3), PAVING, (0.74, 0.58, 0.4))
    add(prism([(0.17 * math.cos(a * math.tau / 8), 0.17 * math.sin(a * math.tau / 8)) for a in range(8)],
              lambda p, k_: (0.02 + p[0] * (1 + 0.12 * k_), -0.1 + p[1] * (1 + 0.12 * k_), shelf + 0.15 * k_)), PAVING,
        (0.8, 0.62, 0.42))
    for k in range(7):
        a = k * math.tau / 7
        ox, oy = 0.02 + (0.09 if k else 0.0) * math.cos(a), -0.1 + (0.09 if k else 0.0) * math.sin(a)
        add(ball(ox, oy, shelf + 0.17 + (0.03 if not k else 0.0), 0.045, rz=0.04, seg=6), ORANGE, (0.92, 0.66, 0.44))
    crate(add, lambda x, y, h: (0.42 + x, -0.38 + y, shelf + h), 0.44, 0.32, 0.2, 0.95)
    heap(add, own, lambda x, y, h: (0.42 + x, -0.38 + y, shelf + 0.08 + h), 0.44, 0.32, "apple")
    # Beside it on the grass: two crates, one on the other, to the left; three pumpkins to the right.
    for k in range(2):
        f = lambda x, y, h: (-1.22 + x, -1.02 + y, g - 0.02 + 0.21 * k + h)  # noqa: E731,B023
        crate(add, f, 0.44, 0.32, 0.21, own.uniform(0.85, 0.95))
        heap(add, own, lambda x, y, h: f(x, y, h + 0.09), 0.44, 0.32, ("apple", "potato", "orange")[look])  # noqa: B023
    for px, py, pr in ((0.78, -0.9, 0.17), (1.1, -0.68, 0.13), (1.08, -1.08, 0.1)):
        add(ball(px, py, g + pr * 0.66, pr, rz=pr * 0.68, seg=12, rings=5, rib=0.1), ORANGE, own.uniform(0.85, 1.0))
        add(cbox(px - 0.018, px + 0.018, py - 0.018, py + 0.018, g + pr * 1.25, g + pr * 1.25 + 0.06, 0.005), LEAF, 0.6)
    # A braid of garlic down the front post at the corner.
    add(cbox(-1.165, -1.135, -0.64, -0.6, g + 1.45, g + 2.0, 0.005), PAVING, (0.8, 0.7, 0.5))
    for k in range(6):
        add(ball(-1.15 + (0.028 if k % 2 else -0.028), -0.62, g + 1.92 - k * 0.085, 0.032, rz=0.036, seg=6), F_WHITE)


# The meshes ---------------------------------------------------------------------------------------------------------

def dice(ob, mat, step):
    """Cut one material's faces until no side is longer than step, so a baked shadow can fade across a wall instead
    of only from corner to corner."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    while True:
        long = [e for e in bm.edges if e.calc_length() > step and any(f.material_index == mat for f in e.link_faces)]
        if not long:
            break
        bmesh.ops.subdivide_edges(bm, edges=long, cuts=1, use_grid_fill=True)
    bm.to_mesh(ob.data)
    bm.free()


def shade_hidden(obs, occluders, reach=1.5, strength=0.85, rays=64):
    """Soft shadow, baked: from each vertex, rays over its open half of the sky; the share that nearby geometry stops
    (the nearer, the more it counts) darkens the vertex's colour. Dark in corners, under the eaves and in the joints
    between stones and tiles; soft across the walls. obs stand untransformed, as build() makes them."""
    pts, polys = [], []
    for ob in list(obs) + list(occluders):
        m, k = ob.matrix_world, len(pts)
        pts += [m @ v.co for v in ob.data.vertices]
        polys += [[k + i for i in p.vertices] for p in ob.data.polygons]
    tree = BVHTree.FromPolygons(pts, polys)
    turn = math.pi * (3 - math.sqrt(5))
    sky = [Vector((math.sqrt(1 - z * z) * math.cos(turn * i), math.sqrt(1 - z * z) * math.sin(turn * i), z))
           for i, z in ((i, 1 - (2 * i + 1) / rays) for i in range(rays))]  # an even spread over the sphere
    for ob in obs:
        me, lit = ob.data, []
        for v in me.vertices:
            n, seen, hidden = v.normal, 0.0, 0.0
            o = v.co + n * 0.015
            for ray in sky:
                w = ray.dot(n)
                if w > 0.0:
                    seen += w
                    hit = tree.ray_cast(o, ray, reach)[0]
                    if hit is not None:
                        hidden += w * (1.0 - (hit - o).length / reach)
            lit.append(1.0 - strength * hidden / seen if seen else 1.0)
        col = me.color_attributes["Col"]
        for loop in me.loops:
            a = lit[loop.vertex_index]
            r, g, b, al = col.data[loop.index].color
            col.data[loop.index].color = (r * a, g * a, b * a, al)


def build(materials, occluders=()):
    """The collected parts as two meshes (the volumes bevelled, their walls diced fine; the detail as it is), every
    face outward, toned by the scene's light, tinted by its part's wash, and shaded where nearby geometry, theirs or
    the occluders' (the ground), hides the sky."""
    out = []
    for fine in (False, True):
        verts, faces, mats, tints = [], [], [], []
        for vs, fs, mat, tint, f in parts:
            if f != fine:
                continue
            k = len(verts)
            verts += vs
            faces += [tuple(k + i for i in face) for face in fs]
            mats += [mat] * len(fs)
            tints += [tint] * len(fs)
        ob = c.mesh("village_trim" if fine else "village", verts, faces, [materials[n] for n in MATERIALS], mats)
        # Each face's wash rides along as a face attribute: the bevel renumbers faces, and its new ones inherit it.
        wash = ob.data.attributes.new("wash", "FLOAT_COLOR", "FACE")
        for i, t in enumerate(tints):
            wash.data[i].color = (*t, 1.0)
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.recalc_face_normals(bm, faces=[f for f in bm.faces if f.material_index != PAVING])
        for f in bm.faces:  # the square's paving is one open face: up
            if f.material_index == PAVING and f.normal.z < 0:
                f.normal_flip()
        bm.to_mesh(ob.data)
        bm.free()
        if not fine:
            c.bevel(ob, 0.05)  # 5 cm: seen from the road, a smaller one wouldn't cover a pixel
            dice(ob, WALL, 0.3)
        c.tone(ob)
        col, wash = ob.data.color_attributes["Col"], ob.data.attributes["wash"]
        for poly in ob.data.polygons:
            t = wash.data[poly.index].color
            for li in poly.loop_indices:
                r, g, b, a = col.data[li].color
                col.data[li].color = (r * t[0], g * t[1], b * t[2], a)
        ob.data.attributes.remove(ob.data.attributes["wash"])
        out.append(ob)
    shade_hidden(out, occluders)
    return out
