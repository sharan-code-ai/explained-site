#!/usr/bin/env python3
"""Build the site.

  python3 tools/build.py --src src --out public

Pages live in  src/<topic>/<name>.html  (the topic is the folder name).
An optional  src/<topic>/<name>.json  can hold:
  {"summary": "...", "tags": ["..."], "date": "2026-10-22", "added": "2026-11-28", "title": "...", "examples": ["a query to suggest"]}

"date" is the article's own date: for a page made from a video, the day the video was published. It is shown on the
page, on cards and in search results, and newer pages rank a little higher in search. "added" is the day the page
joined the site. If "date" is missing, "added" is used.
A page shows its date where it has  <time data-ss-date></time>  (the build fills it in); a page without one gets the
date in the breadcrumb bar instead.

A page that wants the long-read look links  /assets/article.css  and  /assets/article.js  (see README, "Article kit").
Any  href="/assets/<file>"  or  src="/assets/<file>"  in a page gets a ?v=<hash> added so browsers pick up new versions.

The build
  * injects the shared header, footer, styles and script into every page (the page's own markup is not re-written),
  * generates the home page, one page per topic that has pages, and the search page,
  * writes search-index.json: every page cut into sections, ready for keyword search now and embeddings later.
"""
import argparse, datetime, hashlib, html, json, math, pathlib, re, shutil, sys, urllib.parse
from bs4 import BeautifulSoup

SITE_NAME = "Explained"
TAGLINE = "Big topics, explained in plain words and pictures."
MIN_PAGES = 1          # a topic shows in menus and on the home page once it has this many pages

GROUPS = [("tech", "Build and Tech"), ("world", "World"), ("life", "Money, Mind and Craft")]
TOPICS = [
    ("software", "Software Development", "tech", "Programming, web, databases, Git, DevOps, Linux and systems."),
    ("ai", "AI and Data", "tech", "How LLMs work, embeddings and RAG, machine learning, data science."),
    ("countries", "Countries and Cities", "world", "Country and city explainers, geography, why cities grow where they do."),
    ("history", "History", "world", "Events, empires, and how the present came about."),
    ("economics", "Economics and Development", "world", "How economies work, trade, inflation, why some countries grow faster."),
    ("politics", "Politics and Geopolitics", "world", "India, world affairs and policy, explained."),
    ("documentaries", "Documentaries", "world", "Video-based explainers and true stories."),
    ("money", "Money and Investing", "life", "Stock market, personal finance and taxes."),
    ("business", "Business and Startups", "life", "Starting a business, import and export, marketing."),
    ("science", "Science and Big Ideas", "life", "Physics, space, consciousness and philosophy."),
    ("mind", "Self-growth and Mind", "life", "Psychology, habits, meditation and spirituality."),
    ("fitness", "Gym and Fitness", "life", "Workouts and strength training, nutrition basics, sleep and recovery."),
    ("music", "Music and Audio", "life", "Production and mixing, guitar and vocals."),
]
NOTES = {
    "money": "Educational, not investment advice.",
    "politics": "Facts, opinions and sources are labelled.",
    "mind": "Evidence and belief are labelled.",
    "fitness": "Educational, not medical advice.",
}
FOOTER_NOTE = "Educational content only. Nothing here is investment, legal or medical advice."

TOPIC = {t[0]: {"slug": t[0], "name": t[1], "group": t[2], "blurb": t[3]} for t in TOPICS}
GROUP_NAME = dict(GROUPS)

THEME_SCRIPT = ("<script>try{var t=localStorage.getItem('ss-theme');"
                "if(t)document.documentElement.setAttribute('data-theme',t)}catch(e){}</script>")
SEARCH_ICON = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
               'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/>'
               '<path d="M20 20l-3.5-3.5"/></svg>')
THEME_ICON = ('<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5" '
              'fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 3.5v17a8.5 8.5 0 0 1 0-17z" fill="currentColor"/></svg>')
