#!/usr/bin/env python3
"""Build salahed.com into ./dist (or the directory given as the first argument).

Standard library only, so the site still builds in five years without a lockfile.

Content lives in ./content:
  site.json           identity, work index, principles, background, contact
  work/<slug>.html    case studies (JSON front matter between --- lines, then HTML)
  now.html            the /now page

In any text, [[n: ...]] becomes a numbered margin note (a tap-to-open note on
small screens). Claims about the projects get one.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import html
import json
import fnmatch
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
ASSETS = ROOT / "assets"
STATIC = ROOT / "static"
# Exactly what the build publishes from assets/ and static/. Anything else that lands in those
# folders (notes, drafts, keys, editor files, subfolders) stays behind, and a symbolic link
# anywhere in them stops the build. A new kind of public file is added here on purpose.
PUBLISH_FONTS = ("*.woff2", "LICENSES.txt")
PUBLISH_STATIC = ("favicon.svg", "apple-touch-icon.png", "og.png")
MARKER = ".salahed-dist"            # only directories carrying this are ever deleted

# body runs to the first "]]" that is not followed by another "]", so "[[n: see [1]]]" works
NOTE_RE = re.compile(r"\[\[n:\s*(.+?)\]\](?!\])", re.S)
TAG_RE = re.compile(r"<[^>]+>")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
UTC = _dt.timezone.utc
SECURITY_TXT_DAYS = 180             # security.txt Expires is this far after each build


# --------------------------------------------------------------------------- utils

def esc(s: str) -> str:
    return html.escape(s, quote=True)


def plain(s: str) -> str:
    """Markup and notes stripped: for <title>, meta and JSON-LD."""
    s = NOTE_RE.sub("", s).replace("<br>", " ")
    return re.sub(r"\s+", " ", html.unescape(TAG_RE.sub("", s))).strip()


class Notes:
    """Numbers margin notes across one page."""

    def __init__(self) -> None:
        self.n = 0

    def __call__(self, text: str) -> str:
        def repl(m: re.Match) -> str:
            self.n += 1
            i = self.n
            return (
                f'<span class="sn">'
                f'<input type="checkbox" id="sn-{i}" class="sn-toggle" aria-controls="sn-b{i}">'
                f'<label for="sn-{i}" class="sn-ref" aria-label="Note {i}">{i}</label>'
                f'<span class="sn-body" id="sn-b{i}" role="note"><span class="sn-n" aria-hidden="true">{i}</span>{m.group(1).strip()}</span>'
                f"</span>"
            )

        return NOTE_RE.sub(repl, text)


def regular(path: Path) -> Path:
    """`path` itself, if it is a plain file and not a symbolic link (or inside a linked folder)."""
    for p in (path, *path.parents):
        if p == ROOT or p == p.parent:
            break
        if p.is_symlink():
            raise SystemExit(f"refusing to publish {path}: {p} is a symbolic link")
    if not path.is_file():
        raise SystemExit(f"refusing to publish {path}: not a regular file")
    return path


def pick(folder: Path, patterns: tuple[str, ...]) -> list[Path]:
    """The files directly in `folder` whose names match `patterns`. Refuses any symbolic link
    in the folder, so nothing from outside the site can be published by linking it in."""
    if folder.is_symlink():
        raise SystemExit(f"refusing to publish from {folder}: it is a symbolic link")
    found = []
    for p in sorted(folder.iterdir()):
        if p.is_symlink():
            raise SystemExit(f"refusing to publish from {folder}: {p.name} is a symbolic link")
        if any(fnmatch.fnmatchcase(p.name, pat) for pat in patterns):
            found.append(regular(p))
    return found


def read_page(path: Path) -> tuple[dict, str]:
    raw = regular(path).read_text(encoding="utf-8-sig")
    m = re.match(r"---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)(.*)", raw, re.S)
    if not m:
        raise SystemExit(f"{path}: missing front matter")
    return json.loads(m.group(1)), m.group(2)


def fingerprint(src: Path, out_dir: Path, rel_dir: str) -> str:
    data = regular(src).read_bytes()
    name = f"{src.stem}.{hashlib.sha256(data).hexdigest()[:10]}{src.suffix}"
    (out_dir / rel_dir).mkdir(parents=True, exist_ok=True)
    (out_dir / rel_dir / name).write_bytes(data)
    return f"/{rel_dir}/{name}"


def content_date(value, where: str) -> str:
    """An explicit, hand-maintained "updated" date (YYYY-MM-DD).

    Dates come from the content itself, never from git or the build clock, so a
    rebuild or a shallow CI checkout can't make unchanged pages look freshly edited.
    """
    try:
        d = _dt.date.fromisoformat(str(value or ""))
    except ValueError:
        raise SystemExit(f'{where}: needs "updated": "YYYY-MM-DD" (the date you last changed it)') from None
    if d > _dt.datetime.now(UTC).date() + _dt.timedelta(days=1):
        raise SystemExit(f"{where}: updated date {d} is in the future")
    return d.isoformat()


def contact_confirmed(cfg) -> bool:
    """True only for an email address that has been proven to deliver."""
    c = cfg["contact"]
    return bool(c.get("email")) and c.get("email_confirmed") is True


def contact_links(cfg) -> list[dict]:
    """Public profile links (LinkedIn, GitHub...). Only https URLs count as a contact route."""
    return [l for l in cfg["contact"].get("links", []) if str(l.get("url", "")).startswith("https://")]


def primary_link(cfg) -> dict | None:
    links = contact_links(cfg)
    want = cfg["contact"].get("primary")
    return next((l for l in links if l["label"] == want), links[0] if links else None)


def kb(n: int) -> str:
    return f"{max(1, round(n / 1024))} KB"


def safe_out(out: Path) -> Path:
    out = out.resolve()
    if out == Path(out.anchor) or out == ROOT or out in ROOT.parents or out == Path.home():
        raise SystemExit(f"refusing to build into {out}")
    if out.exists():
        if any(out.iterdir()) and not (out / MARKER).exists():
            raise SystemExit(f"{out} is not empty and was not made by this build; refusing to delete it")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).write_text("", encoding="utf-8", newline="\n")
    return out


# --------------------------------------------------------------------------- pieces

MARK = (
    '<svg class="mark" viewBox="0 0 24 40" aria-hidden="true" focusable="false">'
    '<rect x="4" y="0" width="16" height="4"/>'
    '<rect x="0" y="4" width="4" height="14"/>'
    '<rect class="mark-g" x="4" y="18" width="16" height="4"/>'
    '<rect x="20" y="22" width="4" height="14"/>'
    '<rect x="4" y="36" width="16" height="4"/>'
    "</svg>"
)

NAV = [("Frames", "/frames/"), ("Work", "/#work"), ("Notebook", "/log/"), ("Now", "/now/"), ("Contact", "/#contact")]
CSP = ("default-src 'self'; script-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; "
       "connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")


def head(cfg, *, title, description, path, css, og_type="website", jsonld=None, index=True):
    site = cfg["site"]
    base = site["url"].rstrip("/")
    url = base + path
    ld = ""
    if jsonld:
        ld = '<script type="application/ld+json">' + json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/") + "</script>\n"
    canon = (f'<link rel="canonical" href="{esc(url)}">\n<meta property="og:url" content="{esc(url)}">\n'
             if index else '<meta name="robots" content="noindex">\n')
    alt = f"{site['name']}: software that has to be right."
    return f"""<!doctype html>
