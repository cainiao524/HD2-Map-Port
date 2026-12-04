"""fy_iceworld's collision as a HELLDIVERS 2 physics resource: every solid piece becomes a static convex actor.

  python -I build_iceworld_collision.py [<collision_pieces.json>] [<out.physics>]

Input: extracted/collision_pieces.json (components.py on Source2Viewer's world_physics_physics.glb).
  - physics_group_brick: closed pieces (boxes, slanted boxes) are written as they are; open pieces (the floor with
    the outer walls, the ice block clusters, ramps) are split by plane, and each planar patch is extruded THICK metres
    into the solid side, so the surface the player touches is the original one.
  - physics_npcclip_playerclip and physics_sky are left out: no invisible walls (decided 2026-12-03).

Axes: glTF is Y-up; Source2Viewer wrote Source's (x, y, z) as (x, z, -y). HELLDIVERS 2 (Stingray) is Z-up like
Source, so a glTF point (gx, gy, gz) goes to (gx, -gz, gy), then the map is centred on x/y with its floor at z = 0.
"""
import json, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import physics_writer as pw
import convex_hull as ch

THICK = 0.5
KEEP_GROUPS = {"physics_group_brick"}
RESOURCE = "content/iceworld/fy_iceworld_collision"


def to_hd2(p):
    return (p[0], -p[2], p[1])


def sub(a, b): return tuple(a[i] - b[i] for i in range(3))
def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def dot(a, b): return sum(a[i]*b[i] for i in range(3))


def unit(a):
    l = math.sqrt(dot(a, a)); return tuple(x / l for x in a) if l > 1e-12 else None


def planar_patches(verts, tris):
    """Group triangles by plane (connected within the plane); returns [(normal, [triangles])]."""
    groups = []
    for t in tris:
        a, b, c = (verts[i] for i in t)
        n = unit(cross(sub(b, a), sub(c, a)))
        if n is None:
            continue
        d = -dot(n, a)
        for g in groups:
            if dot(g[0], n) > 1 - 1e-4 and abs(g[1] - d) < 1e-3:
                g[2].append(t); break
        else:
            groups.append([n, d, [t]])
    # split each plane group into edge-connected patches
    out = []
    for n, d, ts in groups:
        rest = ts[:]
        while rest:
            patch = [rest.pop()]
            grown = True
            while grown:
                grown = False
                for t in rest[:]:
                    if any(len(set(t) & set(p)) >= 2 for p in patch):
                        patch.append(t); rest.remove(t); grown = True
            out.append((n, patch))
    return out


def tri_area(a, b, c):
    return math.sqrt(dot(cross(sub(b, a), sub(c, a)), cross(sub(b, a), sub(c, a)))) / 2


def ray_hit(o, d, a, b, c):
    """Distance along d from o to triangle abc (Moller-Trumbore), or None."""
    e1, e2 = sub(b, a), sub(c, a); pv = cross(d, e2); det = dot(e1, pv)
    if abs(det) < 1e-12:
        return None
    tv = sub(o, a); u = dot(tv, pv) / det
    if u < -1e-9 or u > 1 + 1e-9:
        return None
    qv = cross(tv, e1); v = dot(d, qv) / det
    if v < -1e-9 or u + v > 1 + 1e-9:
        return None
    t = dot(e2, qv) / det
    return t if t > 1e-4 else None


def solid_depth(n, patch, verts, surfaces, inward_sign):
    """How far the solid goes behind a patch: the nearest opposite face of the same source shell (a face parallel to
    the patch, facing the other way) hit from points of the patch going against its normal, capped at THICK. Other
    pieces poking through (a pallet 1 cm through a wall) do not thin the slab."""
    d = tuple(-inward_sign * x for x in n)
    pts = sorted({verts[i] for t in patch for i in t})
    c = tuple(sum(p[k] for p in pts) / len(pts) for k in range(3))
    samples = [c] + [tuple(0.9 * p[k] + 0.1 * c[k] for k in range(3)) for p in pts]
    for t in patch:                                      # a barycentric grid, about every 0.25 m
        a, b_, cc = (verts[i] for i in t)
        steps = max(1, int(max(math.dist(a, b_), math.dist(b_, cc), math.dist(cc, a)) / 0.25))
        for i in range(steps + 1):
            for j in range(steps + 1 - i):
                u, v = (i + 1 / 3) / (steps + 1), (j + 1 / 3) / (steps + 1)
                if u + v < 1:
                    samples.append(tuple(a[k] + u * (b_[k] - a[k]) + v * (cc[k] - a[k]) for k in range(3)))
    best = THICK
    for o in samples:
        for a, b, cc in surfaces:
            m = unit(cross(sub(b, a), sub(cc, a)))
            if m is None or dot(m, n) > -0.999:
                continue
            h = ray_hit(o, d, a, b, cc)
            if h is not None and h < best:
                best = h
    return best


