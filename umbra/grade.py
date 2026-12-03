"""Umbra colour engine.

A Grade is a serial stack of Nodes (primary + secondary correctors), an optional
look LUT and a few spatial effects.  Every per-pixel operation is evaluated on a
3D lattice and baked into a .cube LUT, so the live preview and the final render
use exactly the same maths (the render applies the LUT with tetrahedral
interpolation inside ffmpeg).  Pure numpy, no other dependencies.
"""
import copy
import math
import numpy as np

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
HUE_CURVES = ("hue_hue", "hue_sat", "hue_lum", "lum_sat", "sat_sat")
HUE_ANCHORS = [i / 6.0 for i in range(7)]


# ----------------------------------------------------------------- defaults
def _flat_curve():
    return [[x, 0.5] for x in HUE_ANCHORS]


def new_node(name="Node"):
    return {
        "name": name, "enabled": True, "mix": 1.0,
        "exposure": 0.0, "contrast": 0.0, "pivot": 0.435,
        "saturation": 1.0, "vibrance": 0.0,
        "temperature": 0.0, "tint": 0.0, "hue": 0.0,
        "highlights": 0.0, "shadows": 0.0,
        "lift": [0, 0, 0, 0], "gamma": [0, 0, 0, 0],
        "gain": [0, 0, 0, 0], "offset": [0, 0, 0, 0],
        "log_shadow": [0, 0, 0, 0], "log_mid": [0, 0, 0, 0],
        "log_high": [0, 0, 0, 0], "log_range": [0.40, 0.60],
        "curves": {k: [[0, 0], [1, 1]] for k in ("master", "r", "g", "b")},
        "hsl": {k: _flat_curve() for k in HUE_CURVES},
        "qual": {"on": False, "invert": False,
                 "hue": [0.05, 0.10, 0.05],      # centre, width, softness
                 "sat": [0.15, 1.0, 0.10],       # low, high, softness
                 "lum": [0.0, 1.0, 0.10]},
    }


def new_grade():
    return {"version": 1, "nodes": [new_node("Primary")],
            "lut": {"path": "", "strength": 1.0},
            "fx": {"vignette": 0.0, "grain": 0.0, "sharpen": 0.0, "bloom": 0.0}}


def merge_defaults(g):
    """Fill any missing keys (older project files) from the defaults."""
    base = new_grade()
    out = copy.deepcopy(base)
    out["lut"].update(g.get("lut", {}))
    out["fx"].update(g.get("fx", {}))
    out["nodes"] = []
    for n in g.get("nodes", base["nodes"]):
        d = new_node(n.get("name", "Node"))
        for k, v in n.items():
            if isinstance(v, dict) and isinstance(d.get(k), dict):
                d[k].update(v)
            else:
                d[k] = v
        out["nodes"].append(d)
    return out


# ------------------------------------------------------------------ helpers
def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / max(e1 - e0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def pchip(xs, ys, x):
    """Monotone cubic (Fritsch-Carlson) interpolation, evaluated at x."""
    xs = np.asarray(xs, np.float64)
    ys = np.asarray(ys, np.float64)
    o = np.argsort(xs)
    xs, ys = xs[o], ys[o]
    if len(xs) == 1:
        return np.full_like(x, ys[0], dtype=np.float64)
    h = np.diff(xs)
    d = np.diff(ys) / np.maximum(h, 1e-9)
    m = np.zeros_like(ys)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(xs) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    for i in range(len(d)):  # clamp for monotonicity
        if abs(d[i]) < 1e-12:
            m[i] = m[i + 1] = 0.0
        else:
            a, b = m[i] / d[i], m[i + 1] / d[i]
            s = a * a + b * b
            if s > 9:
                t = 3 / math.sqrt(s)
                m[i], m[i + 1] = t * a * d[i], t * b * d[i]
    x = np.asarray(x, np.float64)
    k = np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2)
    t = (x - xs[k]) / np.maximum(h[k], 1e-9)
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * ys[k] + (t3 - 2 * t2 + t) * h[k] * m[k]
            + (-2 * t3 + 3 * t2) * ys[k + 1] + (t3 - t2) * h[k] * m[k + 1])