<html lang="{esc(site['locale'])}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
{canon}<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#f2efe6" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#13130f" media="(prefers-color-scheme: dark)">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="{esc(site['name'])}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:image" content="{esc(base)}/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(alt)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image:alt" content="{esc(alt)}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
<link rel="alternate" type="application/atom+xml" title="salahed.com log" href="/feed.xml">
<link rel="preload" href="/assets/fonts/newsreader-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{css}">
{ld}</head>
"""


def masthead(cfg, current: str = "", section: str = "") -> str:
    items = []
    for label, href in NAV:
        cur = ' aria-current="page"' if href == current else ' aria-current="true"' if href == section else ""
        items.append(f'<li><a href="{href}"{cur}>{label}</a></li>')
    return f"""<a class="skip" href="#main">Skip to content</a>
<header class="masthead">
<div class="wrap masthead-in">
<a class="brand" href="/" aria-label="{esc(cfg['site']['name'])}, home">{MARK}<span class="brand-word">{esc(cfg['site'].get('wordmark') or cfg['site']['name'].lower())}</span></a>
<nav aria-label="Primary"><ul>{''.join(items)}</ul></nav>
</div>
</header>
"""


def footer(cfg) -> str:
    col = cfg["colophon"]
    year = _dt.datetime.now(UTC).year
    links = contact_links(cfg)
    soc = "".join(f'<li><a href="{esc(l["url"])}" rel="me">{esc(l["label"])} <span aria-hidden="true">↗</span></a></li>' for l in links)
    return f"""<footer class="colophon">
