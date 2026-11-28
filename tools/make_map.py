#!/usr/bin/env python3
"""Draw a map for an article and print the HTML to paste into the page.

Borders come from Natural Earth (public domain). The land is an inline SVG. Pins, place names and country names are
plain HTML placed on top by percentage, so the text stays readable on a phone. The article kit (assets/article.css)
styles the figure in light and dark. Standard library only.

Example:
  python3 tools/make_map.py --bbox 21,43.5,41,53.5 --focus Ukraine --labels Poland,Belarus,Russia,Romania \\
      --pin "Kyiv=50.45,30.52@r" --pin "Lviv=49.84,24.03@r" \\
      --title "Where this story happens" --caption "Two of the cities in the story." > /tmp/map.html

Options:
  --bbox W,S,E,N          the area to show, in degrees (west, south, east, north). Required.
  --focus A,B             countries to shade, spelled as Natural Earth spells them (see --find).
  --labels A,B            countries to name on the map, or "all". A name that would crowd a pin or another name
                          is moved inside its country or left out (the script says so).
  --pin "Name=lat,lon@s"  a place; s is the side the name sits on: r (default), l, t or b. Repeat for each place.
  --route "lat,lon lat,lon ..."  a dashed line through points (a journey, a pipeline). Repeat for each line.
  --title, --caption, --alt   the figure title, the caption text, and the text a screen reader hears.
  --worldview ind|iso|ukr|default   how disputed borders are drawn (default ind, see README.md, "Maps").
  --proj conic|equalearth|mercator  default: conic for a region, equalearth for a continent or the world.
  --width 640             width of the drawing in SVG units (the height follows the area).
  --find TEXT             list country names that contain TEXT, then stop.

The data is downloaded once from GitHub and cached in ~/.cache/explained-maps (override with MAP_CACHE).
Pin coordinates must come from a source (the place's Wikipedia or Wikidata page), not from memory.
"""
import argparse
import difflib
import html
import json
import math
import os
import pathlib
import re
import sys
import urllib.request

BASE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
FILES = {
    "default": "ne_50m_admin_0_countries",
    "ind": "ne_10m_admin_0_countries_ind",
    "iso": "ne_10m_admin_0_countries_iso",
    "ukr": "ne_10m_admin_0_countries_ukr",
}
CREDIT = {
    "default": "Borders: Natural Earth (public domain).",
    "ind": "Borders: Natural Earth (public domain), India's view of disputed areas.",
    "iso": "Borders: Natural Earth (public domain), ISO view of disputed areas.",
    "ukr": "Borders: Natural Earth (public domain), Ukraine's view of disputed areas.",
}
NAME_KEYS = ("NAME", "NAME_LONG", "ADMIN", "NAME_EN", "ISO_A3", "ADM0_A3")
PAD = 6          # drawing margin in SVG units
CLIP = 8         # shapes are cut this far outside the drawing so border strokes never show on its edge
PHONE = 340      # narrowest map width in screen pixels; labels are checked for room at this size


def load(worldview):
    name = FILES[worldview]
    cache = pathlib.Path(os.environ.get("MAP_CACHE") or pathlib.Path.home() / ".cache" / "explained-maps")
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{name}.geojson"
    if not path.exists() or path.stat().st_size < 10000:
        req = urllib.request.Request(BASE + name + ".geojson", headers={"User-Agent": "explained-site-map/1.0"})
        with urllib.request.urlopen(req, timeout=120) as r:
            path.write_bytes(r.read())
    return json.loads(path.read_text(encoding="utf-8"))["features"]


def names_of(props):
    return {str(props[k]).casefold() for k in NAME_KEYS if props.get(k)}


def find_feature(features, wanted):
    w = wanted.casefold().strip()
    return [f for f in features if w in names_of(f["properties"])]


def polygons(geom):
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return geom["coordinates"]
    return []


# ---------------------------------------------------------------- projections
# Each takes dl (degrees east of the map's centre line, not wrapped) and lat, and returns x to the right, y up.
def wrap(d):
    return (d + 180) % 360 - 180