def curve_table(points, periodic=False, n=1024):
    pts = sorted((float(a), float(b)) for a, b in points)
    if periodic:
        pts = [p for p in pts if p[0] < 1.0] or [(0.0, 0.5)]
        pts = [(x - 1, y) for x, y in pts] + pts + [(x + 1, y) for x, y in pts]
        xs = np.linspace(0, 1, n, endpoint=False)
    else:
        xs = np.linspace(0, 1, n)
    xs_, ys_ = zip(*pts)
    return xs.astype(np.float32), pchip(xs_, ys_, xs).astype(np.float32)


def curve_is_identity(points, neutral):
    return all(abs(y - neutral(x)) < 1e-6 for x, y in points)


def apply_curve(v, points):
    xs, ys = curve_table(points)
    return np.interp(np.clip(v, 0, 1), xs, ys).astype(np.float32)


def apply_hcurve(v, points):
    """Periodic curve lookup (hue), v in [0,1)."""
    xs, ys = curve_table(points, periodic=True)
    xs = np.append(xs, 1.0)
    ys = np.append(ys, ys[0])
    return np.interp(np.mod(v, 1.0), xs, ys).astype(np.float32)


def rgb_to_hsv(c):
    r, g, b = c[:, 0], c[:, 1], c[:, 2]
    mx, mn = c.max(1), c.min(1)
    d = mx - mn
    h = np.zeros_like(mx)
    nz = d > 1e-9
    dd = np.where(nz, d, 1.0)
    h = np.where(nz & (mx == r), ((g - b) / dd) % 6, h)
    h = np.where(nz & (mx == g) & (mx != r), (b - r) / dd + 2, h)
    h = np.where(nz & (mx == b) & (mx != r) & (mx != g), (r - g) / dd + 4, h)
    s = np.where(mx > 1e-9, d / np.where(mx > 1e-9, mx, 1.0), 0.0)
    return np.stack([h / 6.0, s, mx], 1).astype(np.float32)


def hsv_to_rgb(hsv):
    h, s, v = hsv[:, 0] % 1.0, np.clip(hsv[:, 1], 0, 1), hsv[:, 2]
    k = lambda n: (n + h * 6.0) % 6.0
    f = lambda n: v - v * s * np.clip(np.minimum(k(n), 4 - k(n)), 0, 1)
    return np.stack([f(5), f(3), f(1)], 1).astype(np.float32)


def luma(c):
    return c @ LUMA


def wheel_vec(w):
    return np.asarray(w[:3], np.float32) * 0.35 + np.float32(w[3]) * 0.5


def _neutral4(w):
    return not any(abs(v) > 1e-9 for v in w)