<div class="wrap colophon-in">
<div class="col-brand">{MARK}<p class="col-name">{esc(cfg['site']['name'])}</p><p>{esc(col['tagline'])}</p></div>
<nav class="col-nav" aria-label="Footer"><ul role="list">
<li><a href="/frames/">Frames</a></li><li><a href="/#work">Software</a></li><li><a href="/log/">Notebook</a></li><li><a href="/now/">Now</a></li><li><a href="/#contact">Contact</a></li>
</ul></nav>
<ul class="col-links" role="list">{soc}</ul>
<p class="col-fine">© {year} {esc(cfg['site']['name'])} · <a href="/credits/">Credits</a></p>
</div>
</footer>
"""


def shell(cfg, *, head_html, body, current="", section="", body_class=""):
    return (
        head_html
        + f'<body class="{body_class}">\n'
        + masthead(cfg, current, section)
        + f'<main id="main" tabindex="-1">\n{body}\n</main>\n'
        + footer(cfg)
        + "</body>\n</html>\n"
    )


def label(text: str, hid: str) -> str:
    """Section label: sits in the left rail on wide screens, above the content on small ones."""
    return f'<h2 class="rail" id="{hid}">{esc(text)}</h2>'


# --------------------------------------------------------------------------- pages

def page_home(cfg, css):
    notes = Notes()
    h = cfg["hero"]
    site = cfg["site"]
    email = cfg["contact"]["email"]

    hero = f"""<section class="band hero" aria-labelledby="hero-h">
<div class="wrap grid">
<div class="main">
<p class="who"><strong>{esc(h['who'])}</strong><span>{esc(h['role'])}</span></p>
<h1 id="hero-h">{h['headline']}</h1>
<p class="lede">{notes(h['lede'])}</p>
<p class="actions"><a class="btn" href="#contact">Get in touch</a><a class="link-arrow" href="#work">See the work <span aria-hidden="true">↓</span></a></p>
<p class="reading-note">{notes(h['reading_note'])}</p>
</div>
</div>
</section>"""

    rows = []
    for item in cfg["index"]:
        name = esc(item["name"])
        rows.append(f"""<li class="row has-link">
<span class="row-no">{esc(item['no'])}</span>
<h3 class="row-name"><a href="/work/{item['slug']}/" class="row-link">{name}<span class="arrow" aria-hidden="true">→</span></a></h3>
<span class="row-domain">{esc(item['domain'])}</span>
<p class="row-sum">{notes(item['summary'])}</p>
<span class="row-state">{esc(item['state'])}</span>
</li>""")
    also = ""
    work = f"""<section class="band" aria-labelledby="work-h" id="work">