CHEVRON = ('<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" '
           'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>')

e = html.escape


def clean(s):
    return re.sub(r"\s+", " ", s).strip()


def iso_date(value, where):
    try:
        return datetime.date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ValueError(f"{where}: date must look like 2026-10-22, got {value!r}")


def long_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B')} {d.year}"


def short_date(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')} {d.year}"


def time_tag(iso, text, extra=""):
    return f'<time{extra} datetime="{iso}">{e(text)}</time>'


# ---------------------------------------------------------------- reading pages
def split_text(text, limit=900):
    if len(text) <= limit + 300:
        return [text]
    parts, cur = [], ""
    for s in re.split(r"(?<=[.!?])\s+", text):
        if cur and len(cur) + len(s) + 1 > limit:
            parts.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        parts.append(cur)
    return parts


def read_page(path, cat):
    raw = path.read_text(encoding="utf-8")
    soup = BeautifulSoup(raw, "html.parser")
    side = {}
    sc = path.with_suffix(".json")
    if sc.exists():
        side = json.loads(sc.read_text(encoding="utf-8"))
    title = side.get("title") or (clean(soup.title.get_text()) if soup.title else path.stem.replace("-", " ").title())
    md = soup.find("meta", attrs={"name": "description"})
    lead = soup.select_one(".lede, .lead")
    first_p = soup.find("p")
    summary = side.get("summary") or (md.get("content") if md else None) or \
        (clean(lead.get_text()) if lead else (clean(first_p.get_text()) if first_p else ""))
    tags = side.get("tags") or []
    pid = f"{cat}/{path.stem}"
    url = f"/{cat}/{path.name}"

    body = soup.body or soup
    for t in body.find_all(["script", "style", "svg", "noscript", "template", "nav", "aside"]):
        t.decompose()
    minutes = max(1, math.ceil(len(clean(body.get_text(" ")).split()) / 200))

    blocks = []
    for el in body.find_all(["section", "header", "footer"]):
        if el.find_parent("section"):
            continue
        if el.name == "header" and el.find("section"):
            continue
        blocks.append(el)
    if not blocks:
        blocks = [body]

    chunks, n = [], 0
    for el in blocks:
        h = el.find(["h1", "h2"])
        heading = clean(h.get_text(" ")) if h else ("Sources" if el.name == "footer" else title)
        anchor = el.get("id") or (h.get("id") if h else None)
        text = clean(el.get_text(" "))
        if len(text) < 40:
            continue
        for part in split_text(text):
            chunks.append({"id": f"{pid}:{n}", "p": pid, "u": url + (f"#{anchor}" if anchor else ""),
                           "pt": title, "c": cat, "cn": TOPIC[cat]["name"], "h": heading, "t": part, "tg": tags})
            n += 1

    added = iso_date(side.get("added") or datetime.date.today().isoformat(), f"{pid} added")
    date = iso_date(side.get("date") or added, f"{pid} date")
    page = {"id": pid, "slug": path.stem, "title": title, "url": url, "cat": cat, "summary": summary, "tags": tags,
            "added": added, "date": date, "minutes": minutes,
            "examples": side.get("examples") or [], "raw": raw, "has_desc": md is not None}
    return page, chunks


# ---------------------------------------------------------------- shell pieces
def search_form(fid):
    return (f'<form class="ss-search" role="search" action="/search/" method="get">'
            f'<label class="ss-sr" for="{fid}">Search all topics</label>'
            f'<input id="{fid}" name="q" type="search" placeholder="Search all topics…" autocomplete="off" spellcheck="false" '
            f'role="combobox" aria-expanded="false" aria-controls="{fid}-panel" aria-autocomplete="list">'
            f'<span class="ss-key" aria-hidden="true">/</span>'
            f'<button class="ss-go" type="submit" aria-label="Search">{SEARCH_ICON}</button>'
            f'<div class="ss-panel" id="{fid}-panel" role="listbox" hidden></div></form>')


def menu_html(counts):
    cols = []
    for g, gname in GROUPS:
        links = [f'<a href="/{t[0]}/">{e(t[1])}<span>{counts[t[0]]}</span></a>'
                 for t in TOPICS if t[2] == g and counts.get(t[0], 0) >= MIN_PAGES]
        if links:
            cols.append(f'<div><p class="ss-menu-h">{e(gname)}</p>{"".join(links)}</div>')
    return (f'<details class="ss-menu"><summary>Topics {CHEVRON}</summary>'
            f'<div class="ss-menu-panel">{"".join(cols)}</div></details>')


def header_html(counts, fid, crumb=None, note=None, date=None):
    bar = (f'<div class="ss-bar"><a class="ss-logo" href="/"><i aria-hidden="true"></i>{e(SITE_NAME)}</a>'
           f'{search_form(fid)}{menu_html(counts)}'
           f'<button class="ss-theme" type="button" aria-label="Switch between light and dark">{THEME_ICON}</button></div>')
    cr = ""
    if crumb:
        cr = f'<nav class="ss-crumb" aria-label="Breadcrumb">{crumb}'
        if date:
            cr += f'<span class="ss-date">{time_tag(date, long_date(date))}</span>'
        if note:
            cr += f'<span class="ss-note">{e(note)}</span>'
        cr += "</nav>"
    return f'<div class="ss-head" role="banner">{bar}{cr}</div>'


def footer_html(counts):
    links = "".join(f'<a href="/{t[0]}/">{e(t[1])}</a>' for t in TOPICS if counts.get(t[0], 0) >= MIN_PAGES)
    return (f'<div class="ss-foot" role="contentinfo"><div class="ss-foot-in">'
            f'<p><strong>{e(SITE_NAME)}</strong> · {e(TAGLINE)}</p><p>{e(FOOTER_NOTE)}</p>'
            f'<div class="ss-foot-links"><a href="/">Home</a>{links}</div></div></div>')


DATE_TAG = re.compile(r"<time\b(?=[^>]*\bdata-ss-date\b)[^>]*>.*?</time>", re.S | re.I)
ASSET_V = {}


def asset(name):
    return f"/assets/{name}?v={ASSET_V.get(name, '0')}"


def version_assets(text):
    """Add ?v=<hash> to links that point at a top-level file in /assets/ (e.g. article.css), so a changed file is re-fetched."""
    def sub(m):
        v = ASSET_V.get(m.group(2))
        return f"{m.group(1)}/assets/{m.group(2)}?v={v}{m.group(3)}" if v else m.group(0)
    return re.sub(r"""((?:href|src)=["'])/assets/([\w.-]+)(["'])""", sub, text)


def has_date_slot(raw):
    return DATE_TAG.search(raw) is not None


def inject(raw, header, footer, page):
    out = DATE_TAG.sub(lambda m: time_tag(page["date"], long_date(page["date"]), " data-ss-date"), raw)
    if not re.search(r"</head>", out, re.I) or not re.search(r"<body[^>]*>", out, re.I) or not re.search(r"</body>", out, re.I):
        raise ValueError(f"{page['id']}: needs <head>, <body> and </body> tags")
    extra = f'<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">\n<link rel="stylesheet" href="{asset("site.css")}">\n' + THEME_SCRIPT + "\n"
    if not page["has_desc"] and page["summary"]:
        extra = f'<meta name="description" content="{e(page["summary"], quote=True)}">\n' + extra
    out = re.sub(r"</head>", lambda m: extra + "</head>", out, count=1, flags=re.I)
    out = re.sub(r"(<title[^>]*>)(.*?)(</title>)", lambda m: f"{m.group(1)}{m.group(2)} · {SITE_NAME}{m.group(3)}",
                 out, count=1, flags=re.S | re.I)
    out = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + "\n" + header, out, count=1, flags=re.I)
    out = re.sub(r"</body>", lambda m: footer + f'\n<script src="{asset("site.js")}" defer></script>\n</body>', out, count=1, flags=re.I)
    return version_assets(out)


