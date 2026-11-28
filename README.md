# Explained

Plain-language illustrated explainer pages, grouped by topic, with one search across all of them.

## Layout

- `src/<topic>/<page>.html` is a finished page. An optional `<page>.json` next to it holds `summary`, `tags`, `date`, `added`, `title` and `examples`. `date` is the article's own date (for a video page, the day the video was published): it is shown on the page where the page has `<time data-ss-date></time>` (otherwise in the breadcrumb bar), on cards and in search results, and newer pages get a small boost in search. Search also has a "Newest" sort.
- `assets/` is the shared header, footer, styles and search script that the build injects into every page.
- `tools/build.py` builds the whole site (home page, topic pages, search page, `search-index.json`) into `public/`.
- `tools/deploy.sh` runs on the VM: pull, build, publish to nginx.
- `tools/autodeploy.sh` runs on the VM from a systemd timer every 5 minutes. It fetches `main` and calls `deploy.sh` when there is a new commit, so a push goes live by itself. Set it up once with `bash tools/install_autodeploy.sh`.
  To see what it did: `journalctl -u explained-autodeploy -n 20 --no-pager`. To turn it off: `sudo systemctl disable --now explained-autodeploy.timer`.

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