<div class="wrap grid">
{label('Software', 'work-h')}
<div class="main wide">
<div class="ledger-head" aria-hidden="true"><span>No.</span><span>Project</span><span>What it is</span><span>State</span></div>
<ol class="ledger" role="list">
{''.join(rows)}
</ol>
{also}
</div>
</div>
</section>"""

    pr = "".join(
        f'<li><h3>{esc(p["title"])}</h3><p>{notes(p["body"])}</p></li>' for p in cfg["principles"]
    )
    method = f"""<section class="band" aria-labelledby="method-h" id="method">
<div class="wrap grid">
{label('How I work', 'method-h')}
<div class="main">
<ol class="principles" role="list">{pr}</ol>
</div>
</div>
</section>"""

    bg = cfg["background"]
    langs = ""
    if bg.get("languages"):
        langs = ('<dl class="langs">' + "".join(
            f'<div><dt>{esc(l["name"])}</dt><dd>{esc(l["level"])}</dd></div>' for l in bg["languages"]) + "</dl>")
    background = f"""<section class="band" aria-labelledby="bg-h" id="background">
<div class="wrap grid">
{label('The person', 'bg-h')}
<div class="main">
<p class="statement">{notes(bg['intro'])}</p>
{langs}
</div>
</div>
</section>"""

    photos = photo_items()
    frames = ""
    if photos:
        feat = [ph for ph in photos if ph.get("featured")] or photos[:6]
        figs = "".join(photo_fig(ph) for ph in feat)
        frames = f"""<section class="band" aria-labelledby="frames-h" id="frames">
<div class="wrap grid">
{label('Frames', 'frames-h')}
<div class="main wide"><div class="frames">{figs}</div>
<p><a class="link-arrow" href="/frames/">All {len(photos)} images <span aria-hidden="true">→</span></a></p></div>
</div>
</section>"""

    fl = cfg.get("films")
    films = ""
    if fl:
        rows = "".join(
            f'<li><span class="row-no">{esc(f["year"])}</span><div><h3>{esc(f["title"])}</h3>'
            f'<p class="film-meta">{esc(f["role"])} · {esc(f["state"])}</p><p>{esc(f["body"])}'
            f'{(" <a href=" + chr(34) + esc(f["url"]) + chr(34) + ">" + esc(f["link"]) + " ↗</a>") if f.get("url") else ""}</p></div></li>'
            for f in fl["items"])
        films = f"""<section class="band" aria-labelledby="films-h" id="films">
<div class="wrap grid">
{label('Film', 'films-h')}
<div class="main">
<p class="statement">{notes(fl['intro'])}</p>
<ol class="films" role="list">{rows}</ol>
</div>
</div>
</section>"""

    ents = log_entries()[:3]
    journal = f"""<section class="band" aria-labelledby="nb-h" id="notebook">
<div class="wrap grid">
{label('Notebook', 'nb-h')}
<div class="main">
<ol class="nb" role="list">{''.join(f'<li><time datetime="{e["date"]}">{e["date"]}</time><div><h3>{esc(e["title"])}</h3><p>{e["body"]}</p></div></li>' for e in ents)}</ol>
<p><a class="link-arrow" href="/log/">All notes <span aria-hidden="true">→</span></a></p>
</div>
</div>
</section>"""

    eng = cfg["engage"]
    links = contact_links(cfg)
    prim = primary_link(cfg)
    if contact_confirmed(cfg):
        big = f'<p class="email-big"><a href="mailto:{esc(email)}">{esc(email)}</a></p>'
        lines = "".join(
            f"""<li><a href="mailto:{esc(email)}?subject={esc(it['subject'])}%20(via%20{esc(site['domain'])})">