# --------------------------------------------------------------- node maths
def apply_node(src, n):
    """src: (N,3) float32 display-referred RGB. Returns graded (N,3)."""
    x = src.copy()
    if not _neutral4(n["offset"]):
        x += wheel_vec(n["offset"]) * 0.25
    t, ti = n["temperature"] / 100.0, n["tint"] / 100.0
    if t or ti:
        x[:, 0] *= 1 + 0.25 * t
        x[:, 2] *= 1 - 0.25 * t
        x[:, 1] *= 1 - 0.15 * ti
        x[:, 0] *= 1 + 0.07 * ti
        x[:, 2] *= 1 + 0.07 * ti
    if n["exposure"]:
        lin = np.maximum(x, 0) ** 2.4 * (2.0 ** n["exposure"])
        x = lin ** (1 / 2.4)
    if not _neutral4(n["lift"]):
        x = x + wheel_vec(n["lift"]) * (1 - x)
    if not _neutral4(n["gain"]):
        x = x * (2.0 ** wheel_vec(n["gain"]))
    if not _neutral4(n["gamma"]):
        x = np.maximum(x, 0) ** (1 / (2.0 ** wheel_vec(n["gamma"])))
    # tonal-range wheels and shadow/highlight recovery
    L = luma(x)
    r0, r1 = n["log_range"]
    w_sh = 1 - smoothstep(0.0, r0, L)
    w_hi = smoothstep(r1, 1.0, L)
    w_mid = np.clip(1 - w_sh - w_hi, 0, 1)
    for key, w in (("log_shadow", w_sh), ("log_mid", w_mid), ("log_high", w_hi)):
        if not _neutral4(n[key]):
            x = x + wheel_vec(n[key]) * 0.5 * w[:, None]
    if n["shadows"]:
        x = x + (n["shadows"] * 0.25 * w_sh)[:, None]
    if n["highlights"]:
        x = x + (n["highlights"] * 0.25 * w_hi)[:, None]
    if n["contrast"]:
        k = 2.0 ** n["contrast"]
        x = n["pivot"] + (x - n["pivot"]) * k
    # RGB curves
    cv = n["curves"]
    if not curve_is_identity(cv["master"], lambda v: v):
        x = apply_curve(x, cv["master"])
    for i, ch in enumerate("rgb"):
        if not curve_is_identity(cv[ch], lambda v: v):
            x[:, i] = apply_curve(x[:, i], cv[ch])
    # saturation / vibrance (luma preserving)
    if n["saturation"] != 1.0 or n["vibrance"]:
        L = luma(x)[:, None]
        chroma = (x.max(1) - x.min(1))[:, None]
        s = n["saturation"] * (1 + n["vibrance"] * (1 - np.clip(chroma * 2, 0, 1)))
        x = L + (x - L) * s
    # hue rotation and HSL curves
    hs = n["hsl"]
    active = [k for k in HUE_CURVES if not curve_is_identity(hs[k], lambda v: 0.5)]
    if n["hue"] or active:
        Lp = luma(np.clip(x, 0, 1))
        hsv = rgb_to_hsv(np.clip(x, 0, None))
        if n["hue"]:
            hsv[:, 0] += n["hue"] / 360.0
        if "hue_hue" in active:
            hsv[:, 0] += (apply_hcurve(hsv[:, 0], hs["hue_hue"]) - 0.5) * 0.5
        if "hue_sat" in active:
            hsv[:, 1] *= apply_hcurve(hsv[:, 0], hs["hue_sat"]) * 2
        if "lum_sat" in active:
            hsv[:, 1] *= apply_curve(Lp, hs["lum_sat"]) * 2
        if "sat_sat" in active:
            hsv[:, 1] *= apply_curve(hsv[:, 1], hs["sat_sat"]) * 2
        if "hue_lum" in active:
            c = apply_hcurve(hsv[:, 0], hs["hue_lum"])
            hsv[:, 2] *= 2.0 ** ((c - 0.5) * 2 * np.clip(hsv[:, 1], 0, 1))
        x = hsv_to_rgb(hsv)
    # secondary qualifier + node mix
    amt = np.full(len(x), n["mix"], np.float32)
    q = n["qual"]
    if q["on"]:
        h = rgb_to_hsv(np.clip(src, 0, None))
        Ls = luma(np.clip(src, 0, 1))
        hc, hw, hsf = q["hue"]
        dh = np.abs(((h[:, 0] - hc + 0.5) % 1.0) - 0.5)
        m = 1 - smoothstep(hw / 2, hw / 2 + max(hsf, 1e-4), dh)
        lo, hi, sf = q["sat"]
        m = m * smoothstep(lo - sf, lo + 1e-5, h[:, 1]) * (1 - smoothstep(hi, hi + sf + 1e-5, h[:, 1]))
        lo, hi, sf = q["lum"]
        m = m * smoothstep(lo - sf, lo + 1e-5, Ls) * (1 - smoothstep(hi, hi + sf + 1e-5, Ls))
        amt = amt * (1 - m if q["invert"] else m).astype(np.float32)
    return (src + (x - src) * amt[:, None]).astype(np.float32)