def make_proj(kind, s, n):
    lat0 = (s + n) / 2
    if kind == "mercator":
        def p(dl, lat):
            lat = max(min(lat, 85.0), -85.0)
            return math.radians(dl), math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
        return p
    if kind == "equalearth":
        A1, A2, A3, A4 = 1.340264, -0.081106, 0.000893, 0.003796

        def p(dl, lat):
            th = math.asin(math.sqrt(3) / 2 * math.sin(math.radians(lat)))
            x = 2 * math.sqrt(3) * math.radians(dl) * math.cos(th) / (3 * (9 * A4 * th ** 8 + 7 * A3 * th ** 6 + 3 * A2 * th ** 2 + A1))
            y = th * (A1 + A2 * th ** 2 + th ** 6 * (A3 + A4 * th ** 2))
            return x, y
        return p
    # Lambert conformal conic with the two parallels a sixth in from the edges
    p1, p2, p0 = (math.radians(v) for v in (s + (n - s) / 6, n - (n - s) / 6, lat0))
    if abs(p1 - p2) < 1e-9:
        c = math.sin(p1)
    else:
        c = math.log(math.cos(p1) / math.cos(p2)) / math.log(math.tan(math.pi / 4 + p2 / 2) / math.tan(math.pi / 4 + p1 / 2))
    F = math.cos(p1) * math.tan(math.pi / 4 + p1 / 2) ** c / c
    rho0 = F / math.tan(math.pi / 4 + p0 / 2) ** c

    def p(dl, lat):
        lat = max(min(lat, 89.0), -89.0)
        rho = F / math.tan(math.pi / 4 + math.radians(lat) / 2) ** c
        th = c * math.radians(dl)
        return rho * math.sin(th), rho0 - rho * math.cos(th)
    return p


# ---------------------------------------------------------------- geometry helpers
def clip_ring(pts, x0, y0, x1, y1):
    def run(pts, inside, cut):
        out = []
        if not pts:
            return out
        prev = pts[-1]
        for cur in pts:
            if inside(cur):
                if not inside(prev):
                    out.append(cut(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cut(prev, cur))
            prev = cur
        return out

    def at_x(x):
        return lambda p, q: (x, p[1] + (x - p[0]) / (q[0] - p[0]) * (q[1] - p[1]))

    def at_y(y):
        return lambda p, q: (p[0] + (y - p[1]) / (q[1] - p[1]) * (q[0] - p[0]), y)
    pts = run(pts, lambda p: p[0] >= x0, at_x(x0))
    pts = run(pts, lambda p: p[0] <= x1, at_x(x1))
    pts = run(pts, lambda p: p[1] >= y0, at_y(y0))
    return run(pts, lambda p: p[1] <= y1, at_y(y1))


def rdp(points, eps):
    """Ramer-Douglas-Peucker on an open polyline, without recursion."""
    n = len(points)
    if n < 3:
        return points
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = points[a]
        dx, dy = points[b][0] - ax, points[b][1] - ay
        length = math.hypot(dx, dy)
        dmax, idx = 0.0, -1
        for i in range(a + 1, b):
            px, py = points[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / length if length else math.hypot(px - ax, py - ay)
            if d > dmax:
                dmax, idx = d, i
        if idx != -1 and dmax > eps:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return [p for p, k in zip(points, keep) if k]


def area(ring):
    return abs(sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1]
                   for i in range(len(ring)))) / 2


def centroid(ring):
    a = cx = cy = 0.0
    for i in range(len(ring)):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % len(ring)]
        k = x0 * y1 - x1 * y0
        a += k
        cx += (x0 + x1) * k
        cy += (y0 + y1) * k
    if abs(a) < 1e-9:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return cx / (3 * a), cy / (3 * a)


def inside(pt, ring):
    x, y = pt
    hit = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


def overlap(a, b, gap=3.0):
    return not (a[0] + a[2] + gap <= b[0] or b[0] + b[2] + gap <= a[0] or a[1] + a[3] + gap <= b[1] or b[1] + b[3] + gap <= a[1])


def num(v, q):
    """A number scaled by q as short SVG text: 12.3, .5, -.5, 7."""
    if q == 1:
        return str(v)
    s = f"{abs(v) / q:.1f}".rstrip("0").rstrip(".")
    if s.startswith("0."):
        s = s[1:]
    return ("-" if v < 0 and s not in ("", "0") else "") + (s or "0")


