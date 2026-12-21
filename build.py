#!/usr/bin/env python3
"""reos のサイトを作る(ADR-0031)。依存なし(Python 3.10以上の標準ライブラリだけ)。
content/<slug>/ の記事(index.md・meta.json・画像)と pages/ の固定ページから、docs/ に静的なHTMLを書き出す。
GitHub Pages は main ブランチの docs/ を公開する。記事を置くのは公開の門番(reos-harness/src/publish_gate.py)だけ。
使い方: build.py [--out docs]"""
import hashlib
import argparse, datetime as dt, html, json, re, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
BASE = SITE["base_url"].rstrip("/")            # 例 https://yoshinaga2015.github.io/reos-site
PATH = "/" + BASE.split("://", 1)[1].split("/", 1)[1] if BASE.count("/") > 2 else ""   # 例 /reos-site
KIND = {"market": "相場の分析", "answer": "推定の検証", "seo": "解説"}
# 解説記事(SEO計画のピラー)の分け方。キー seo-<ピラー>-<番号> の数字で決める(reos-media/docs/seo-keyword-plan.md)
GUIDE_GROUPS = [("1", "書類の読み方"), ("2", "指標と利回りの計算")]

def is_report(a): return a.get("kind") != "seo"

def guide_group(a):
    m = re.match(r"seo-(\d+)-", a.get("key", "") or "")
    return dict(GUIDE_GROUPS).get(m.group(1) if m else "", "その他")

def short_title(a):
    """解説の見出しは「：」より前(題の後半は、検索結果向けの補足)。"""
    return re.split(r"[：:]", a["title"], maxsplit=1)[0]

