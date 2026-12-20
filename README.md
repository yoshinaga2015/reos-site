# reos-site

reos のサイト。https://yoshinaga2015.github.io/reos-site/ (GitHub Pages、main ブランチの `docs/` を公開)。

記事はAIのbotが書き、別の編集長botのレビューを通ったものを、公開の門番(reos-harness の `src/publish_gate.py`)が自動でここに置きます(ADR-0031)。記事(`content/`)は、人もbotも直接は書きません。見た目と固定ページは、Claudeが直したものを `reos-push`(~/reos の README)で反映します。

## ファイル

- `content/<記事>/` — 記事(`index.md`)、図、`meta.json`(種類・公開日・更新日・元の下書き)
- `pages/` — 固定ページ(reosについて)
- `data/estimates/` — 「公開中の推定」のデータ(事前登録ごとのJSON。市区町村名、推定値、前年同期の実績と件数)。公開の門番が reos-harness の `src/site_estimates.py` で、事前登録が増えたときに足す
- `site.json` — サイト名、添え書き(`descriptor`)、検索結果用の説明(`intro`。画面には出さない)、フッターの文
- `static/style.css` — 見た目。決まりは reos-media の `docs/voice-and-tone.md`「図と画像」。2026-12-20 に unslop(Damir Sokolovsky、CC BY 4.0)の手順で点検した
- `static/brand/` — ロゴキット(Yuki 作)から使うもの: ファビコン、ホーム画面用アイコン、SNSとフィードの画像。ヘッダーの横組みロゴは `build.py` にSVGで埋め込み、ダークモードで色が変わる
- `static/map/japan.json` — 地図の行政界。国土地理院「地球地図日本」(2016年公開、行政界は2015年1月1日時点)を jpn-atlas 1.0.2 経由で取り、簡略化して投影したSVGのパス(沖縄県は左上の囲み)。政令指定都市は区に分かれていない
- `build.py` — `docs/` を作る(Python 3.10以上の標準ライブラリだけ)。`python3 build.py`
- `docs/` — 公開されるHTML(build.py が作る)

## build.py が作るもの

- トップ: 最新のレポート(題・要旨・図1)と、過去のレポートの一覧。サイトの説明は置かない(「reosについて」とフッター)
- 記事のページ、固定ページ
- `estimates/` — 公開中の推定(ヘッダーの「公開中の推定」の行き先)。登録ごとに、要点の数字、都道府県別の図、地名の検索、表と地図の切り替え(地図は前年同期比で塗り分け、政令指定都市は区の中央値)、ページ下部に推定の条件と証拠
- `feed/` — RSSの案内ページ(フッター右端のRSSボタンの行き先)
- `rss.xml`(RSS 2.0)と `feed.xml`(Atom)、`sitemap.xml`、`robots.txt`
- スタイルシートのURLには中身のハッシュを付ける(`style.css?v=…`)。見た目を直すと、ブラウザに残った古いものを使わずにすぐ反映される

## 記事を取り下げる

`content/<記事>/meta.json` に `"hidden": true` を足して build.py を実行し、pushします。
