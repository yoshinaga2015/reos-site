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
KIND = {"market": "相場の分析", "answer": "推定の検証", "seo": "書類と指標の解説"}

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
            para(buf); buf = []; out.append(f"<figure>{inline(l.strip())}</figure>"); i += 1; continue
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
<nav><a href="{PATH}/">記事</a><a href="{PATH}/about/">reosについて</a><a href="{PATH}/estimates/">公開中の推定</a></nav>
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

def estimate_chart(e, n):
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
    W, L, R, T, RH = 600, 72, 52, 28, 28
    H = T + RH * len(prefs) + 36
    X = lambda v: L + (v - lo) / (hi - lo) * (W - L - R)
    s = [f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="都道府県別の、推定値の前年同期比">']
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
    return (f'<figure class="fig"><figcaption><strong>図{n} 都道府県別の、推定値の前年同期比</strong>'
            f'<span>推定値 ÷ 前年同期の実績 − 1。市区町村ごとの値の中央値。前年同期の取引が10件以上の市区町村が3つ以上ある{len(prefs)}都道府県</span></figcaption>'
            + "".join(s) + "</figure>")

def estimate_main(e, n):
    rows = e["rows"]; by = {}
    for r in rows: by.setdefault(r["pref"], []).append(r)
    groups = ""
    for p in sorted(by, key=lambda p: PREF_ORDER.index(p) if p in PREF_ORDER else 99):
        trs = "".join(f'<tr data-q="{html.escape(p + r["name"])}"><td>{html.escape(r["name"])}</td><td class="n">{man(r["estimate"])}</td>'
                      f'<td class="n">{man(r["last_year"])}</td><td class="n">{fmt_pct(pct(r))}</td><td class="n">{r["last_year_n"]}</td></tr>' for r in by[p])
        groups += (f'<details><summary>{html.escape(p)}<span>{len(by[p])}市区町村</span></summary>'
                   f'<table class="est"><thead><tr><th>市区町村</th><th class="n">推定値</th><th class="n">前年同期の実績</th><th class="n">前年同期比</th><th class="n">前年同期の件数</th></tr></thead>'
                   f'<tbody>{trs}</tbody></table></details>')
    pub = re.sub(r"^.*?(（|\()", "", e["publication"]).rstrip("）)。") or e["publication"]
    return f"""<section class="estimate"><h2>{e['year']}年第{e['quarter']}四半期の推定</h2>
<p class="meta-line">{len(rows)}市区町村。{html.escape(pub)}。答え合わせ: {(f'<a href="{e["answer_url"]}">検証の記事</a>' if e.get("answer_url") else "未")}</p>
{estimate_chart(e, n)}
<div class="search"><label for="q-{e['name']}">市区町村を探す</label><input id="q-{e['name']}" type="search" placeholder="例: 港区、札幌市、福岡" autocomplete="off" data-target="t-{e['name']}"><span class="hits" aria-live="polite"></span></div>
<p class="unit">値は1㎡あたりの価格の中央値(万円)。都道府県名を押すと開く。</p>
<div id="t-{e['name']}" class="groups">{groups}</div></section>"""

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
<p class="note">前年同期の実績と件数は、国土交通省の{py}年第{e['quarter']}四半期の公表値(取得日 {html.escape(e['snapshot'])})から集計した。前年同期の件数が10件未満の市区町村は、答え合わせの評価に入らない。前年同期比は、推定値 ÷ 前年同期の実績 − 1 である。</p>"""

SEARCH_JS = """<script>
document.querySelectorAll('.search input').forEach(function (inp) {
  var box = document.getElementById(inp.dataset.target), hits = inp.parentNode.querySelector('.hits');
  inp.addEventListener('input', function () {
    var q = inp.value.trim(), n = 0;
    box.querySelectorAll('details').forEach(function (d) {
      var m = 0;
      d.querySelectorAll('tbody tr').forEach(function (tr) { var ok = !q || tr.dataset.q.indexOf(q) >= 0; tr.hidden = !ok; if (ok) m++; });
      d.hidden = q && !m; d.open = !!(q && m); n += q ? m : 0;
    });
    hits.textContent = q ? n + '件' : '';
  });
});
</script>"""

def estimates_page(out):
    es = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data" / "estimates").glob("*.json"), reverse=True)] if (ROOT / "data" / "estimates").exists() else []
    body = ('<article><h1>公開中の推定</h1>'
            '<p>国土交通省が取引価格を公表する前に推定した、市区町村別の中古マンションの1㎡あたり価格。</p>'
            + ("".join(estimate_main(e, i + 1) for i, e in enumerate(es)) if es else "<p>公開中の推定はまだない。</p>")
            + ('<h2>推定の条件と証拠</h2><p>推定値は公表前にGitHubで固定し、Internet Archive に保存しているため、あとから書き換えられない。公表後に実績と照合し、外れた市区町村も含めて検証の記事で報告する。</p>'
               + "".join(estimate_conditions(e) for e in es) if es else "")
            + '<h2>出典</h2><p>出典:国土交通省 不動産情報ライブラリ(https://www.reinfolib.mlit.go.jp/)「不動産取引価格情報」をもとに作成者が加工して作成。推定は作成者によるもので、国土交通省が作成・公表したものではない。</p>'
            '<p>このサービスは、国土交通省の不動産情報ライブラリのAPI機能を使用していますが、提供情報の最新性、正確性、完全性等が保証されたものではありません。</p></article>'
            + SEARCH_JS)
    d = out / "estimates"; d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(page("公開中の推定", body, desc="国の公表前に公開した、市区町村別の中古マンションの1㎡あたり価格の推定値。", path="/estimates/"), encoding="utf-8")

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
        body = (f'<article class="report"><header class="report-head"><p class="kind">{KIND.get(a.get("kind"), "")}</p><h1>{inline(a["title"])}</h1>'
                f'<p class="dates">{dates}</p></header>{abstract_box(md(body_without_title(a["text"])))}</article>')
        (o / "index.html").write_text(page(a["title"], body, desc=a["desc"], path=f"/articles/{a['slug']}/", image=first_image(a), kind="article",
                                           extra_head=f'<script type="application/ld+json">{ld}</script>'), encoding="utf-8")
    def meta_line(a):
        return (f'<p class="meta"><time datetime="{a["published"][:10]}">{a["published"][:10].replace("-", ".")}</time>'
                f'<span>{KIND.get(a.get("kind"), "")}</span></p>')
    lead, rest = (arts[0], arts[1:]) if arts else (None, [])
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
    lst = (feature + (f'<h2 class="list">過去のレポート</h2><ul class="cards">{cards}</ul>' if rest else "")) if arts else '<h2 class="list">公開レポート</h2><p class="empty">公開済みの記事はまだない。</p>'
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
    urls = [f"{BASE}/", f"{BASE}/about/", f"{BASE}/estimates/"] + [f"{BASE}/articles/{a['slug']}/" for a in arts]
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"<url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n", encoding="utf-8")
    return arts

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=str(ROOT / "docs")); a = ap.parse_args()
    arts = build(Path(a.out)); print(f"記事 {len(arts)} 本を {a.out} に書き出した")