<span class="ask-k">{esc(it['label'])}</span><span class="ask-b">{esc(it['body'])}</span><span class="arrow" aria-hidden="true">→</span></a></li>"""
            for it in eng["intents"])
    else:
        # no proven mailbox yet: the primary public profile is the route, and nothing pretends otherwise
        big = (f'<p class="email-big"><a href="{esc(prim["url"])}" rel="me">{esc(prim.get("note") or prim["label"])} '
               f'on {esc(prim["label"])}<span class="arrow" aria-hidden="true"> ↗</span></a></p>') if prim else ""
        lines = "".join(
            f"""<li><div class="ask"><span class="ask-k">{esc(it['label'])}</span><span class="ask-b">{esc(it['body'])}</span></div></li>"""
            for it in eng["intents"])
    others = [l for l in links if l is not prim or contact_confirmed(cfg)]
    elsewhere = ""
    if others:
        elsewhere = '<ul class="elsewhere" role="list">' + "".join(
            f'<li><a href="{esc(l["url"])}" rel="me"><span class="ask-k">{esc(l["label"])}</span>'
            f'<span>{esc(l.get("note", ""))}</span><span class="arrow" aria-hidden="true">↗</span></a></li>'
            for l in others) + "</ul>"
    contact = f"""<section class="band contact" aria-labelledby="contact-h" id="contact">
<div class="wrap grid">
{label('Contact', 'contact-h')}
<div class="main wide">
{big}
<p class="intro">{notes(eng['intro'])}</p>
<ul class="asks" role="list">{lines}</ul>
{elsewhere}
</div>
</div>
</section>"""

    person = cfg["person"]
    same = [l["url"] for l in links] + person.get("same_as", [])
    jsonld = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebSite", "@id": site["url"] + "/#site", "url": site["url"] + "/", "name": site["name"],
             "description": site["description"], "inLanguage": site["locale"]},
            {"@type": "Person", "@id": site["url"] + "/#person", "name": person["name"], "url": site["url"] + "/",
             "description": site["description"],
             **({"jobTitle": person["job_title"]} if person.get("job_title") else {}),
             **({"email": "mailto:" + email} if contact_confirmed(cfg) else {}),
             **({"address": {"@type": "PostalAddress", "addressLocality": person["locality"],
                             "addressCountry": person.get("country", "")}} if person.get("locality") else {}),
             **({"knowsLanguage": person["languages"]} if person.get("languages") else {}),
             "knowsAbout": ["Software engineering", "Python", "AI evaluation", "Automation", "Logistics software"],
             **({"sameAs": same} if same else {})},
        ],
    }
    return shell(
        cfg,
        head_html=head(cfg, title=site["title"], description=site["description"], path="/", css=css, jsonld=jsonld),
        body=hero + frames + films + work + method + journal + background + contact, body_class="home",
    )


def page_article(cfg, css, *, meta, content, path, modified, next_link=None, current="", section=""):
    notes = Notes()
    site = cfg["site"]
    facts = ""
    if meta.get("facts"):
        facts = '<dl class="facts">' + "".join(
            f'<div><dt>{esc(k)}</dt><dd>{notes(esc(v))}</dd></div>' for k, v in meta["facts"]
        ) + "</dl>"
    public = ""
    if meta.get("links"):
        public = '<ul class="publinks" role="list">' + "".join(
            f'<li><a href="{esc(u)}"><span>{esc(t)}</span><span class="arrow" aria-hidden="true">↗</span></a></li>'
            for t, u in meta["links"]) + "</ul>"
    updated = ""
    if meta.get("updated"):
        d = meta["updated"]
        updated = f'<p class="updated">Last updated <time datetime="{esc(d)}">{esc(d)}</time></p>'
    sections = notes(content).replace("<section>", '<section class="art-sec">')
    nxt = ""
    if next_link:
        nxt = (f'<nav class="next wrap" aria-label="Next case study"><a href="{next_link[0]}">'
               f'<span class="next-k">Next case study</span><span class="next-name">{esc(next_link[1])} '
               f'<span aria-hidden="true">→</span></span></a></nav>')
    title = f"{plain(meta['title'])}: {plain(meta['headline'])} · {site['name']}"
    desc = plain(meta["description"])
    jsonld = {
        "@context": "https://schema.org", "@type": "Article", "headline": plain(meta["headline"]),
        "description": desc, "url": site["url"] + path, "image": site["url"] + "/og.png",
        "dateModified": meta.get("updated") or modified,
        "author": {"@id": site["url"] + "/#person", "@type": "Person", "name": cfg["person"]["name"],
                   "url": site["url"] + "/"},
    }
    body = f"""<article class="article">
