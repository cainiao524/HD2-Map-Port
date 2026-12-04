"""Convex hull topology in the form hknpConvexHull stores it.

  h = Hull(points)            points: a convex point set (duplicates and interior points are dropped)
  h.verts                     [(x, y, z)]
  h.faces                     [[vertex index, ...]] counter-clockwise seen from outside
  h.planes                    [(nx, ny, nz, d)] with n . p + d = 0 on the face, n pointing out
  h.face_links                per face corner i (edge corner i -> i+1): (neighbour face, its corner index of the
                              reversed edge), the order of h.indices
  h.vertex_edges              per vertex: (face, corner index) of one edge starting at it
  h.min_half_angle            per face: 0..255 (half the smallest dihedral angle at its edges, 90 deg -> 255)

The game's own box hull matches this layout (925b08e8fad4b36b: faces of 4, links to the reversed edge,
minHalfAngle 127 on a box).
"""
import itertools, math

EPS = 1e-5


def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def norm(a):
    l = math.sqrt(dot(a, a))
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-12 else None


class Hull:
    def __init__(self, points, tol=1e-4):
        pts = []
        for p in points:
            p = tuple(float(c) for c in p)
            if all(math.dist(p, q) > tol for q in pts):
                pts.append(p)
        if len(pts) < 4:
            raise ValueError("a hull needs 4 points")
        scale = max(math.dist(a, b) for a, b in itertools.combinations(pts, 2))
        ptol = max(tol, scale * 1e-6)
        # every supporting plane through three points with all points behind it
        planes = []
        for a, b, c in itertools.combinations(range(len(pts)), 3):
            n = norm(cross(sub(pts[b], pts[a]), sub(pts[c], pts[a])))
            if n is None:
                continue
            for n in (n, (-n[0], -n[1], -n[2])):
                d = -dot(n, pts[a])
                if all(dot(n, p) + d <= ptol for p in pts):
                    if not any(dot(n, m) > 1 - 1e-6 and abs(d - e) < ptol for m, e in planes):
                        planes.append((n, d))
        if len(planes) < 4:
            raise ValueError("flat point set")
        used = sorted({i for n, d in planes for i, p in enumerate(pts) if abs(dot(n, p) + d) <= ptol})
        remap = {o: k for k, o in enumerate(used)}
        self.verts = [pts[i] for i in used]
        self.faces, self.planes = [], []
        for n, d in planes:
            on = [remap[i] for i, p in enumerate(pts) if abs(dot(n, p) + d) <= ptol]
            c = tuple(sum(self.verts[i][k] for i in on) / len(on) for k in range(3))
            u = norm(sub(self.verts[on[0]], c)); w = cross(n, u)
            on.sort(key=lambda i: math.atan2(dot(sub(self.verts[i], c), w), dot(sub(self.verts[i], c), u)))
            # drop collinear corners
            ring = on[:]
            changed = True
            while changed and len(ring) > 3:
                changed = False
                for k in range(len(ring)):
                    a, b, cc = self.verts[ring[k - 1]], self.verts[ring[k]], self.verts[ring[(k + 1) % len(ring)]]
                    if math.sqrt(dot(cross(sub(b, a), sub(cc, b)), cross(sub(b, a), sub(cc, b)))) < ptol * scale:
                        ring.pop(k); changed = True; break
            self.faces.append(ring)
            self.planes.append((n[0], n[1], n[2], d))
        # vertices that only sat on collinear corners are gone from every face: compact again
        keep = sorted({v for f in self.faces for v in f})
        if len(keep) != len(self.verts):
            remap = {o: k for k, o in enumerate(keep)}
            self.verts = [self.verts[i] for i in keep]
            self.faces = [[remap[v] for v in f] for f in self.faces]
        self._topology()

    def _topology(self):
        where = {}
        for fi, f in enumerate(self.faces):
            for k in range(len(f)):
                where[(f[k], f[(k + 1) % len(f)])] = (fi, k)
        self.face_links = []
        for fi, f in enumerate(self.faces):
            for k in range(len(f)):
                rev = (f[(k + 1) % len(f)], f[k])
                if rev not in where:
                    raise ValueError(f"open hull at edge {rev}")
                self.face_links.append(where[rev])
        self.vertex_edges = [None] * len(self.verts)
        for (a, b), (fi, k) in sorted(where.items(), key=lambda kv: kv[1]):
            if self.vertex_edges[a] is None:
                self.vertex_edges[a] = (fi, k)
        self.min_half_angle = []
        for fi, f in enumerate(self.faces):
            n = self.planes[fi][:3]; worst = math.pi
            for k in range(len(f)):
                ofi, _ = where[(f[(k + 1) % len(f)], f[k])]
                m = self.planes[ofi][:3]
                interior = math.pi - math.acos(max(-1.0, min(1.0, dot(n, m))))
                worst = min(worst, interior / 2)
            self.min_half_angle.append(max(0, min(255, int(worst / (math.pi / 2) * 255))))
        self.indices = [v for f in self.faces for v in f]

    # mass properties of the solid (uniform density): volume, centre of mass, inertia about it (diagonal)
    def mass_properties(self):
        c0 = tuple(sum(v[k] for v in self.verts) / len(self.verts) for k in range(3))
        vol = 0.0; com = [0.0, 0.0, 0.0]; second = [[0.0] * 3 for _ in range(3)]
        for f in self.faces:
            for k in range(1, len(f) - 1):
                a, b, c = (sub(self.verts[i], c0) for i in (f[0], f[k], f[k + 1]))
                v6 = dot(a, cross(b, c)); v = v6 / 6.0
                vol += v
                for i in range(3):
                    com[i] += v * (a[i] + b[i] + c[i]) / 4.0
                # second moments of the tetrahedron (0, a, b, c)
                for i in range(3):
                    for j in range(3):
                        s = (a[i] * a[j] + b[i] * b[j] + c[i] * c[j]) + \
                            (a[i] + b[i] + c[i]) * (a[j] + b[j] + c[j])
                        second[i][j] += v * s / 20.0
        com = [x / vol for x in com]
        cov = [[second[i][j] - vol * com[i] * com[j] for j in range(3)] for i in range(3)]
        tr = cov[0][0] + cov[1][1] + cov[2][2]
        inertia_per_density = [tr - cov[i][i] for i in range(3)]
        return vol, tuple(com[i] + c0[i] for i in range(3)), inertia_per_density
