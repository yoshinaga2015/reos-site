# reos-site

reos のサイト。https://yoshinaga2015.github.io/reos-site/ (GitHub Pages、main ブランチの `docs/` を公開)。

記事はAIのbotが書き、別の編集長botのレビューを通ったものを、公開の門番(reos-harness の `src/publish_gate.py`)が自動でここに置きます(ADR-0031)。記事(`content/`)は、人もbotも直接は書きません。見た目と固定ページは、Claudeが直したものを `reos-push`(~/reos の README)で反映します。

## ファイル

- `content/<記事>/` — 記事(`index.md`)、図、`meta.json`(種類・公開日・更新日・元の下書き)
- `pages/` — 固定ページ(reosについて)
- `site.json` — サイト名、添え書き(`descriptor`)、検索結果用の説明(`intro`。画面には出さない)、フッターの文
- `static/style.css` — 見た目。決まりは reos-media の `docs/voice-and-tone.md`「図と画像」。2026-12-20 に unslop(Damir Sokolovsky、CC BY 4.0)の手順で点検した
- `static/brand/` — ロゴキット(Yuki 作)から使うもの: ファビコン、ホーム画面用アイコン、SNSとフィードの画像。ヘッダーの横組みロゴは `build.py` にSVGで埋め込み、ダークモードで色が変わる
- `build.py` — `docs/` を作る(Python 3.10以上の標準ライブラリだけ)。`python3 build.py`
- `docs/` — 公開されるHTML(build.py が作る)

## build.py が作るもの

- トップ: 最新のレポート(題・要旨・図1)と、過去のレポートの一覧。サイトの説明は置かない(「reosについて」とフッター)
- 記事のページ、固定ページ
- `feed/` — RSSの案内ページ(フッター右端のRSSボタンの行き先)
- `rss.xml`(RSS 2.0)と `feed.xml`(Atom)、`sitemap.xml`、`robots.txt`
- スタイルシートのURLには中身のハッシュを付ける(`style.css?v=…`)。見た目を直すと、ブラウザに残った古いものを使わずにすぐ反映される

## 記事を取り下げる

`content/<記事>/meta.json` に `"hidden": true` を足して build.py を実行し、pushします。