def apply_grade(rgb, grade):
    """rgb: (N,3) float32 in 0..1 -> graded (N,3) float32 clipped to 0..1."""
    x = rgb.astype(np.float32)
    for n in grade["nodes"]:
        if n.get("enabled", True):
            x = apply_node(x, n)
    lut = grade.get("lut", {})
    if lut.get("path") and lut.get("strength", 1.0) > 0:
        try:
            data = load_cube(lut["path"])
            y = apply_cube(np.clip(x, 0, 1), data)
            x = x + (y - x) * float(lut["strength"])
        except (OSError, ValueError):
            pass
    return np.clip(x, 0, 1).astype(np.float32)


# ------------------------------------------------------------ LUT baking/io
def lattice(n):
    g = np.linspace(0, 1, n, dtype=np.float32)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")  # red varies fastest
    return np.stack([r, gg, b], -1).reshape(-1, 3)


def bake(grade, size=65):
    return apply_grade(lattice(size), grade)


def write_cube(path, table, size, title="Umbra grade"):
    with open(path, "w") as f:
        f.write('TITLE "%s"\nLUT_3D_SIZE %d\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n' % (title, size))
        np.savetxt(f, table, fmt="%.6f")


_cube_cache = {}


def load_cube(path):
    """Returns ('3d', table[N,N,N,3] indexed [b,g,r]) or ('1d', table[N,3])."""
    key = path
    if key in _cube_cache:
        return _cube_cache[key]
    size, kind, rows, dmin, dmax = 0, "3d", [], np.zeros(3), np.ones(3)
    with open(path, "r", errors="replace") as f:
        for line in f:
            s = line.split("#")[0].strip()
            if not s or s.startswith("TITLE"):
                continue
            p = s.split()
            if p[0] == "LUT_3D_SIZE":
                size, kind = int(p[1]), "3d"
            elif p[0] == "LUT_1D_SIZE":
                size, kind = int(p[1]), "1d"
            elif p[0] == "DOMAIN_MIN":
                dmin = np.array(p[1:4], float)
            elif p[0] == "DOMAIN_MAX":
                dmax = np.array(p[1:4], float)
            elif len(p) == 3:
                try:
                    rows.append([float(v) for v in p])
                except ValueError:
                    pass
    arr = np.array(rows, np.float32)
    if kind == "3d":
        if size < 2 or len(arr) != size ** 3:
            raise ValueError("bad 3D cube")
        arr = arr.reshape(size, size, size, 3)
    elif size < 2 or len(arr) != size:
        raise ValueError("bad 1D cube")
    res = (kind, arr, dmin.astype(np.float32), dmax.astype(np.float32))
    _cube_cache[key] = res
    return res


def apply_cube(rgb, cube):
    kind, tab, dmin, dmax = cube
    x = np.clip((rgb - dmin) / (dmax - dmin), 0, 1)
    if kind == "1d":
        g = np.linspace(0, 1, len(tab))
        return np.stack([np.interp(x[:, i], g, tab[:, i]) for i in range(3)], 1).astype(np.float32)
    return lut3d_apply(x, tab)


def lut3d_apply(img, lut):
    """Trilinear 3D LUT. img (...,3) in 0..1; lut (N,N,N,3) indexed [b][g][r]."""
    n = lut.shape[0]
    p = np.clip(img, 0, 1) * (n - 1)
    i0 = np.minimum(np.floor(p).astype(np.int32), n - 2)
    f = (p - i0).astype(np.float32)
    flat = lut.reshape(-1, 3)
    base = i0[..., 2] * n * n + i0[..., 1] * n + i0[..., 0]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    def at(db, dg, dr):
        return flat[base + db * n * n + dg * n + dr]
    c00 = at(0, 0, 0) * (1 - fr) + at(0, 0, 1) * fr
    c01 = at(0, 1, 0) * (1 - fr) + at(0, 1, 1) * fr
    c10 = at(1, 0, 0) * (1 - fr) + at(1, 0, 1) * fr
    c11 = at(1, 1, 0) * (1 - fr) + at(1, 1, 1) * fr
    c0 = c00 * (1 - fg) + c01 * fg
    c1 = c10 * (1 - fg) + c11 * fg
    return (c0 * (1 - fb) + c1 * fb).astype(np.float32)


