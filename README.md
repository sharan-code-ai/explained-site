# Explained

Plain-language illustrated explainer pages, grouped by topic, with one search across all of them.

## Layout

- `src/<topic>/<page>.html` is a finished page. An optional `<page>.json` next to it holds `summary`, `tags`, `added`, `title` and `examples`.
- `assets/` is the shared header, footer, styles and search script that the build injects into every page.
- `tools/build.py` builds the whole site (home page, topic pages, search page, `search-index.json`) into `public/`.
- `tools/deploy.sh` runs on the VM: pull, build, publish to nginx.

## Build locally

    pip install -r requirements.txt
    python3 tools/build.py --src src --out public

## Topics

The topic folders are listed in `TOPICS` at the top of `tools/build.py`. A topic appears on the home page once it has `MIN_PAGES` pages.