<header class="band art-head">
<div class="wrap grid">
<div class="main">
<p class="kicker">{esc(meta['kicker'])}</p>
<h1>{meta['headline']}</h1>
<p class="lede">{notes(meta['description'])}</p>
{facts}{public}{updated}
</div>
</div>
</header>
<div class="wrap art-body">
{sections}
</div>
</article>
{nxt}"""
    return shell(
        cfg,
        head_html=head(cfg, title=title, description=desc, path=path, css=css, og_type="article", jsonld=jsonld),
        body=body, current=current, section=section,
    )


def page_404(cfg, css):
    body = """<section class="band hero notfound" aria-labelledby="nf-h">
<div class="wrap grid">
<div class="main">
<p class="kicker">Error 404</p>
<h1 id="nf-h">No page at <em>this address.</em></h1>
<p class="lede">The address may be mistyped, or the page has moved.</p>
<p class="actions"><a class="btn" href="/">Go to the front page</a><a class="link-arrow" href="/#work">See the work <span aria-hidden="true">→</span></a></p>
</div>
</div>
</section>"""
    h = head(cfg, title=f"Not found · {cfg['site']['name']}",
             description="The page you asked for does not exist on salahed.com.", path="/404.html", css=css, index=False)
    return shell(cfg, head_html=h, body=body)



def photo_items() -> list[dict]:
    """content/photos.json lists only photographs the owner approved. Nothing is published that is not listed."""
    f = CONTENT / "photos.json"
    if not f.exists():
        return []
    items = json.loads(regular(f).read_text(encoding="utf-8-sig")).get("photos", [])
    for ph in items:
        for k in ("file", "alt", "width", "height"):
            if not ph.get(k):
                raise SystemExit(f"content/photos.json: every photo needs {k}")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,60}\.(jpg|jpeg|webp|png)", ph["file"]):
            raise SystemExit(f"content/photos.json: unsafe file name {ph['file']!r}")
        if not (ROOT / "photos" / ph["file"]).is_file():
            raise SystemExit(f"content/photos.json lists a missing file: photos/{ph['file']}")
    return items


def photo_fig(ph: dict) -> str:
    cap = f'<figcaption><span>{esc(ph["title"])}</span> {esc(ph["caption"])}</figcaption>' if ph.get("caption") else ""
    return (f'<figure class="frame"><img src="/photos/{esc(ph["file"])}" alt="{esc(ph["alt"])}" loading="lazy" '
            f'width="{int(ph["width"])}" height="{int(ph["height"])}">{cap}</figure>')


def frames_content(photos: list[dict]) -> str:
    out = ""
    for key, title, blurb in (
            ("compositions", "Compositions", "Digital compositions in Photoshop: surreal, conceptual, built frame by frame."),
            ("polaroids", "Polaroids", "An ongoing vintage Polaroid series, shot on location in Morocco and Poland since 2020.")):
        items = [p for p in photos if p.get("series") == key]
        if items:
            out += f'<section><h2>{title}</h2><p>{blurb}</p><div class="frames wall">{"".join(photo_fig(p) for p in items)}</div></section>'
    return out


def log_entries() -> list[dict]:
    """content/log.json: dated, hand-written entries about the site and what ships on it."""
    entries = json.loads(regular(CONTENT / "log.json").read_text(encoding="utf-8-sig"))["entries"]
    for e in entries:
        content_date(e.get("date"), "content/log.json entry")
        if not (e.get("title") and e.get("body")):
            raise SystemExit("content/log.json: every entry needs a title and a body")
    return sorted(entries, key=lambda e: e["date"], reverse=True)


def log_content(entries: list[dict]) -> str:
    return "".join(
        f'<section><h2>{esc(e["title"])}</h2><p class="updated"><time datetime="{e["date"]}">{e["date"]}</time></p>'
        f'<p>{e["body"]}</p></section>' for e in entries)


def atom_feed(cfg, entries: list[dict]) -> str:
    base = cfg["site"]["url"].rstrip("/")
    upd = entries[0]["date"] if entries else cfg["site"]["updated"]
    items = "".join(
        f'<entry><title>{esc(e["title"])}</title><id>{base}/log/#{esc(e["date"])}-{n}</id>'
        f'<link href="{base}/log/"/><updated>{e["date"]}T00:00:00Z</updated>'
        f'<summary>{esc(plain(e["body"]))}</summary></entry>' for n, e in enumerate(entries))
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">'
            f'<title>{esc(cfg["site"]["name"])}: log</title><id>{base}/feed.xml</id>'
            f'<link rel="self" href="{base}/feed.xml"/><link href="{base}/log/"/>'
            f'<updated>{upd}T00:00:00Z</updated><author><name>{esc(cfg["person"]["name"])}</name></author>{items}</feed>\n')

# --------------------------------------------------------------------------- build

def build(out: Path, *, release: bool = False, cfg: dict | None = None) -> dict:
    """Build the site into `out`. release=True is what the publish workflow runs:
    it refuses to produce a site whose only contact route hasn't been confirmed."""
    cfg = cfg or json.loads(regular(CONTENT / "site.json").read_text(encoding="utf-8-sig"))
    site = cfg["site"]
    if release and not (contact_confirmed(cfg) or contact_links(cfg)):
        raise SystemExit(
            "release build refused: the site has no verified contact route. Add an https profile link to "
            "contact.links, or set contact.email and, after a test message to it has arrived, "
            "contact.email_confirmed (see HOSTING.md).")
    if cfg["contact"].get("email_confirmed") and not cfg["contact"].get("email"):
        raise SystemExit("contact.email_confirmed is true but contact.email is empty")
    out = safe_out(out)

    slugs = [i["slug"] for i in cfg["index"]]
    for s in slugs:
        if not SLUG_RE.fullmatch(s or ""):
            raise SystemExit(f"invalid slug {s!r}: use lowercase letters, digits and hyphens")
    if len(set(slugs)) != len(slugs):
        raise SystemExit("duplicate slug in index")

    (out / "assets" / "fonts").mkdir(parents=True)
    for f in pick(ASSETS / "fonts", PUBLISH_FONTS):
        shutil.copyfile(f, out / "assets" / "fonts" / f.name, follow_symlinks=False)
    css = fingerprint(ASSETS / "css" / "site.css", out, "assets/css")
    static = pick(STATIC, PUBLISH_STATIC)
    missing = set(PUBLISH_STATIC) - {f.name for f in static}
    if missing:
        raise SystemExit(f"missing static files: {', '.join(sorted(missing))}")
    for f in static:
        shutil.copyfile(f, out / f.name, follow_symlinks=False)

    ph = photo_items()
    if ph:
        (out / "photos").mkdir()
        for item in ph:
            shutil.copyfile(regular(ROOT / "photos" / item["file"]), out / "photos" / item["file"], follow_symlinks=False)

    pages: dict[str, tuple[str, str]] = {}   # path -> (html, lastmod)
    pages["/"] = (page_home(cfg, css), content_date(site.get("updated"), "content/site.json site"))

    work = cfg["index"]
    for n, item in enumerate(work):
        src = CONTENT / "work" / f"{item['slug']}.html"
        meta, content = read_page(src)
        nxt = work[(n + 1) % len(work)] if len(work) > 1 else None
        p = f"/work/{item['slug']}/"
        mod = content_date(meta.get("updated"), f"content/work/{item['slug']}.html")
        pages[p] = (page_article(cfg, css, meta=meta, content=content, path=p, modified=mod,
                                 next_link=(f"/work/{nxt['slug']}/", nxt["name"]) if nxt else None,
                                 section="/#work"), mod)
    meta, content = read_page(CONTENT / "now.html")
    mod = content_date(meta.get("updated"), "content/now.html")
    pages["/now/"] = (page_article(cfg, css, meta=meta, content=content, path="/now/",
                                   modified=mod, current="/now/"), mod)
    entries = log_entries()
    cmeta, ccontent = read_page(CONTENT / "credits.html")
    cmod = content_date(cmeta.get("updated"), "content/credits.html")
    pages["/credits/"] = (page_article(cfg, css, meta=cmeta, content=ccontent, path="/credits/", modified=cmod), cmod)
    lmeta = {"title": "Notebook", "kicker": "Notebook",
             "headline": "Notes from <em>the bench.</em>",
             "description": "Dated notes on what I am making and learning. Written by hand; every entry is something that happened. Also available as a feed.",
             "updated": entries[0]["date"]}
    pages["/log/"] = (page_article(cfg, css, meta=lmeta, content=log_content(entries), path="/log/",
                                   modified=entries[0]["date"], current="/log/"), entries[0]["date"])
    phs = photo_items()
    if phs:
        fm = {"title": "Frames", "kicker": "Frames · images by Salah Eddine Saadouni",
              "headline": "Things I have <em>seen and made.</em>",
              "description": "Photographic compositions and a Polaroid series by Salah Eddine Saadouni, made in Morocco and Poland. All images are his own.",
              "updated": site["updated"]}
        pages["/frames/"] = (page_article(cfg, css, meta=fm, content=frames_content(phs), path="/frames/", modified=site["updated"], current="/frames/"), site["updated"])
    pages["/404.html"] = (page_404(cfg, css), "")

    # page weight, measured on the final document: HTML + CSS + the fonts this page uses
    css_b = (out / css.lstrip("/")).stat().st_size
    fonts = {f.name: f.stat().st_size for f in (out / "assets" / "fonts").glob("*.woff2")}
    report = {}
    for path, (doc, _) in pages.items():
        final = doc
        own = len(final.encode("utf-8")) + css_b
        report[path] = own
        target = out / ("404.html" if path == "/404.html" else "index.html" if path == "/" else path.strip("/") + "/index.html")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(final, encoding="utf-8", newline="\n")

    base = site["url"].rstrip("/")
    urls = "".join(
        f"<url><loc>{base}{p}</loc><lastmod>{mod}</lastmod></url>" for p, (_, mod) in pages.items() if p != "/404.html"
    )
    (out / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n',
        encoding="utf-8", newline="\n")
    (out / "feed.xml").write_text(atom_feed(cfg, entries), encoding="utf-8", newline="\n")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n", encoding="utf-8", newline="\n")
    (out / "CNAME").write_text(site["domain"] + "\n", encoding="utf-8", newline="\n")
    (out / ".nojekyll").write_text("", encoding="utf-8", newline="\n")
    if contact_confirmed(cfg):
        # only point security reports at an address that is known to deliver
        expires = (_dt.datetime.now(UTC) + _dt.timedelta(days=SECURITY_TXT_DAYS)).strftime("%Y-%m-%dT00:00:00Z")
        (out / ".well-known").mkdir(exist_ok=True)
        (out / ".well-known" / "security.txt").write_text(
            f"Contact: mailto:{cfg['contact']['email']}\nExpires: {expires}\nPreferred-Languages: en\n"
            f"Canonical: {base}/.well-known/security.txt\n", encoding="utf-8", newline="\n")
    (out / "site.webmanifest").write_text(json.dumps({
        "name": site["name"], "short_name": site.get("wordmark") or site["name"], "start_url": "/", "display": "browser",
        "background_color": "#f2efe6", "theme_color": "#f2efe6",
        "icons": [{"src": "/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
                  {"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml"}],
    }, indent=1), encoding="utf-8", newline="\n")
    return report


def main() -> None:
    args = sys.argv[1:]
    release = "--release" in args
    args = [a for a in args if a != "--release"]
    out = Path(args[0]) if args else ROOT / "dist"
    report = build(out, release=release)
    for p, b in report.items():
        print(f"{p:24} {kb(b):>7}")
    print(f"built -> {out.resolve()}")


if __name__ == "__main__":
    main()