def hull2d_area(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return 0.0
    def half(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and (out[-1][0]-out[-2][0])*(p[1]-out[-2][1]) - (out[-1][1]-out[-2][1])*(p[0]-out[-2][0]) <= 1e-12:
                out.pop()
            out.append(p)
        return out
    h = half(pts)[:-1] + half(pts[::-1])[:-1]
    return abs(sum(h[i][0]*h[(i+1) % len(h)][1] - h[(i+1) % len(h)][0]*h[i][1] for i in range(len(h)))) / 2


def convex_groups(n, patch, verts):
    """Merge the patch's triangles into as few convex polygons as a greedy pass finds: two edge-sharing groups merge
    when their union is convex (its 2D hull has their total area)."""
    u = unit(cross(n, (1, 0, 0) if abs(n[0]) < 0.9 else (0, 1, 0))); w = cross(n, u)
    p2 = {i: (round(dot(verts[i], u), 5), round(dot(verts[i], w), 5)) for t in patch for i in t}
    groups = [[t] for t in patch]
    area = lambda g: sum(tri_area(*(verts[i] for i in t)) for t in g)
    merged = True
    while merged:
        merged = False
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                ea = {frozenset(e) for t in groups[a] for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
                eb = {frozenset(e) for t in groups[b] for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
                if not ea & eb:
                    continue
                g = groups[a] + groups[b]
                if abs(hull2d_area([p2[i] for t in g for i in t]) - area(g)) < 1e-4 * max(1.0, area(g)):
                    groups[a] = g; del groups[b]; merged = True; break
            if merged:
                break
    return groups


def solids_from_open(verts, tris, inward_sign, surfaces):
    """Extrude planar patches into slabs, as deep as the solid behind them (THICK at most). Each patch is split into
    convex polygons (convex_groups), one slab each."""
    shapes = []
    for n, patch in planar_patches(verts, tris):
        dep = solid_depth(n, patch, verts, surfaces, inward_sign)
        depth = tuple(-inward_sign * x * dep for x in n)   # into the solid, against the surface normal
        for g in convex_groups(n, patch, verts):
            pts = sorted({verts[i] for t in g for i in t})
            shapes.append(pts + [tuple(p[k] + depth[k] for k in range(3)) for p in pts])
    return shapes


def main(src, out):
    pieces = json.load(open(src))
    pieces = [p for p in pieces if p["group"] in KEEP_GROUPS]
    for p in pieces:
        p["verts"] = [to_hd2(v) for v in p["verts"]]
    allv = [v for p in pieces for v in p["verts"]]
    cx = (min(v[0] for v in allv) + max(v[0] for v in allv)) / 2
    cy = (min(v[1] for v in allv) + max(v[1] for v in allv)) / 2
    z0 = min(v[2] for v in allv)
    for p in pieces:
        p["verts"] = [(round(v[0] - cx, 4), round(v[1] - cy, 4), round(v[2] - z0, 4)) for v in p["verts"]]
    # winding: the floor is the largest upward-or-downward facing patch at z = 0; its normal must point up
    floor_sign = None
    for p in pieces:
        if p["kind"] != "open":
            continue
        for n, patch in planar_patches(p["verts"], p["tris"]):
            if abs(n[2]) > 0.99 and all(abs(p["verts"][i][2]) < 1e-3 for t in patch for i in t):
                floor_sign = 1 if n[2] > 0 else -1
                break
        if floor_sign:
            break
    assert floor_sign, "no floor found"
    # The glTF axis swap mirrors nothing ((x, y, z) -> (x, -z, y) is a rotation), so the winding is kept.
    solids = []
    for p in pieces:
        if p["kind"] in ("box", "convex"):
            solids.append(("closed", p["verts"]))
        elif p["kind"] == "open":
            solids += [("slab", s) for s in solids_from_open(p["verts"], p["tris"], floor_sign,
                                                         [tuple(p["verts"][i] for i in t) for t in p["tris"]])]
        else:
            raise ValueError(p["kind"])
    shapes = []
    for k, (kind, pts) in enumerate(solids):
        mat = "concrete"
        shapes.append(pw.Shape(pts, material=mat, name=f"{RESOURCE}/{kind}{k}"))
    res = pw.build_physics(RESOURCE, shapes)
    open(out, "wb").write(res)
    lo = [min(v[k] for s in shapes for v in s.hull.verts) for k in range(3)]
    hi = [max(v[k] for s in shapes for v in s.hull.verts) for k in range(3)]
    print(f"floor normal sign {floor_sign}; {len(shapes)} convex actors "
          f"({sum(k == 'closed' for k, _ in solids)} closed, {sum(k == 'slab' for k, _ in solids)} slabs); "
          f"{len(res)} bytes; bounds {[round(x, 2) for x in lo]} .. {[round(x, 2) for x in hi]}")
    return shapes


if __name__ == "__main__":
    base = os.path.join(HERE, "..")
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(base, "extracted", "collision_pieces.json")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(base, "build", "fy_iceworld_collision.physics")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    main(src, out)