def path_d(rings, nd):
    """Shapes as short relative path data: one absolute start point, then steps from the rounded previous point."""
    q = 10 ** nd
    out = []
    for r in rings:
        pts = [(round(x * q), round(y * q)) for x, y in r]
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        if len(pts) < 3:
            continue
        body = ""
        for i in range(1, len(pts)):
            for v in (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]):
                s = num(v, q)
                body += s if (not body or s.startswith("-")) else " " + s
        out.append(f"M{num(pts[0][0], q)} {num(pts[0][1], q)}l{body}z")
    return "".join(out)


def fmt(v):
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def unwrap(ring, lon0):
    """Longitudes as degrees east of lon0, continuous along the ring (no jump at the 180th meridian).
    Returns None for a ring that winds round a pole."""
    out, prev = [], None
    for lon, lat in ring[:-1]:
        rel = wrap(lon - lon0)
        if prev is not None:
            rel = prev + wrap(rel - prev)
        out.append((rel, lat))
        prev = rel
    if abs(out[-1][0] - out[0][0]) > 180:
        return None
    return out


# ---------------------------------------------------------------- main
def fix_argv(argv):
    """Let values that start with a minus sign (western or southern coordinates) follow their option as usual."""
    out, i = [], 0
    while i < len(argv):
        if (argv[i] in ("--bbox", "--route", "--pin", "--focus", "--labels", "--title", "--caption", "--alt")
                and i + 1 < len(argv) and argv[i + 1].startswith("-") and not argv[i + 1].startswith("--")):
            out.append(argv[i] + "=" + argv[i + 1])
            i += 2
        else:
            out.append(argv[i])
            i += 1
    return out


