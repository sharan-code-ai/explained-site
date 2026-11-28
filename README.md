# Explained

Plain-language illustrated explainer pages, grouped by topic, with one search across all of them.

## Layout

- `src/<topic>/<page>.html` is a finished page. An optional `<page>.json` next to it holds `summary`, `tags`, `date`, `added`, `title` and `examples`. `date` is the article's own date (for a video page, the day the video was published): it is shown on the page where the page has `<time data-ss-date></time>` (otherwise in the breadcrumb bar), on cards and in search results, and newer pages get a small boost in search. Search also has a "Newest" sort.
- `assets/` is the shared header, footer, styles and search script that the build injects into every page. It also holds the article kit (`article.css`, `article.js`, `fonts/`), which a long-read page links itself (see below).
- `tools/build.py` builds the whole site (home page, topic pages, search page, `search-index.json`) into `public/`.
- `tools/deploy.sh` runs on the VM: pull, build, publish to nginx.
- `tools/autodeploy.sh` runs on the VM from a systemd timer every 5 minutes. It fetches `main` and calls `deploy.sh` when there is a new commit, so a push goes live by itself. Set it up once with `bash tools/install_autodeploy.sh`.
  To see what it did: `journalctl -u explained-autodeploy -n 20 --no-pager`. To turn it off: `sudo systemctl disable --now explained-autodeploy.timer`.

## Article kit

A calm reading style for long explainers: serif text (Literata for the body, Newsreader for headings), one comfortable column, a dark header band, chapter numbers, and claim cards that show a label. The fonts are self-hosted in `assets/fonts/` (trimmed copies, SIL Open Font License), so pages do not call Google Fonts.

To use it, put this in the page's `<head>` and wrap the page in `<div class="ar">`:

    <link rel="preload" href="/assets/fonts/literata-roman.woff2" as="font" type="font/woff2" crossorigin>
    <link rel="preload" href="/assets/fonts/newsreader-display.woff2" as="font" type="font/woff2" crossorigin>
    <link rel="stylesheet" href="/assets/article.css">
    <script src="/assets/article.js" defer></script>

The build adds a `?v=<hash>` to those links, so a changed file is always re-fetched. Every rule is scoped under `.ar`, so nothing touches the shared header and footer. `src/politics/zelenskyy-interview-explained.html` is the reference page.

Page skeleton, top to bottom: the icon sprite, `<div class="progress"><i></i></div>`, then

- `header.hero` > `.hero-in` > `.hero-text` (`.eyebrow`, `h1` with a `.hl` span, `.lede`, `.byline`) and optionally `figure.tally` (the scoreboard).
- `section.sec` (add `.band` for a white strip). Inside: `.grid`, whose children are the reading column. Give a child `.wide` to let it break out to 57rem (tables, side-by-side cards) or `.full` for edge to edge. Give each section `id`, `aria-labelledby` and `data-toc="Short name"`: wide screens get a chapter list built from `data-toc`.
- `.head` > `p.kick` (`<span class="no">2</span>` + a short topic) + `h2`. Then `.prose`, `.note`, `.warn`, `.fine`, figures and claims.
- `footer.srcs.sec` for the sources.

Building blocks:

| Block | Markup |
|---|---|
| Claim card | `<article class="claim k-part">` > `.top` (`p.says` with `<span class="av" data-i="Z">` and the speaker, `p.quote`) + `.verdict` (`p.label` with an icon and the label, `p.why`). Colour classes: `k-ok`, `k-part`, `k-cant`, `k-opin`, `k-no`. |
| Inline label | `<span class="chip c-ok">` with the same five suffixes (`c-ok`, `c-part`, `c-cant`, `c-opin`, `c-no`). |
| Figure | `<figure class="fig">` with `p.fig-t`, an inline SVG (`class="sv"`), a list or bars, and `figcaption`. |
| Timeline | `<ol class="tl">` with `<li><span class="when"><b>date</b></span><span class="what">text</span></li>`. |
| Numbered steps | `<ol class="steps">` with `<li><b>Title</b>text</li>`. |
| Bars | `p.grp` group titles, then `.bar` rows with `.lab`, `.track > .fill` (set `--w`) and `.val`. Add `data-once` to the figure to animate on first view. |
| Two cards | `<div class="two wide">` with two `.card` (an `h3` and a `ul`). |
| Short version | `ol.points` of `<li><a href="#id"><span class="num">1</span><h3>..</h3><p>..</p><span class="more">..</span></a></li>`, then `.pattern`. |
| Tables | `.tbl` inside `.scroll`; give cells `data-l="Column name"` so they turn into cards on phones. |
| Glossary | `dl.gloss` with `<div><dt>..</dt><dd>..</dd></div>` rows. |

`article.js` does three things when the hooks exist: filters a claims table (`#ar-filters` buttons with `data-f`, `#ar-ledger` rows with `data-k`, `#ar-count`), reveals `[data-once]` and `[data-live]` blocks when they scroll into view (skipped for reduced motion), and draws the reading progress bar and the chapter list.

## Build locally

    pip install -r requirements.txt
    python3 tools/build.py --src src --out public

## Topics

The topic folders are listed in `TOPICS` at the top of `tools/build.py`. A topic appears on the home page once it has `MIN_PAGES` pages.

## Search

Search is hybrid: meaning (embeddings) plus keywords (BM25).

- `tools/index.py` embeds new or changed sections into `data/search.db` (SQLite). `deploy.sh` runs it on every deploy.
- `tools/search_api.py` serves `/api/search` (nginx proxies `/api/` to it, rate-limited).
- The embedding model is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (works for Hindi too).
- If the API is down, `assets/site.js` falls back to keyword search in the browser.
- `tools/setup_search.sh` is the one-time VM setup. Tuning knobs (environment variables): `EXPLAINED_SEM_FLOOR`, `EXPLAINED_SEM_WINDOW`, `EXPLAINED_KW_COVERAGE`.

Vectors are compared exactly with numpy, which is fast and simple at this size (thousands of sections). Past tens of thousands, swap in an approximate index.