# ---------- Markdown(記事で使う範囲だけ) ----------
def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", lambda m: f'<img src="{m.group(2)}" alt="{m.group(1)}" loading="lazy">', s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|[^)\s:]+)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"(?<![\"'=>])(https?://[^\s<>()（）、。」]+)", r'<a href="\1">\1</a>', s)   # むき出しのURL
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    return s

def md(text):
    """見出し(#〜###)、段落、太字、リンク、画像、箇条書き(- と 1.)、引用(>)、表(|)、コード(`)。HTMLコメントは消す。"""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    lines, out, i = text.splitlines(), [], 0
    def para(buf):
        if buf: out.append("<p>" + "<br>".join(inline(x) for x in buf) + "</p>")
    buf = []
    while i < len(lines):
        l = lines[i].rstrip()
        if not l.strip():
            para(buf); buf = []; i += 1; continue
        m = re.match(r"^(#{1,3})\s+(.*)", l)
        if m:
            para(buf); buf = []
            n = len(m.group(1)); hid = re.sub(r"\s+", "-", re.sub(r"[^\w\s\-ぁ-んァ-ヶ一-龠ー]", "", m.group(2))).strip("-")
            out.append(f'<h{n} id="{html.escape(hid)}">{inline(m.group(2))}</h{n}>'); i += 1; continue
        if re.match(r"^!\[[^\]]*\]\([^)]+\)\s*$", l.strip()):
            para(buf); buf = []; out.append(f'<figure class="img">{inline(l.strip())}</figure>'); i += 1; continue
        if l.lstrip().startswith(">"):
            para(buf); buf = []; q = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                q.append(lines[i].lstrip()[1:].strip()); i += 1
            out.append("<blockquote>" + md("\n".join(q)) + "</blockquote>"); continue
        if l.lstrip().startswith("|"):
            para(buf); buf = []; rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")]); i += 1
            head, body = rows[0], [r for r in rows[1:] if not all(re.fullmatch(r":?-{2,}:?", c) for c in r if c)]
            t = "<thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
            t += "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body) + "</tbody>"
            out.append(f'<div class="table"><table>{t}</table></div>'); continue
        m = re.match(r"^\s*(-|\d+\.)\s+", l)
        if m:
            para(buf); buf = []; tag = "ol" if m.group(1) != "-" else "ul"; items = []
            while i < len(lines) and re.match(r"^\s*(-|\d+\.)\s+", lines[i]):
                items.append(re.sub(r"^\s*(-|\d+\.)\s+", "", lines[i].rstrip())); i += 1
                while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() and not re.match(r"^\s*(-|\d+\.)\s+", lines[i]):
                    items[-1] += " " + lines[i].strip(); i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>"); continue
        buf.append(l.strip()); i += 1
    para(buf)
    return "\n".join(out)

def abstract_box(h):
    """「要旨」の節を、記事の冒頭の枠にする(調査レポートの体裁、ADR-0031)。"""
    m = re.search(r'<h2 id="要旨">要旨</h2>(.*?)(?=<h2 |$)', h, re.S)
    return h if not m else h[:m.start()] + f'<section class="abstract"><h2>要旨</h2>{m.group(1)}</section>' + h[m.end():]

def plain(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    for l in text.splitlines():
        l = l.strip()
        if l and not l.startswith(("#", "!", "|", ">", "-")):
            l = re.sub(r"\*\*|`", "", l); l = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", l)
            return l
    return ""

def summary(p, limit=140):
    """一覧に出す要旨。文の切れ目(。)で、limit字以内に収める。1文目が長いときだけ途中で切って「…」を付ける。"""
    out = ""
    for s in re.findall(r"[^。]+。?", p):
        if len(out) + len(s) > limit: break
        out += s
    return out or (p[:limit - 1] + "…")

def title_of(text):
    m = re.search(r"^#\s+(.+)$", re.sub(r"<!--.*?-->", "", text, flags=re.S), re.M)
    return m.group(1).strip() if m else "無題"

def body_without_title(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return re.sub(r"^#\s+.+\n", "", text.lstrip(), count=1)

# ---------- ページの型 ----------
# ロゴ(Yuki 作の reos-logo-kit の横組み。2026-12-20)。文字の色と、アイコンの地の色・縁はCSSの変数で、ダークモードに合わせる
LOGO = ('<svg class="logo" viewBox="0 0 224 64" width="98" height="28" role="img" aria-label="reos">'
        '<rect class="logo-bg" x="0.75" y="0.75" width="62.5" height="62.5" rx="13.25"/>'
        '<rect x="12" y="48" width="40" height="4" fill="#3b82d6"/><rect x="16" y="32" width="8" height="16" rx="1" fill="#fff"/>'
        '<rect x="28" y="24" width="8" height="24" rx="1" fill="#fff"/><rect x="40" y="36" width="8" height="12" rx="1" fill="#fff"/>'
        '<circle cx="32" cy="16" r="4" fill="#3b82d6"/><g transform="translate(84 14.5) scale(1.25)"><g fill="none" stroke="currentColor" stroke-width="5">'
        '<path d="M2.5 28V0M2.5 16C2.5 8 8 2.5 16 2.5"/><path d="M23.5 14H46.5A11.5 11.5 0 1 0 43.13 22.13"/><circle cx="69" cy="14" r="11.5"/>'
        '<path d="M107 6.5C104.5 4 101.5 2.5 98.5 2.5C94 2.5 91 5 91 8C91 11.5 94 12.5 99 13.5C104 14.5 107.5 16 107.5 20C107.5 24 104 25.5 99 25.5C95 25.5 91.5 24 89 21"/>'
        '</g></g></svg>')

# フィードのアイコン(点と2本の弧。currentColor で文字と同じ色になる)
FEED_ICON = ('<svg class="feed-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">'
             '<circle cx="3" cy="13" r="2" fill="currentColor"/>'
             '<path d="M1 7.5a7.5 7.5 0 0 1 7.5 7.5M1 2a13 13 0 0 1 13 13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>')

# スタイルシートを直したとき、ブラウザに残った古いものを使わせないため、中身のハッシュをURLに付ける
CSS_VER = hashlib.sha1((ROOT / "static" / "style.css").read_bytes()).hexdigest()[:8]

def page(title, body, *, desc="", path="/", image="", kind="website", extra_head=""):
    full_title = title if title == SITE["title"] else f"{title} | {SITE['title']}"
    url = BASE + path
    og_img = (f'<meta property="og:image" content="{image}"><meta name="twitter:card" content="summary_large_image">' if image
              else f'<meta property="og:image" content="{BASE}/brand/icon-512x512.png"><meta name="twitter:card" content="summary">')
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(full_title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{html.escape(title)}"><meta property="og:description" content="{html.escape(desc)}">
<meta property="og:type" content="{kind}"><meta property="og:url" content="{url}"><meta property="og:site_name" content="{SITE['title']}">
<meta name="application-name" content="{SITE['title']}">
<link rel="icon" href="{PATH}/brand/favicon.ico" sizes="any"><link rel="icon" href="{PATH}/brand/reos-icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{PATH}/brand/apple-touch-icon.png">
{og_img}
<link rel="alternate" type="application/rss+xml" title="{SITE['title']}(RSS)" href="{PATH}/rss.xml">
<link rel="alternate" type="application/atom+xml" title="{SITE['title']}(Atom)" href="{PATH}/feed.xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700&display=swap">
<link rel="stylesheet" href="{PATH}/style.css?v={CSS_VER}">
{extra_head}
</head>
<body>
<header class="site"><div class="wrap">
<div class="brandbox"><a class="brand" href="{PATH}/">{LOGO}</a><span class="sub">{html.escape(SITE.get("descriptor", ""))}</span></div>
<nav><a href="{PATH}/">レポート</a><a href="{PATH}/guides/">解説</a><a href="{PATH}/estimates/">公開中の推定</a><a href="{PATH}/about/">reosについて</a></nav>
</div></header>
<main class="wrap">
{body}
</main>
<footer class="site"><div class="wrap">
<p>{html.escape(SITE['footer'])}</p>
<p class="foot-links"><a href="{PATH}/about/">reosについて</a><a class="feed" href="{PATH}/feed/" aria-label="RSSで新しい記事を受け取る">{FEED_ICON}RSS</a></p>
</div></footer>
</body>
</html>
"""

def jdate(s):
    d = dt.date.fromisoformat(s[:10]); return f"{d.year}年{d.month}月{d.day}日"

def load_articles():
    arts = []
    for d in sorted((ROOT / "content").glob("*/")):
        f, m = d / "index.md", d / "meta.json"
        if not f.exists() or not m.exists(): continue
        meta = json.loads(m.read_text(encoding="utf-8"))
        if meta.get("hidden"): continue
        text = f.read_text(encoding="utf-8")
        arts.append(dict(slug=d.name, dir=d, text=text, title=title_of(text), desc=summary(plain(body_without_title(text))), lead_text=plain(body_without_title(text)), **meta))
    arts.sort(key=lambda a: (a.get("published", ""), a["slug"]), reverse=True)
    return arts

def first_image(a):
    m = re.search(r"!\[[^\]]*\]\(([^)\s]+)\)", a["text"])
    return f"{BASE}/articles/{a['slug']}/{m.group(1)}" if m and not m.group(1).startswith("http") else ""

# ---------- 公開中の推定(data/estimates/*.json。reos-harness の site_estimates.py が作る) ----------
PREF_ORDER = "北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県 茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県 新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県 三重県 滋賀県 京都府 大阪府 兵庫県 奈良県 和歌山県 鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県 福岡県 佐賀県 長崎県 熊本県 大分県 宮崎県 鹿児島県 沖縄県".split()

def man(v):
    """円/㎡ を 万円/㎡ の小数1桁に。"""
    return "—" if v is None else f"{v / 10000:.1f}"

def pct(r):
    return None if not r["last_year"] else r["estimate"] / r["last_year"] - 1

def fmt_pct(v):
    return "—" if v is None else f"{v * 100:+.1f}%"

def estimate_chart(e, n, W=600, cls=""):
    """図: 都道府県ごとの、推定値の前年同期比(市区町村の中央値)。前年同期の取引が10件以上の市区町村が3つ以上ある都道府県だけ。
    色は voice-and-tone.md の配色(PRIMARY #1f5fae、REF 灰、ACCENT #e0702f)。SVGを直接書く(build.py は標準ライブラリだけ)。"""
    import statistics as stt
    ok = [r for r in e["rows"] if r["last_year"] and r["last_year_n"] >= 10]
    by = {}
    for r in ok: by.setdefault(r["pref"], []).append(pct(r))
    prefs = sorted(((p, stt.median(v), len(v)) for p, v in by.items() if len(v) >= 3), key=lambda x: x[1], reverse=True)
    if not prefs: return ""
    nat = stt.median([pct(r) for r in ok])
    lo = min(min(v for _, v, _ in prefs), 0, nat); hi = max(max(v for _, v, _ in prefs), 0, nat)
    import math; step = 0.05; lo = math.floor(lo / step) * step; hi = math.ceil(hi / step) * step
    L, R, T, RH = 72, 52, 28, 28
    H = T + RH * len(prefs) + 36
    X = lambda v: L + (v - lo) / (hi - lo) * (W - L - R)
    s = [f'<svg class="chart{cls}" viewBox="0 0 {W} {H}" role="img" aria-label="都道府県別の、推定値の前年同期比">']
    k = round(lo / step)
    while k * step <= hi + 1e-9:
        v = k * step; x = X(v)
        s.append(f'<line x1="{x:.1f}" y1="{T - 8}" x2="{x:.1f}" y2="{H - 30}" class="{"zero" if k == 0 else "grid"}"/>'
                 f'<text x="{x:.1f}" y="{H - 12}" class="tick" text-anchor="middle">{v * 100:+.0f}%</text>'.replace("+0%", "0%"))
        k += 1
    xn = X(nat)
    s.append(f'<line x1="{xn:.1f}" y1="{T - 12}" x2="{xn:.1f}" y2="{H - 30}" class="nat"/><text x="{xn + 4:.1f}" y="{T - 14}" class="natl">全国 {nat * 100:+.1f}%</text>')
    for i, (p, v, c) in enumerate(prefs):
        y = T + RH * i + RH / 2; x = X(v)
        s.append(f'<g><title>{p}: {v * 100:+.1f}%({c}市区町村の中央値)</title>'
                 f'<text x="{L - 12}" y="{y + 4:.1f}" class="lab" text-anchor="end">{p}</text>'
                 f'<line x1="{X(0):.1f}" y1="{y:.1f}" x2="{x:.1f}" y2="{y:.1f}" class="stem"/>'
                 f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" class="dot"/>'
                 f'<text x="{x + (10 if v >= 0 else -10):.1f}" y="{y + 4:.1f}" class="val" text-anchor="{"start" if v >= 0 else "end"}">{v * 100:+.1f}%</text></g>')
    s.append("</svg>")
    return "".join(s)

def estimate_figure(e, n):
    """パソコン用(幅600)とスマホ用(幅360。文字が潰れないよう、同じ文字の大きさで横を詰める)の2枚を作り、CSSで出し分ける。"""
    d = estimate_chart(e, n, 600, " wide"); m = estimate_chart(e, n, 360, " narrow")
    if not d: return ""
    return f'<figure class="fig"><figcaption>図{n} 都道府県別の、推定値の前年同期比(市区町村の中央値)</figcaption>{d}{m}</figure>'

# ---------- 地図(static/map/japan.json。tools/make_map.py が国土数値情報「行政区域」2021年から作る。政令指定都市の区まで分かれている) ----------
# 2021年より後に区が再編された浜松市は、新しい区に当たる2021年時点の区を同じ色で塗る(北区は大半が浜名区に入ったので浜名区に含める)
MAP_ALIAS = {"22138": ["22131", "22132", "22133", "22134"], "22139": ["22135", "22136"]}
BINS = [(-1e9, -0.10, "#b4521c"), (-0.10, -0.05, "#e0702f"), (-0.05, -0.02, "#f2b48a"), (-0.02, 0.02, "#cfd5dc"),
        (0.02, 0.05, "#9dbbe3"), (0.05, 0.10, "#4f86c6"), (0.10, 1e9, "#1f5fae")]
BIN_LABEL = ["−10%以下", "−10〜−5%", "−5〜−2%", "−2〜+2%", "+2〜+5%", "+5〜+10%", "+10%以上"]

def color(v):
    return next(c for lo, hi, c in BINS if lo <= v < hi)

def estimate_map_svg(e):
    """地図のSVG(別ファイル。地図を開いたときに読み込む)。塗った区域には data-i(値のカードの番号)と data-q(検索用の地名)を付ける。"""
    f = ROOT / "static" / "map" / "japan.json"
    if not f.exists(): return None
    geo = json.loads(f.read_text(encoding="utf-8")); muni, names = geo["muni"], geo["names"]
    by = {}
    for r in e["rows"]:
        if pct(r) is None: continue
        for c in MAP_ALIAS.get(r["code"], [r["code"]]):
            if c in muni: by[c] = r
    info, idx = [], {}
    x0, y0, x1, y1 = geo["bbox"]; ok = geo["okinawa_box"]
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" class="map" viewBox="{x0} {y0} {x1 - x0} {y1 - y0}" data-full="{x0} {y0} {x1 - x0} {y1 - y0}">',
         f'<rect x="{ok[0]}" y="{ok[1]}" width="{ok[2] - ok[0]}" height="{ok[3] - ok[1]}" class="inset"/><g class="land">']
    for c, d in muni.items():
        if c not in by: s.append(f'<path d="{d}" data-n="{html.escape("".join(names[c]))}"/>')
    s.append('</g><g class="data">')
    for c, d in muni.items():
        if c not in by: continue
        r = by[c]
        if r["code"] not in idx:
            idx[r["code"]] = len(info)
            info.append([r["pref"] + r["name"], color(pct(r)), fmt_pct(pct(r)), man(r["estimate"]), man(r["last_year"]), r["last_year_n"]])
        s.append(f'<path d="{d}" fill="{color(pct(r))}" data-i="{idx[r["code"]]}" data-q="{html.escape(r["pref"] + r["name"])}"/>')
    s.append(f'</g><path class="pref" d="{geo["pref_border"]}"/></svg>')
    return "".join(s), info

def estimate_map(e, out):
    m = estimate_map_svg(e)
    if not m: return ""
    svg, info = m
    (out / "estimates" / f"map-{e['name']}.svg").write_text(svg, encoding="utf-8")
    legend = "".join(f'<li><i style="background:{c}"></i>{lab}</li>' for (_, _, c), lab in zip(BINS, BIN_LABEL))
    return (f'<div class="mapview" hidden data-src="{PATH}/estimates/map-{e["name"]}.svg?v={CSS_VER}"><div class="mapbar"><ul class="legend">{legend}<li><i class="nodata"></i>推定なし</li></ul></div>'
            '<div class="mapframe" tabindex="0" role="application" aria-roledescription="地図" aria-label="市区町村別の、推定値の前年同期比の地図。プラスとマイナスのキーで拡大・縮小、矢印キーで移動、0で全国">'
            '<div class="zoom"><button type="button" data-z="in" aria-label="拡大">+</button><button type="button" data-z="out" aria-label="縮小">−</button>'
            '<button type="button" data-z="reset">全国</button></div><div class="mapinfo" hidden></div>'
            '<div class="maphint" hidden><kbd class="mac">⌘</kbd><kbd class="win">Ctrl</kbd> + スクロールで拡大・縮小</div></div>'
            '<script type="application/json" class="mapdata">' + json.dumps(info, ensure_ascii=False).replace("</", "<\\/") + '</script></div>')

def estimate_main(e, n, out):
    rows = e["rows"]; by = {}
    for r in rows: by.setdefault(r["pref"], []).append(r)
    groups = ""
    for p in sorted(by, key=lambda p: PREF_ORDER.index(p) if p in PREF_ORDER else 99):
        trs = "".join(f'<tr data-q="{html.escape(p + r["name"])}"><td>{html.escape(r["name"])}</td><td class="n">{man(r["estimate"])}</td>'
                      f'<td class="n">{man(r["last_year"])}</td><td class="n">{fmt_pct(pct(r))}</td><td class="n">{r["last_year_n"]}</td></tr>' for r in by[p])
        groups += (f'<details><summary>{html.escape(p)}<span>{len(by[p])}市区町村</span></summary>'
                   f'<table class="est"><thead><tr><th>市区町村</th><th class="n">推定値<small>万円/㎡</small></th><th class="n">前年同期の実績<small>万円/㎡</small></th><th class="n">前年同期比</th><th class="n">前年同期の件数</th></tr></thead>'
                   f'<tbody>{trs}</tbody></table></details>')
    pub = re.sub(r"^.*?(（|\()", "", e["publication"]).rstrip("）)。") or e["publication"]
    pub = re.search(r"(\d{4}年\d{1,2}月[上中下]旬)", e["publication"])
    answer = '<a href="' + e["answer_url"] + '">検証の記事</a>' if e.get("answer_url") else "未"
    stats = (f'<dl class="stats"><div><dt>市区町村</dt><dd>{len(rows)}</dd></div>'
             f'<div><dt>国の公表</dt><dd>{pub.group(1) if pub else html.escape(e["publication"])}</dd></div>'
             f'<div><dt>答え合わせ</dt><dd>{answer}</dd></div></dl>')
    return f"""<section class="estimate" data-est="{e['name']}"><h2>{e['year']}年第{e['quarter']}四半期の推定</h2>
{stats}
{estimate_figure(e, n)}
<div class="toolbar"><div class="search"><label for="q-{e['name']}">地名で探す</label><input id="q-{e['name']}" type="search" placeholder="港区、札幌市、福岡県" autocomplete="off"><span class="hits" aria-live="polite"></span></div>
<div class="views" role="tablist"><button type="button" role="tab" aria-selected="true" data-view="table">表</button><button type="button" role="tab" aria-selected="false" data-view="map">地図</button></div></div>
<div class="tableview groups">{groups}</div>
{estimate_map(e, out)}</section>

"""

def estimate_conditions(e):
    jd = lambda s: f"{int(s[:4])}年{int(s[5:7])}月{int(s[8:10])}日" if s else ""
    py = e["year"] - 1
    return f"""<h3>{e['year']}年第{e['quarter']}四半期の推定({jd(e['registered'])}登録)</h3>
<table class="facts"><tbody>
<tr><th>推定の方法</th><td>{html.escape(e['method'])}</td></tr>
<tr><th>比べる相手</th><td>{html.escape(e['baseline'])}</td></tr>
<tr><th>採否の基準</th><td>{html.escape(e['criterion'])}</td></tr>
<tr><th>評価する市区町村</th><td>{html.escape(e['cells'])}</td></tr>
<tr><th>公表前に固定した証拠</th><td><a href="{e['doc_url']}">登録の文書</a>(GitHub)と、<a href="{e['archive_url']}">Internet Archive の魚拓</a></td></tr>
</tbody></table>
<p class="note">前年同期の実績と件数は、国土交通省の{py}年第{e['quarter']}四半期の公表値(取得日 {html.escape(e['snapshot'])})から集計した。前年同期の件数が10件未満の市区町村は、答え合わせの評価に入らない。前年同期比は、推定値 ÷ 前年同期の実績 − 1 である。図は、前年同期の取引が10件以上の市区町村が3つ以上ある都道府県について、市区町村の前年同期比の中央値を示した。地図の行政界は2021年1月1日時点のもので、2024年に区を再編した浜松市は、新しい区に当たる2021年時点の区を同じ色で塗っている。</p>"""

SEARCH_JS = """<script>
if (!/Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)) document.documentElement.classList.add('win');
document.querySelectorAll('.estimate').forEach(function (sec) {
  var inp = sec.querySelector('.search input'), hits = sec.querySelector('.hits');
  var tv = sec.querySelector('.tableview'), mv = sec.querySelector('.mapview'), map = null;
  function run() {
    var q = inp.value.trim(), n = 0;
    tv.querySelectorAll('details').forEach(function (d) {
      var m = 0;
      d.querySelectorAll('tbody tr').forEach(function (tr) { var ok = !q || tr.dataset.q.indexOf(q) >= 0; tr.hidden = !ok; if (ok) m++; });
      d.hidden = q && !m; d.open = !!(q && m); n += q ? m : 0;
    });
    hits.textContent = q ? n + '件' : '';
    if (map) map.search(q);
  }
  inp.addEventListener('input', run);
  sec.querySelectorAll('.views button').forEach(function (b) {
    b.addEventListener('click', function () {
      var on = b.dataset.view === 'map';
      sec.querySelectorAll('.views button').forEach(function (x) { x.setAttribute('aria-selected', String(x === b)); });
      tv.hidden = on; if (mv) mv.hidden = !on;
      if (on && mv && !map) {   // 地図は初めて開いたときに読み込む
        fetch(mv.dataset.src).then(function (r) { return r.text(); }).then(function (txt) {
          mv.querySelector('.mapframe').insertAdjacentHTML('afterbegin', txt); map = makeMap(mv); run();
        });
      } else run();
    });
  });
});

function makeMap(mv) {
  // 操作は地図アプリの慣習に合わせる
  //  Ctrl(Mac は Command)+スクロール、トラックパッドのピンチ: カーソルの位置を中心に拡大・縮小。ただのスクロールはページを動かす
  //  ドラッグ: 移動 / ダブルクリック: その位置で拡大、Shift+ダブルクリック: 縮小 / 2本指のピンチ(タッチ): 拡大・縮小
  //  キーボード(地図を選んだ状態): + = 拡大、- 縮小、矢印 移動(Shift で大きく)、0 か Home で全国、Esc でカードを閉じる
  var frame = mv.querySelector('.mapframe'), svg = frame.querySelector('svg');
  var full = svg.getAttribute('data-full').split(' ').map(Number), vb = full.slice(), MINW = full[2] / 40;
  function setVB(v) {
    var w = Math.max(MINW, Math.min(full[2], v[2])), h = w * full[3] / full[2];
    var cx = Math.max(full[0], Math.min(full[0] + full[2], v[0] + v[2] / 2)), cy = Math.max(full[1], Math.min(full[1] + full[3], v[1] + v[3] / 2));
    vb = [cx - w / 2, cy - h / 2, w, h]; svg.setAttribute('viewBox', vb.join(' '));
  }
  function toMap(cx, cy) { var r = svg.getBoundingClientRect(); return [vb[0] + (cx - r.left) / r.width * vb[2], vb[1] + (cy - r.top) / r.height * vb[3]]; }
  function zoomAt(px, py, f) { var w = Math.max(MINW, Math.min(full[2], vb[2] / f)), k = w / vb[2]; setVB([px - (px - vb[0]) * k, py - (py - vb[1]) * k, w, vb[3] * k]); }
  function zoomCenter(f) { zoomAt(vb[0] + vb[2] / 2, vb[1] + vb[3] / 2, f); }
  function pan(dx, dy) { setVB([vb[0] + dx * vb[2], vb[1] + dy * vb[3], vb[2], vb[3]]); }
  function fit(box) { var w = Math.max(box[2] - box[0], (box[3] - box[1]) * full[2] / full[3], MINW) * 1.6, h = w * full[3] / full[2]; setVB([(box[0] + box[2] - w) / 2, (box[1] + box[3] - h) / 2, w, h]); }
  frame.querySelectorAll('.zoom button').forEach(function (b) {
    b.addEventListener('click', function () { if (b.dataset.z === 'reset') setVB(full.slice()); else zoomCenter(b.dataset.z === 'in' ? 2 : 0.5); });
  });
  var hint = frame.querySelector('.maphint'), hintT;
  svg.addEventListener('wheel', function (ev) {
    if (!(ev.ctrlKey || ev.metaKey)) { hint.hidden = false; clearTimeout(hintT); hintT = setTimeout(function () { hint.hidden = true; }, 1200); return; }
    ev.preventDefault();
    var p = toMap(ev.clientX, ev.clientY), d = ev.deltaMode === 1 ? ev.deltaY * 16 : ev.deltaY;
    zoomAt(p[0], p[1], Math.exp(-d * 0.004));
  }, { passive: false });
  svg.addEventListener('dblclick', function (ev) { ev.preventDefault(); var p = toMap(ev.clientX, ev.clientY); zoomAt(p[0], p[1], ev.shiftKey ? 0.5 : 2); });
  var pts = {}, drag = null, pinch = null, down = null;
  svg.addEventListener('pointerdown', function (ev) {
    pts[ev.pointerId] = [ev.clientX, ev.clientY]; svg.setPointerCapture(ev.pointerId); down = [ev.clientX, ev.clientY];
    var ids = Object.keys(pts);
    if (ids.length === 1) { drag = [ev.clientX, ev.clientY, vb.slice()]; }
    if (ids.length === 2) { var a = pts[ids[0]], c = pts[ids[1]]; pinch = { d: Math.hypot(a[0] - c[0], a[1] - c[1]), w: vb[2], m: toMap((a[0] + c[0]) / 2, (a[1] + c[1]) / 2) }; drag = null; }
  });
  svg.addEventListener('pointermove', function (ev) {
    if (pts[ev.pointerId]) {
      pts[ev.pointerId] = [ev.clientX, ev.clientY];
      var ids = Object.keys(pts);
      if (pinch && ids.length === 2) {
        var a = pts[ids[0]], c = pts[ids[1]], d = Math.hypot(a[0] - c[0], a[1] - c[1]);
        zoomAt(pinch.m[0], pinch.m[1], vb[2] / (pinch.w * pinch.d / d));
      } else if (drag && Math.hypot(ev.clientX - drag[0], ev.clientY - drag[1]) > 3) {
        svg.classList.add('dragging'); var k = vb[2] / svg.getBoundingClientRect().width;
        setVB([drag[2][0] - (ev.clientX - drag[0]) * k, drag[2][1] - (ev.clientY - drag[1]) * k, vb[2], vb[3]]);
      }
      return;
    }
    if (ev.pointerType === 'mouse' && !pinned) { var p = at(ev); if (p) show(p, ev); else card.hidden = true; }
  });
  function up(ev) {
    delete pts[ev.pointerId];
    if (Object.keys(pts).length < 2) pinch = null;
    if (!Object.keys(pts).length) { drag = null; svg.classList.remove('dragging'); }
  }
  svg.addEventListener('pointerup', up); svg.addEventListener('pointercancel', up);
  frame.addEventListener('keydown', function (ev) {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    var s = ev.shiftKey ? 0.5 : 0.15, k = ev.key, done = true;
    if (k === '+' || k === '=') zoomCenter(2);
    else if (k === '-' || k === '_') zoomCenter(0.5);
    else if (k === 'ArrowLeft') pan(-s, 0);
    else if (k === 'ArrowRight') pan(s, 0);
    else if (k === 'ArrowUp') pan(0, -s);
    else if (k === 'ArrowDown') pan(0, s);
    else if (k === '0' || k === 'Home') setVB(full.slice());
    else if (k === 'Escape') unpin();
    else done = false;
    if (done) ev.preventDefault();
  });
  // 値のカード: マウスは乗せた所を出し、押すと固定する。タッチは押した所を出す。何もない所を押すと閉じる
  var data = JSON.parse(mv.querySelector('.mapdata').textContent), card = frame.querySelector('.mapinfo'), pinned = null;
  function esc(x) { return String(x).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function at(ev) { var el = document.elementFromPoint(ev.clientX, ev.clientY); return el && el.closest && svg.contains(el) ? el.closest('path[data-i], path[data-n]') : null; }
  function show(p, ev) {
    if (p.dataset.n) {
      card.innerHTML = '<p class="mi-head">' + esc(p.dataset.n) + '</p><p class="mi-none">推定なし</p>';
    } else {
      var d = data[+p.dataset.i];
      card.innerHTML = '<p class="mi-head">' + esc(d[0]) + '</p><p class="mi-big"><i style="background:' + d[1] + '"></i>' + d[2] + '<small>前年同期比</small></p>'
        + '<dl><div><dt>推定値</dt><dd>' + d[3] + '<small>万円/㎡</small></dd></div><div><dt>前年同期の実績</dt><dd>' + d[4] + '<small>万円/㎡</small></dd></div><div><dt>前年同期の件数</dt><dd>' + d[5] + '</dd></div></dl>';
    }
    card.hidden = false;
    var m = frame.getBoundingClientRect(), x = ev.clientX - m.left + 16, y = ev.clientY - m.top + 16;
    if (x + card.offsetWidth > m.width) x = Math.max(0, ev.clientX - m.left - card.offsetWidth - 16);
    if (y + card.offsetHeight > m.height) y = Math.max(0, ev.clientY - m.top - card.offsetHeight - 16);
    card.style.left = x + 'px'; card.style.top = y + 'px';
  }
  function unpin() { if (pinned) pinned.classList.remove('sel'); pinned = null; card.hidden = true; }
  svg.addEventListener('click', function (ev) {
    if (down && Math.hypot(ev.clientX - down[0], ev.clientY - down[1]) > 5) return;   // ドラッグのあとは押したことにしない
    var p = at(ev);
    if (pinned) pinned.classList.remove('sel');
    if (p) { pinned = p; p.classList.add('sel'); show(p, ev); } else unpin();
  });
  svg.addEventListener('pointerleave', function () { if (!pinned) card.hidden = true; });
  setVB(full.slice());
  return {
    search: function (q) {   // 当てはまる区域を囲み、そこまで寄せる
      var box = null;
      svg.querySelectorAll('.data path').forEach(function (p) {
        var on = !!q && p.dataset.q.indexOf(q) >= 0; p.classList.toggle('hit', on);
        if (on) { var b = p.getBBox(); box = box ? [Math.min(box[0], b.x), Math.min(box[1], b.y), Math.max(box[2], b.x + b.width), Math.max(box[3], b.y + b.height)] : [b.x, b.y, b.x + b.width, b.y + b.height]; }
      });
      if (box) fit(box); else if (!q) setVB(full.slice());
    }
  };
}
</script>"""

def estimates_page(out):
    (out / "estimates").mkdir(parents=True, exist_ok=True)
    es = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data" / "estimates").glob("*.json"), reverse=True)] if (ROOT / "data" / "estimates").exists() else []
    body = ('<article><h1>公開中の推定</h1>'
            '<p>国土交通省が取引価格を公表する前に推定した、市区町村別の中古マンションの1㎡あたり価格。</p>'
            + ("".join(estimate_main(e, i + 1, out) for i, e in enumerate(es)) if es else "<p>公開中の推定はまだない。</p>")
            + '<footer class="fine">'
            + ('<h2>推定の条件と証拠</h2><p>推定値は公表前にGitHubで固定し、Internet Archive に保存しているため、あとから書き換えられない。公表後に実績と照合し、外れた市区町村も含めて検証の記事で報告する。</p>'
               + "".join(estimate_conditions(e) for e in es) if es else "")
            + '<h2>出典</h2><p>出典:国土交通省 不動産情報ライブラリ(https://www.reinfolib.mlit.go.jp/)「不動産取引価格情報」をもとに作成者が加工して作成。推定は作成者によるもので、国土交通省が作成・公表したものではない。</p>'
            '<p>地図:「国土数値情報(行政区域データ)」(国土交通省)(https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2021.html)をもとに作成者が加工して作成。原典は国土地理院「数値地図(国土基本情報)」の行政区画データ。</p>'
            '<p>このサービスは、国土交通省の不動産情報ライブラリのAPI機能を使用していますが、提供情報の最新性、正確性、完全性等が保証されたものではありません。</p></footer></article>'
            + SEARCH_JS)
    d = out / "estimates"; d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page("公開中の推定", body, desc="国の公表前に公開した、市区町村別の中古マンションの1㎡あたり価格の推定値。", path="/estimates/"), encoding="utf-8")

def guide_index(guides, top=False):
    """解説の目次。グループ(書類の読み方/指標と利回りの計算)ごとの欄に、短い題を並べる。日付は出さない(読み物ではなく手引きなので)。"""
    if not guides: return ""
    cols = ""
    for _, name in GUIDE_GROUPS + [("", "その他")]:
        gs = sorted((a for a in guides if guide_group(a) == name), key=lambda a: a.get("key", ""))
        if not gs: continue
        items = "".join(f'<li><a href="{PATH}/articles/{a["slug"]}/"><span class="gt">{inline(short_title(a))}</span>'
                        + ("" if top else f'<span class="gd">{html.escape(a["desc"])}</span>') + '</a></li>' for a in gs)
        cols += f'<section><h3>{name}</h3><ul>{items}</ul></section>'
    head = f'<h2 class="list"><a href="{PATH}/guides/">解説</a></h2>' if top else ""
    return f'<div class="guides{" top" if top else ""}">{head}<div class="gcols">{cols}</div></div>'

def guides_page(out, guides):
    d = out / "guides"; d.mkdir(parents=True, exist_ok=True)
    body = '<article><h1>解説</h1>' + (guide_index(guides) or '<p class="empty">公開済みの解説はまだない。</p>') + '</article>'
    (d / "index.html").write_text(page("解説", body, desc="収益物件の書類の読み方と、投資指標・利回りの計算方法の解説。", path="/guides/"), encoding="utf-8")

def build(out):
    if out.exists(): shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    shutil.copy(ROOT / "static" / "style.css", out / "style.css")
    shutil.copytree(ROOT / "static" / "brand", out / "brand")
    shutil.copy(ROOT / "static" / "brand" / "favicon.ico", out / "favicon.ico")   # /favicon.ico を直接見に来るブラウザ向け
    arts = load_articles()
    for a in arts:
        o = out / "articles" / a["slug"]; o.mkdir(parents=True)
        for p in a["dir"].iterdir():
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg", ".csv", ".xlsx"): shutil.copy(p, o / p.name)
        dates = f'<span>公開日 <time datetime="{a["published"][:10]}">{jdate(a["published"])}</time></span>'
        if a.get("updated") and a["updated"][:10] != a["published"][:10]:
            dates += f'<span>更新日 <time datetime="{a["updated"][:10]}">{jdate(a["updated"])}</time></span>'
        ld = json.dumps({"@context": "https://schema.org", "@type": "Article", "headline": a["title"], "datePublished": a["published"][:10],
                         "dateModified": (a.get("updated") or a["published"])[:10], "author": {"@type": "Organization", "name": SITE["title"]},
                         "description": a["desc"]}, ensure_ascii=False)
        kind = (f'<a href="{PATH}/guides/">解説</a><span>{guide_group(a)}</span>' if not is_report(a) else KIND.get(a.get("kind"), ""))
        body = (f'<article class="{"report" if is_report(a) else "report guide"}"><header class="report-head"><p class="kind">{kind}</p><h1>{inline(a["title"])}</h1>'
                f'<p class="dates">{dates}</p></header>{abstract_box(md(body_without_title(a["text"])))}</article>')
        (o / "index.html").write_text(page(a["title"], body, desc=a["desc"], path=f"/articles/{a['slug']}/", image=first_image(a), kind="article",
                                           extra_head=f'<script type="application/ld+json">{ld}</script>'), encoding="utf-8")
    def meta_line(a):
        return (f'<p class="meta"><time datetime="{a["published"][:10]}">{a["published"][:10].replace("-", ".")}</time>'
                f'<span>{KIND.get(a.get("kind"), "")}</span></p>')
    reports = [a for a in arts if is_report(a)]; guides = [a for a in arts if not is_report(a)]
    lead, rest = (reports[0], reports[1:]) if reports else (None, [])
    feature = ""
    if lead:
        img = re.search(r"!\[([^\]]*)\]\(([^)\s/]+)\)", lead["text"])
        fig = (f'<a class="lead-fig" href="{PATH}/articles/{lead["slug"]}/"><img src="{PATH}/articles/{lead["slug"]}/{img.group(2)}" alt="{html.escape(img.group(1))}"></a>'
               if img else "")
        feature = (f'<section class="lead"><h2 class="list">最新のレポート</h2>{meta_line(lead)}'
                   f'<h3 class="lead-t"><a href="{PATH}/articles/{lead["slug"]}/">{inline(lead["title"])}</a></h3>'
                   f'<p class="lead-d">{html.escape(lead["lead_text"])}</p>{fig}'
                   f'<p class="more"><a href="{PATH}/articles/{lead["slug"]}/">レポートを読む</a></p></section>')
    cards = "".join(f'<li><a href="{PATH}/articles/{a["slug"]}/">{meta_line(a)}<span class="t">{inline(a["title"])}</span>'
                    f'<span class="d">{html.escape(a["desc"])}</span></a></li>' for a in rest)
    # トップには説明の段落を置かない(サイトの説明は「reosについて」とフッター)。見出しの構造のため、h1 は画面に出さずに置く
    intro = f'<h1 class="vh">{SITE["title"]} {html.escape(SITE["descriptor"])}</h1>'
    lst = (feature + (f'<h2 class="list">過去のレポート</h2><ul class="cards">{cards}</ul>' if rest else "")) if reports else '<h2 class="list">レポート</h2><p class="empty">公開済みのレポートはまだない。</p>'
    lst += guide_index(guides, top=True)
    site_ld = json.dumps({"@context": "https://schema.org", "@type": "WebSite", "name": SITE["title"], "alternateName": f'{SITE["title"]} {SITE["descriptor"]}',
                          "description": SITE["descriptor"], "url": BASE + "/"}, ensure_ascii=False)
    (out / "index.html").write_text(page(SITE["title"], intro + lst, desc=f'{SITE["descriptor"]}。{SITE["intro"]}',
                                         extra_head=f'<script type="application/ld+json">{site_ld}</script>'), encoding="utf-8")
    for p in (ROOT / "pages").glob("*.md"):
        t = p.read_text(encoding="utf-8"); o = out / p.stem; o.mkdir(parents=True, exist_ok=True)
        (o / "index.html").write_text(page(title_of(t), f'<article><h1>{inline(title_of(t))}</h1>{md(body_without_title(t))}</article>',
                                           desc=plain(body_without_title(t))[:140], path=f"/{p.stem}/"), encoding="utf-8")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entries = "".join(f"""<entry><title>{html.escape(a['title'])}</title><link href="{BASE}/articles/{a['slug']}/"/><id>{BASE}/articles/{a['slug']}/</id>
<published>{a['published'][:10]}T00:00:00Z</published><updated>{(a.get('updated') or a['published'])[:10]}T00:00:00Z</updated><summary>{html.escape(a['desc'])}</summary></entry>
""" for a in arts[:30])
    (out / "feed.xml").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>{SITE['title']}</title><link href="{BASE}/"/><id>{BASE}/</id><updated>{now}</updated>
<author><name>{SITE['title']}</name></author><icon>{BASE}/brand/favicon-32x32.png</icon><logo>{BASE}/brand/icon-512x512.png</logo>
{entries}</feed>
""", encoding="utf-8")
    items = "".join(f"""<item><title>{html.escape(a['title'])}</title><link>{BASE}/articles/{a['slug']}/</link><guid isPermaLink="true">{BASE}/articles/{a['slug']}/</guid>
<pubDate>{dt.datetime.fromisoformat(a['published'][:10]).strftime('%a, %d %b %Y')} 00:00:00 +0900</pubDate><description>{html.escape(a['desc'])}</description></item>
""" for a in arts[:30])
    (out / "rss.xml").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{SITE['title']}</title><link>{BASE}/</link>
<description>{html.escape(SITE['descriptor'])}</description><language>ja</language><image><url>{BASE}/brand/icon-512x512.png</url><title>{SITE['title']}</title><link>{BASE}/</link></image><atom:link href="{BASE}/rss.xml" rel="self" type="application/rss+xml"/>
{items}</channel></rss>
""", encoding="utf-8")
    # フィードの案内のページ。フッターの RSS ボタンはここに来る(XMLのファイルはブラウザで開いても読めないため)
    latest = "".join(f'<li><a href="{PATH}/articles/{a["slug"]}/">{inline(a["title"])}</a>(<time>{a["published"][:10].replace("-", ".")}</time>)</li>' for a in arts[:5])
    fd = out / "feed"; fd.mkdir(parents=True, exist_ok=True)
    fd.joinpath("index.html").write_text(page("RSSで新しい記事を受け取る", f"""<article><h1>RSSで新しい記事を受け取る</h1>
<p>次のアドレスをフィードリーダー(Feedly、Inoreader、NetNewsWire など)に登録すると、reos に新しい記事が公開されるたびに届く。</p>
<p class="feed-url"><code>{BASE}/rss.xml</code></p>
<p>Atom 形式に対応したリーダーでは <code>{BASE}/feed.xml</code> も使える。多くのリーダーは、サイトのアドレス <code>{BASE}/</code> を入れるだけでも見つける。</p>
<h2>最近の記事</h2>{f'<ul>{latest}</ul>' if latest else '<p>公開済みの記事はまだない。</p>'}</article>""",
        desc="reos の新しい記事をフィードリーダーで受け取るためのアドレス。", path="/feed/"), encoding="utf-8")
    estimates_page(out)
    guides_page(out, [a for a in arts if not is_report(a)])
    urls = [f"{BASE}/", f"{BASE}/about/", f"{BASE}/estimates/", f"{BASE}/guides/"] + [f"{BASE}/articles/{a['slug']}/" for a in arts]
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"<url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n", encoding="utf-8")
    return arts

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=str(ROOT / "docs")); a = ap.parse_args()
    arts = build(Path(a.out)); print(f"記事 {len(arts)} 本を {a.out} に書き出した")
