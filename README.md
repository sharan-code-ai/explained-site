# Explained

Plain-language illustrated explainer pages, grouped by topic, with one search across all of them.

## Layout

- `src/<topic>/<page>.html` is a finished page. An optional `<page>.json` next to it holds `summary`, `tags`, `date`, `added`, `title` and `examples`. `date` is the article's own date (for a video page, the day the video was published): it is shown on the page where the page has `<time data-ss-date></time>` (otherwise in the breadcrumb bar), on cards and in search results, and newer pages get a small boost in search. Search also has a "Newest" sort.
- `assets/` is the shared header, footer, styles and search script that the build injects into every page. It also holds the article kit (`article.css`, `article.js`, `fonts/`), which a long-read page links itself (see below).
- `tools/build.py` builds the whole site (home page, topic pages, search page, `search-index.json`) into `public/`.
- `tools/make_map.py` draws a country-level map for an article and prints the HTML for it (see "Maps and pictures" below).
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
| Map | `<figure class="fig map">` made by `tools/make_map.py` (an inline SVG with HTML pins and names on top). Add `wide` to the figure for a bigger map. |
| Street map | `<figure class="fig map">` with `p.fig-t`, an OpenStreetMap `<iframe class="mapframe">` and a `figcaption` with the credit. |
| Photo | `<figure class="fig photo">` with an optional `p.fig-t`, one `<img>` and a `figcaption` with the credit. For two or three pictures put the `<img>`s in `<div class="photos">`. |

`article.js` does three things when the hooks exist: filters a claims table (`#ar-filters` buttons with `data-f`, `#ar-ledger` rows with `data-k`, `#ar-count`), reveals `[data-once]` and `[data-live]` blocks when they scroll into view (skipped for reduced motion), and draws the reading progress bar and the chapter list.

## Maps and pictures

Add one wherever it helps the reader: a map when the story depends on where things are (countries, cities, borders, routes, battle areas, trade lines), a picture when seeing the thing helps (a building, a landscape, an animal, a machine, an instrument, an exercise position).

**Country-level maps.** `tools/make_map.py` (standard library only) downloads Natural Earth borders once (public domain, cached in `~/.cache/explained-maps`) and prints a `<figure class="fig map">` to paste into the page:

    python3 tools/make_map.py --bbox 21,43.5,41,53.5 --focus Ukraine --labels Poland,Belarus,Russia,Romania \
        --pin "Kyiv=50.45,30.52@r" --pin "Lviv=49.84,24.03@r" \
        --title "Where the places in this story are" --caption "Two of the cities in the story." > /tmp/map.html

- `--bbox` is west,south,east,north in degrees. Check the result on a phone width: places closer than about 3% of the map width overlap, so use a closer `--bbox` for those.
- Pin coordinates come from the place's Wikipedia or Wikidata page, never from memory. `@r`, `@l`, `@t` or `@b` puts the name to the right, left, above or below its dot.
- `--focus` shades countries and `--labels` names some. Spelling follows Natural Earth: `python3 tools/make_map.py --find czech` lists matches. A name with no room is moved or left out, and the script says so.
- `--route "lat,lon lat,lon ..."` draws a dashed line (a journey, a pipeline).
- Borders: the default is Natural Earth's India view (`--worldview ind`). It draws India's boundary as India does and keeps Crimea inside Ukraine. The plain Natural Earth default draws Crimea in Russia, so do not use `--worldview default` unless you mean it. The caption always names the data and the view. A front line or an occupied area is never drawn from memory: use a dated, free-licence map from Wikimedia Commons and credit it.
- It draws countries only. For regions inside a country (states, districts) or a coastline close-up, use a free-licence map from Wikimedia Commons or the street map below.

**Street maps.** A zoomed view of a town or a neighbourhood is an OpenStreetMap embed in a `figure.fig.map`. It loads for the reader and shows its own credit; the figure caption repeats it and links to the full map:

    <figure class="fig map"><p class="fig-t">Bucha on a street map</p>
    <iframe class="mapframe" title="Street map of Bucha" loading="lazy" referrerpolicy="no-referrer" src="https://www.openstreetmap.org/export/embed.html?bbox=30.15%2C50.50%2C30.30%2C50.58&amp;layer=mapnik&amp;marker=50.54%2C30.22"></iframe>
    <figcaption>&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> (ODbL). <a href="https://www.openstreetmap.org/?mlat=50.54&amp;mlon=30.22#map=13/50.54/30.22">View larger map</a>.</figcaption></figure>

**Pictures.** Use a photo only if its licence allows free use on a website: Wikimedia Commons, public domain, or Unsplash. Find it with a web search and read the licence on the image's own page. Link it from the source, do not copy it into the repo. For Commons, use the file's name with `Special:FilePath`, which always resolves to a valid thumbnail:

    <figure class="fig photo"><p class="fig-t">What it looks like</p>
    <img src="https://commons.wikimedia.org/wiki/Special:FilePath/File_name.jpg?width=960" alt="What the picture shows" width="960" height="640" loading="lazy" decoding="async">
    <figcaption>Photo: Author, CC BY-SA 4.0, via <a href="https://commons.wikimedia.org/wiki/File:File_name.jpg">Wikimedia Commons</a>. One line on why it is here.</figcaption></figure>

Set `width` and `height` to the picture's real proportions so the page does not jump while it loads. Every picture has `alt` text and a credit with author, licence and a link to its page. Never use the video's own images, and never put photos of real people on a page; draw an illustration instead. If no free picture exists, draw it in SVG.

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