def shell_doc(title, desc, body_class, header, main, footer):
    return (f'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{e(title)}</title>\n<meta name="description" content="{e(desc, quote=True)}">\n'
            f'<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">\n<link rel="stylesheet" href="{asset("site.css")}">\n{THEME_SCRIPT}\n</head>\n'
            f'<body class="ss-body {body_class}">\n{header}\n<main class="ss-main">\n{main}\n</main>\n{footer}\n'
            f'<script src="{asset("site.js")}" defer></script>\n</body>\n</html>\n')


def card(p):
    t = TOPIC[p["cat"]]
    return (f'<a class="ss-card g-{t["group"]}" href="{e(p["url"])}"><span><span class="ss-tag g-{t["group"]}">{e(t["name"])}</span></span>'
            f'<h3>{e(p["title"])}</h3><p>{e(p["summary"])}</p>'
            f'<span class="ss-meta">{time_tag(p["date"], short_date(p["date"]))} · {p["minutes"]} min read</span></a>')


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="src")
    ap.add_argument("--out", default="public")
    ap.add_argument("--assets", default="assets")
    a = ap.parse_args()
    src, out, assets = pathlib.Path(a.src), pathlib.Path(a.out), pathlib.Path(a.assets)

    pages, chunks = [], []
    for d in sorted(p for p in src.iterdir() if p.is_dir()):
        if d.name not in TOPIC:
            print(f"warning: folder '{d.name}' is not a known topic, skipped", file=sys.stderr)
            continue
        for f in sorted(d.glob("*.html")):
            if f.name == "index.html":
                continue
            page, ch = read_page(f, d.name)
            pages.append(page)
            chunks.extend(ch)
    pages.sort(key=lambda p: (p["date"], p["added"], p["title"]), reverse=True)
    counts = {t[0]: sum(1 for p in pages if p["cat"] == t[0]) for t in TOPICS}
    shown = [t for t in TOPICS if counts[t[0]] >= MIN_PAGES]

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(assets, out / "assets")
    for f in assets.iterdir():
        if f.is_file():
            ASSET_V[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()[:10]
    foot = footer_html(counts)

    # pages
    for p in pages:
        t = TOPIC[p["cat"]]
        crumb = (f'<a href="/">Home</a><span aria-hidden="true">/</span><a href="/{p["cat"]}/">{e(t["name"])}</a>'
                 f'<span aria-hidden="true">/</span><b>{e(p["title"])}</b>')
        dest = out / p["cat"] / f'{p["slug"]}.html'
        dest.parent.mkdir(parents=True, exist_ok=True)
        date = None if has_date_slot(p["raw"]) else p["date"]
        dest.write_text(inject(p["raw"], header_html(counts, "ss-q-head", crumb, NOTES.get(p["cat"]), date), foot, p), encoding="utf-8")

    # topic pages
    for t in shown:
        slug = t[0]
        mine = [p for p in pages if p["cat"] == slug]
        note = NOTES.get(slug)
        crumb = f'<a href="/">Home</a><span aria-hidden="true">/</span><b>{e(t[1])}</b>'
        main_html = (f'<div class="g-{t[2]}"><p><span class="ss-tag g-{t[2]}">{e(GROUP_NAME[t[2]])}</span></p>'
                     f'<h1 class="ss-page-h1">{e(t[1])}</h1><p class="ss-page-sub">{e(t[3])}</p>'
                     + (f'<p class="ss-callout">{e(note)}</p>' if note else "")
                     + f'</div><h2 class="ss-h2">{len(mine)} explainer{"s" if len(mine) != 1 else ""}</h2>'
                     f'<div class="ss-grid">{"".join(card(p) for p in mine)}</div>')
        (out / slug).mkdir(exist_ok=True)
        (out / slug / "index.html").write_text(
            shell_doc(f"{t[1]} · {SITE_NAME}", t[3], "ss-topic-page", header_html(counts, "ss-q-head", crumb, note), main_html, foot),
            encoding="utf-8")

    # home
    examples = []
    for p in pages:
        examples.extend(p["examples"] or [p["title"].rstrip("?")])
    examples = examples[:4]
    try_html = ('<div class="ss-try"><span>Try:</span>' +
                "".join(f'<a href="/search/?q={e(urllib.parse.quote_plus(q))}">{e(q)}</a>' for q in examples) + "</div>") if examples else ""
    chips = "".join(f'<a class="ss-chip g-{t[2]}" href="/{t[0]}/">{e(t[1])} <b>{counts[t[0]]}</b></a>' for t in shown)
    groups_html = ""
    for g, gname in GROUPS:
        ts = [t for t in shown if t[2] == g]
        if ts:
            groups_html += (f'<p class="ss-group-h">{e(gname)}</p><div class="ss-grid">' +
                            "".join(f'<a class="ss-card ss-topic g-{g}" href="/{t[0]}/"><h3>{e(t[1])}</h3><p>{e(t[3])}</p>'
                                    f'<span class="ss-meta">{counts[t[0]]} explainer{"s" if counts[t[0]] != 1 else ""}</span></a>' for t in ts) +
                            "</div>")
    home_main = (f'<section class="ss-hero"><h1>{e(TAGLINE)}</h1>'
                 f'<p class="ss-lead">Search any topic, or browse the shelves. Every page is an illustrated explainer you can read in minutes.</p>'
                 f'{search_form("ss-q-hero")}{try_html}</section>'
                 f'<h2 class="ss-h2">Topics</h2><div class="ss-chips">{chips}</div>'
                 f'<h2 class="ss-h2">Latest explainers</h2><div class="ss-grid">{"".join(card(p) for p in pages[:9])}</div>'
                 f'<h2 class="ss-h2">Browse by shelf</h2><div class="ss-groups">{groups_html}</div>')
    (out / "index.html").write_text(
        shell_doc(f"{SITE_NAME} · {TAGLINE}", TAGLINE, "ss-home", header_html(counts, "ss-q-head"), home_main, foot), encoding="utf-8")

    # search page
    (out / "search").mkdir(exist_ok=True)
    sp_main = (f'<h1 class="ss-page-h1">Search</h1><p class="ss-page-sub">One search across every topic. It matches meaning as well as exact words.</p>'
               f'<div style="margin-top:18px;max-width:760px">{search_form("ss-q-main")}</div>'
               f'<div id="ss-filter" class="ss-chips" style="margin-top:14px"></div>'
               f'<div class="ss-bar2"><p id="ss-count" class="ss-count" aria-live="polite"></p>'
               f'<div id="ss-sort" class="ss-sort" role="group" aria-label="Sort results" hidden>Sort:'
               f'<button type="button" data-sort="best" aria-pressed="true">Best match</button>'
               f'<button type="button" data-sort="new" aria-pressed="false">Newest</button></div></div>'
               f'<div id="ss-results" class="ss-results" role="list"></div>')
    (out / "search" / "index.html").write_text(
        shell_doc(f"Search · {SITE_NAME}", "Search every topic", "ss-searchpage", header_html(counts, "ss-q-head"), sp_main, foot),
        encoding="utf-8")

    # search index
    index = {"site": SITE_NAME, "built": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
             "categories": [{"slug": t[0], "name": t[1], "group": t[2]} for t in TOPICS],
             "pages": [{k: p[k] for k in ("id", "title", "url", "cat", "summary", "tags", "date", "added", "minutes")} for p in pages],
             "chunks": chunks}
    (out / "search-index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    print(f"built {len(pages)} pages, {len(chunks)} search sections, {len(shown)} topics -> {out}")


if __name__ == "__main__":
    main()