def grade_is_identity(grade):
    if grade.get("lut", {}).get("path"):
        return False
    t = lattice(9)
    return float(np.abs(apply_grade(t, grade) - t).max()) < 1e-4


class PreviewGrader:
    """Caches a 33^3 baked LUT per grade state for fast frame grading."""
    def __init__(self, size=33):
        self.size, self._key, self._lut = size, None, None

    def lut(self, grade):
        import json
        key = json.dumps(grade, sort_keys=True)
        if key != self._key:
            self._lut = bake(grade, self.size).reshape(self.size, self.size, self.size, 3)
            self._key = key
        return self._lut

    def apply(self, frame_u8, grade):
        """frame_u8: (H,W,3) uint8 -> graded uint8 (with vignette preview)."""
        if grade_is_identity_cached(grade, self) and not grade["fx"]["vignette"]:
            return frame_u8
        img = frame_u8.astype(np.float32) / 255.0
        out = lut3d_apply(img, self.lut(grade))
        v = grade["fx"]["vignette"]
        if v:
            h, w = out.shape[:2]
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
            out *= (1 - v * smoothstep(0.55, 1.45, d))[..., None]
        return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def grade_is_identity_cached(grade, pg):
    lut = pg.lut(grade)
    ident = lattice(pg.size).reshape(lut.shape)
    return float(np.abs(lut - ident).max()) < 1e-4 and not grade["lut"].get("path")


# ---------------------------------------------------------------- samples
def sample_image(w=192, h=108):
    """Procedural test picture used for look thumbnails (no files needed)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / (w - 1), yy / (h - 1)
    hue = np.stack([u, np.full_like(u, 0.65), np.full_like(u, 0.9)], -1).reshape(-1, 3)
    top = hsv_to_rgb(hue).reshape(h, w, 3)
    ramp = np.repeat((u * 0.95 + 0.03)[..., None], 3, -1)
    img = np.where((v < 0.5)[..., None], top, ramp)
    skin = (u > 0.38) & (u < 0.62) & (v > 0.55) & (v < 0.95)
    img[skin] = np.array([0.80, 0.58, 0.46], np.float32)
    sky = (u < 0.3) & (v > 0.55)
    img[sky] = np.array([0.30, 0.45, 0.70], np.float32) * (0.6 + 0.4 * v[sky][:, None])
    return (np.clip(img, 0, 1) * 255).astype(np.uint8)


def auto_balance(frame_u8, strength=0.75):
    """Analyse a frame; return node settings that neutralise colour cast and fix exposure/contrast."""
    f = frame_u8.reshape(-1, 3).astype(np.float32)[::7] / 255.0
    L = luma(f)
    p1, med, p99 = np.percentile(L, [1, 50, 99])
    out = {}
    if med > 0.01:
        out["exposure"] = float(np.clip(2.4 * math.log2(0.45 / med) * strength, -1.5, 1.5))
    spread = max(p99 - p1, 0.05)
    out["contrast"] = float(np.clip(math.log2(0.92 / spread) * strength * 0.6, -0.3, 0.5))
    mid = f[(L > 0.15) & (L < 0.85)]
    if len(mid) > 50:
        mr, mg, mb = mid.mean(0)
        t = (mb - mr) / (0.25 * (mr + mb) + 1e-6)
        out["temperature"] = float(np.clip(t * strength, -1, 1) * 100)
        ti = (mg - (mr + mb) / 2) / (0.15 * mg + 1e-6)
        out["tint"] = float(np.clip(ti * strength, -1, 1) * 100)
    return out