def main():
    ap = argparse.ArgumentParser(description="Draw an article map and print the HTML.")
    ap.add_argument("--bbox")
    ap.add_argument("--focus", default="")
    ap.add_argument("--labels", default="")
    ap.add_argument("--pin", action="append", default=[])
    ap.add_argument("--route", action="append", default=[])
    ap.add_argument("--title", default="")
    ap.add_argument("--caption", default="")
    ap.add_argument("--alt", default="")
    ap.add_argument("--worldview", default="ind", choices=sorted(FILES))
    ap.add_argument("--proj", default="auto", choices=["auto", "conic", "equalearth", "mercator"])
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--find")
    a = ap.parse_args(fix_argv(sys.argv[1:]))

    features = load(a.worldview)
    if a.find:
        hits = sorted({f["properties"].get("NAME", "") for f in features if a.find.casefold() in " ".join(names_of(f["properties"]))})
        print("\n".join(hits) or "no match")
        return
    if not a.bbox:
        ap.error("--bbox is required")
    try:
        w, s, e, n = (float(v) for v in a.bbox.split(","))
    except ValueError:
        ap.error("--bbox must be W,S,E,N in degrees, for example 21,43.5,41,53.5")
    if not (w < e and s < n):
        ap.error("--bbox needs west < east and south < north")

    lon0 = (w + e) / 2
    span = e - w
    kind = a.proj if a.proj != "auto" else ("equalearth" if (span > 100 or n - s > 70) else "conic")
    proj = make_proj(kind, s, n)

    # fit the drawing to the area
    edge = []
    for i in range(61):
        t = i / 60
        edge += [(-span / 2 + span * t, s), (-span / 2 + span * t, n), (-span / 2, s + (n - s) * t), (span / 2, s + (n - s) * t)]
    xy = [proj(dl, la) for dl, la in edge]
    minx, maxx = min(p[0] for p in xy), max(p[0] for p in xy)
    miny, maxy = min(p[1] for p in xy), max(p[1] for p in xy)
    scale = (a.width - 2 * PAD) / (maxx - minx)
    W, H = a.width, round((maxy - miny) * scale + 2 * PAD)
    if H > 1.3 * W:
        print(f"note: the area is tall ({W}x{H}); consider a wider --bbox", file=sys.stderr)

    def to_px(dl, lat):
        x, y = proj(dl, lat)
        return PAD + (x - minx) * scale, PAD + (maxy - y) * scale

    focus = []
    for name in [x for x in a.focus.split(",") if x.strip()]:
        found = find_feature(features, name)
        if not found:
            close = difflib.get_close_matches(name, [f["properties"].get("NAME", "") for f in features], 3)
            print(f"warning: no country called '{name}' (did you mean {', '.join(close) or 'another spelling'}? try --find)", file=sys.stderr)
        focus += found
    focus_ids = {id(f) for f in focus}

    # wider areas need less detail: below about a pixel nothing shows, so cut it to keep the page light
    if span <= 45:
        eps, nd, min_area = 0.55, 1, 0.5
    elif span <= 100:
        eps, nd, min_area = 0.8, 1, 2.0
    else:
        eps, nd, min_area = 1.0, 0, 4.0
    far = 30 if kind == "conic" else 0       # a conic map bends, so keep land a little beyond the edges
    vis_lo, vis_hi = -span / 2 - far, span / 2 + far

    base_rings, focus_rings, biggest = [], [], {}
    for f in features:
        geom = f["geometry"]
        if not geom:
            continue
        for poly in polygons(geom):
            lats = [p[1] for p in poly[0]]
            if max(lats) < s - 2 or min(lats) > n + 2:
                continue
            outer = unwrap(poly[0], lon0)
            if outer is None:
                continue
            holes = [unwrap(h, lon0) for h in poly[1:]]
            us = [p[0] for p in outer]
            for shift in (0, 360, -360):
                if max(us) + shift < vis_lo or min(us) + shift > vis_hi:
                    continue
                kept = []
                for k, ring in enumerate([outer] + [h for h in holes if h]):
                    off = shift
                    if k:   # keep a hole on the same side as its outer ring
                        off += 360 * round((sum(us) / len(us) - sum(p[0] for p in ring) / len(ring)) / 360)
                    pts = [to_px(dl + off, la) for dl, la in ring]
                    pts = clip_ring(pts, -CLIP, -CLIP, W + CLIP, H + CLIP)
                    if len(pts) < 3:
                        continue
                    if len(pts) > 40:
                        closed = rdp(pts + [pts[0]], eps)[:-1]
                        pts = closed if len(closed) >= 3 else pts
                    if area(pts) < min_area and id(f) not in focus_ids:
                        continue
                    kept.append(pts)
                    if k == 0 and (id(f) not in biggest or area(pts) > area(biggest[id(f)][1])):
                        biggest[id(f)] = (f, pts)
                if kept:
                    (focus_rings if id(f) in focus_ids else base_rings).extend(kept)

    # pins and routes
    pins = []
    for spec in a.pin:
        m = re.match(r"^\s*(.+?)\s*=\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*(?:@([lrtb]))?\s*$", spec)
        if not m:
            ap.error(f'--pin must look like "Kyiv=50.45,30.52@r", got {spec!r}')
        name, lat, lon, side = m.group(1), float(m.group(2)), float(m.group(3)), m.group(4) or "r"
        x, y = to_px(wrap(lon - lon0), lat)
        if not (0 <= x <= W and 0 <= y <= H):
            print(f"warning: pin '{name}' is outside the map area", file=sys.stderr)
        pins.append((name, x, y, side))

    routes = []
    for spec in a.route:
        pts = []
        for pair in spec.split():
            try:
                la, lo = (float(v) for v in pair.split(","))
            except ValueError:
                ap.error(f'--route must look like "50.45,30.52 50.55,30.21", got {spec!r}')
            pts.append(to_px(wrap(lo - lon0), la))
        if len(pts) >= 2:
            routes.append("M" + " ".join(f"{fmt(x)} {fmt(y)}" for x, y in pts))

    # room for the names, checked at phone size so a map that fits on a phone fits everywhere
    f_px = W / PHONE
    taken, pin_boxes = [], []
    for name, x, y, side in pins:
        tw, th = len(name) * 7.4 * f_px, 17 * f_px
        gap = 11 * f_px
        box = {"r": (x + gap, y - th / 2), "l": (x - gap - tw, y - th / 2),
               "t": (x - tw / 2, y - gap - th), "b": (x - tw / 2, y + gap)}[side] + (tw, th)
        dot = (x - 7 * f_px, y - 7 * f_px, 14 * f_px, 14 * f_px)
        for other, ob in pin_boxes:
            if overlap(box, ob, 0) or overlap(dot, ob, 0):
                print(f"warning: the names '{name}' and '{other}' overlap on a phone; try another side (@l @t @b) or a closer --bbox", file=sys.stderr)
                break
        pin_boxes.append((name, box))
        taken += [box, dot]

    cty = []
    if a.labels.strip().casefold() == "all":
        cands = sorted(biggest.values(), key=lambda fr: -area(fr[1]))
    else:
        cands = []
        for name in [x for x in a.labels.split(",") if x.strip()]:
            found = find_feature(features, name)
            if not found:
                print(f"warning: no country called '{name}' to label", file=sys.stderr)
            cands += [biggest[id(f)] for f in found if id(f) in biggest]
    every = a.labels.strip().casefold() == "all"
    left_out = []
    for f, ring in cands:
        label = f["properties"].get("NAME", "")
        if area(ring) < 40 * f_px * f_px:
            left_out.append((label, "its country is too small on this map"))
            continue
        tw, th = len(label) * 7.6 * f_px, 12 * f_px
        cx, cy = centroid(ring)
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        x0, x1, y0, y1 = max(min(xs), 0), min(max(xs), W), max(min(ys), 0), min(max(ys), H)
        spots = [(cx, cy)] + [(x0 + (x1 - x0) * i / 16, y0 + (y1 - y0) * j / 16) for i in range(1, 16) for j in range(1, 16)]
        spots.sort(key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        for x, y in spots:
            box = (x - tw / 2, y - th / 2, tw, th)
            if box[0] < 3 or box[1] < 3 or box[0] + tw > W - 3 or box[1] + th > H - 3:
                continue
            if not inside((x, y), ring) or any(overlap(box, t) for t in taken):
                continue
            taken.append(box)
            cty.append((label, x, y))
            break
        else:
            left_out.append((label, "there is no room for it"))
    if every and left_out:
        print(f"note: {len(left_out)} country names left out for lack of room; name the ones you need with --labels A,B", file=sys.stderr)
    else:
        for label, why in left_out:
            print(f"note: label '{label}' skipped, {why}", file=sys.stderr)

    # output
    alt = a.alt or ("Map" + (f" of {', '.join(sorted({f['properties'].get('NAME', '') for f in focus}))}" if focus else "") +
                    (f" showing {', '.join(p[0] for p in pins)}" if pins else ""))
    out = ['<figure class="fig map">']
    if a.title:
        out.append(f'<p class="fig-t">{html.escape(a.title)}</p>')
    out.append('<div class="map-box">')
    out.append(f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{html.escape(alt, quote=True)}" focusable="false">')
    if base_rings:
        out.append(f'<path class="land" fill-rule="evenodd" d="{path_d(base_rings, nd)}"/>')
    if focus_rings:
        out.append(f'<path class="land focus" fill-rule="evenodd" d="{path_d(focus_rings, nd)}"/>')
    for d in routes:
        out.append(f'<path class="route" d="{d}"/>')
    out.append("</svg>")
    for name, x, y in cty:
        out.append(f'<span class="cty" style="left:{x / W * 100:.1f}%;top:{y / H * 100:.1f}%">{html.escape(name)}</span>')
    for name, x, y, side in pins:
        out.append(f'<span class="pin {side}" style="left:{x / W * 100:.1f}%;top:{y / H * 100:.1f}%"><b>{html.escape(name)}</b></span>')
    out.append("</div>")
    cap = (a.caption.strip() + " " if a.caption.strip() else "") + CREDIT[a.worldview]
    out.append(f"<figcaption>{html.escape(cap)}</figcaption>")
    out.append("</figure>")
    text = "\n".join(out)
    print(text)
    print(f"note: map is {len(text) / 1024:.0f} KB of HTML, {W}x{H}, {kind} projection", file=sys.stderr)


if __name__ == "__main__":
    main()
