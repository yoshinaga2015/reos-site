#!/usr/bin/env python3
"""地図の形のデータ static/map/japan.json を作る(1回だけ。標準ライブラリだけ)。
元: スマートニュース メディア研究所 japan-topography の data/municipality/topojson/s0010/N03-21_210101.json
   (国土交通省 国土数値情報「行政区域」2021年1月1日時点を1%に簡素化したTopoJSON。政令指定都市の区を含む1906区域)
加工: ランベルト正角円錐図法(標準緯線33°・44°、中心136°E・36°N)で投影し、境界線(隣と共有する線)ごとに
      ダグラス・ポーカー法でさらに間引く(隣と共有する線を同じに間引くので、すき間ができない)。沖縄県は左上の囲みに置く。
使い方: make_map.py <N03-21_210101.json> <出力 static/map/japan.json>"""
import json, math, sys

def lcc():
    p1, p2, p0, l0 = map(math.radians, (33, 44, 36, 136))
    n = math.log(math.cos(p1) / math.cos(p2)) / math.log(math.tan(math.pi / 4 + p2 / 2) / math.tan(math.pi / 4 + p1 / 2))
    F = math.cos(p1) * math.tan(math.pi / 4 + p1 / 2) ** n / n
    r0 = F / math.tan(math.pi / 4 + p0 / 2) ** n
    def f(lon, lat):
        r = F / math.tan(math.pi / 4 + math.radians(lat) / 2) ** n; th = n * (math.radians(lon) - l0)
        return r * math.sin(th), -(r0 - r * math.cos(th))
    return f

def dp(pts, tol):
    if len(pts) < 3: return pts
    if pts[0] == pts[-1]:   # 閉じた線(島など)は、始点からいちばん遠い点で2つに分けて間引く
        far = max(range(len(pts)), key=lambda i: math.hypot(pts[i][0] - pts[0][0], pts[i][1] - pts[0][1]))
        if 0 < far < len(pts) - 1: return dp(pts[:far + 1], tol)[:-1] + dp(pts[far:], tol)
    keep = [False] * len(pts); keep[0] = keep[-1] = True; st = [(0, len(pts) - 1)]
    while st:
        a, b = st.pop(); ax, ay = pts[a]; bx, by = pts[b]; dx, dy = bx - ax, by - ay; L = math.hypot(dx, dy) or 1e-12
        best, bi = -1, -1
        for i in range(a + 1, b):
            d = abs(dy * (pts[i][0] - ax) - dx * (pts[i][1] - ay)) / L
            if d > best: best, bi = d, i
        if best > tol: keep[bi] = True; st += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]

def area(ring):
    return 0.5 * sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))

def main(src, out):
    t = json.load(open(src, encoding="utf-8")); (sx, sy), (tx, ty) = t["transform"]["scale"], t["transform"]["translate"]
    geoms = list(t["objects"].values())[0]["geometries"]
    owner = {}   # 弧 → 使っている区域のコード
    FAR = {"13421", "47357", "47358"}   # 小笠原村、南大東村、北大東村(本土から遠く、地図が間延びするので描かない)
    geoms = [g for g in geoms if g["properties"].get("N03_007") and g.get("arcs") and g["properties"]["N03_007"] not in FAR]   # 所属未定地(コードなし)も描かない
    for g in geoms:
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
        for poly in polys:
            for ring in poly:
                for a in ring: owner.setdefault(a if a >= 0 else ~a, []).append(g["properties"]["N03_007"])
    P = lcc(); K = 2400   # 縮尺(出力の座標の単位。日本全体でおよそ幅700)
    TOL = 0.12            # 間引きの許容幅(座標の単位。およそ300m)
    def proj(lon, lat, oki):
        x, y = P(lon, lat); return x * K, y * K
    OKI_AT = (170, 60)   # 沖縄県は、太平洋側の空いた所(四国・紀伊半島の南東)へ平行移動して囲みに置く。左上の角の位置
    arcs = []
    for i, arc in enumerate(t["arcs"]):
        x = y = 0; pts = []
        oki = bool(owner.get(i)) and all(c.startswith("47") for c in owner[i])
        for dx, dy in arc:
            x += dx; y += dy; pts.append(proj(x * sx + tx, y * sy + ty, oki))
        arcs.append((oki, dp(pts, TOL)))
    ok_pts = [p for o, a in arcs if o for p in a]
    ox0, oy0 = min(p[0] for p in ok_pts), min(p[1] for p in ok_pts)
    arcs = [[(x - ox0 + OKI_AT[0], y - oy0 + OKI_AT[1]) for x, y in a] if o else a for o, a in arcs]
    def ring(idx):
        pts = []
        for a in idx:
            seg = arcs[a] if a >= 0 else arcs[~a][::-1]
            pts += seg if not pts else seg[1:]
        return pts
    muni, names = {}, {}
    for g in geoms:
        pr = g["properties"]; c = pr["N03_007"]
        if not c: continue
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
        rings = [ring(r) for poly in polys for r in poly]
        big = max(abs(area(r)) for r in rings)
        d = "".join("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in r) + "Z" for r in rings if len(r) > 3 and (abs(area(r)) > 2.0 or abs(area(r)) == big))
        muni[c] = muni.get(c, "") + d
        names[c] = (pr["N03_001"], (pr["N03_003"] or "") + (pr["N03_004"] or ""))
    pref_border = []   # 都道府県の境(2つの都道府県が共有する弧)
    for i, cs in owner.items():
        if len({c[:2] for c in cs}) > 1: pref_border.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in arcs[i]))
    xs = [float(v.split(",")[0]) for d in muni.values() for v in d.replace("M", "L").replace("Z", "").split("L")[1:]]
    ys = [float(v.split(",")[1]) for d in muni.values() for v in d.replace("M", "L").replace("Z", "").split("L")[1:]]
    bbox = [math.floor(min(xs)) - 8, math.floor(min(ys)) - 8, math.ceil(max(xs)) + 8, math.ceil(max(ys)) + 8]
    oki = [p for c, d in muni.items() if c.startswith("47") for p in d.replace("M", "L").replace("Z", "").split("L")[1:]]
    ox = [float(v.split(",")[0]) for v in oki]; oy = [float(v.split(",")[1]) for v in oki]
    box = [math.floor(min(ox)) - 8, math.floor(min(oy)) - 8, math.ceil(max(ox)) + 8, math.ceil(max(oy)) + 8]
    json.dump({"source": "国土交通省 国土数値情報「行政区域」(2021年1月1日時点)。japan-topography(スマートニュース メディア研究所)の1%簡素化版を投影し間引いたもの",
               "bbox": bbox, "okinawa_box": box, "muni": muni, "names": names, "pref_border": "".join(pref_border)},
              open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
