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


EXHIBIT_RE = re.compile(r"\[\[exhibit:\s*([a-z0-9-]+)\s*\]\]")
EXHIBIT_WIDTHS = (720, 1080, 1440)   # every exhibit is a 16:10 screen, 1440x900, with 1080 and 720 px copies
EXHIBIT_SIZES = "(min-width: 70rem) 58rem, calc(100vw - 2.5rem)"   # matches the frame width inside .wrap


class Exhibits:
    """Real product screens from content/exhibits.json. Only the ones a page uses are published."""

    def __init__(self, data: dict) -> None:
        self.data, self.used = data, set()
        for name, e in data.items():
            if not SLUG_RE.fullmatch(name):
                raise SystemExit(f"content/exhibits.json: bad exhibit name {name!r}")
            if not all(e.get(k) for k in ("alt", "caption", "source")) or not e["source"].startswith("https://"):
                raise SystemExit(f"content/exhibits.json: {name} needs alt, caption and an https source")
            for w in EXHIBIT_WIDTHS:
                regular(STATIC / "work" / f"{name}-{w}.webp")

    def html(self, name: str, *, plate: str = "", eager: bool = False) -> str:
        if name not in self.data:
            raise SystemExit(f"unknown exhibit {name!r}: add it to content/exhibits.json")
        self.used.add(name)
        e = self.data[name]
        srcset = ", ".join(f"/img/work/{name}-{w}.webp {w}w" for w in EXHIBIT_WIDTHS)
        load = 'fetchpriority="high"' if eager else 'loading="lazy"'
        tag = f'<span class="ex-plate">{esc(plate)}</span>' if plate else ""
        return (f'<figure class="exhibit"><div class="ex-frame"><img src="/img/work/{name}-1440.webp" srcset="{srcset}" '
                f'sizes="{EXHIBIT_SIZES}" width="1440" height="900" alt="{esc(e["alt"])}" {load} decoding="async"></div>'
                f'<figcaption class="ex-cap">{tag}<span>{esc(e["caption"])}</span> '
                f'<a href="{esc(e["source"])}">Source</a></figcaption></figure>')

    def inline(self, text: str) -> str:
        return EXHIBIT_RE.sub(lambda m: self.html(m.group(1)), text)

    def publish(self, out: Path) -> None:
        (out / "img" / "work").mkdir(parents=True, exist_ok=True)
        for name in sorted(self.used):
            for w in EXHIBIT_WIDTHS:
                f = regular(STATIC / "work" / f"{name}-{w}.webp")
                shutil.copyfile(f, out / "img" / "work" / f.name, follow_symlinks=False)


def load_exhibits() -> Exhibits:
    return Exhibits(json.loads(regular(CONTENT / "exhibits.json").read_text(encoding="utf-8-sig"))["exhibits"])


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

NAV = [("Work", "/#work"), ("Log", "/log/"), ("Now", "/now/"), ("Contact", "/#contact")]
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
    link_html = "".join(f'<li><a href="{esc(l["url"])}" rel="me">{esc(l["label"])}</a></li>' for l in links)
    return f"""<footer class="colophon">
<div class="wrap colophon-in">
<div class="col-brand">{MARK}<p>© {year} {esc(cfg['site']['name'])}</p></div>
<div class="col-text">
<p>{col['made_with']}</p>
<p>{col['type']}</p>
<p class="weight">%%WEIGHT%%</p>
</div>
<ul class="col-links">
<li><a href="/now/">Now</a></li>
<li><a href="/log/">Log</a></li>
<li><a href="/feed.xml">Feed</a></li>
<li><a href="/#contact">Contact</a></li>
{link_html}
</ul>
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

def page_home(cfg, css, ex: Exhibits, latest: list[dict]):
    notes = Notes()
    h = cfg["hero"]
    site = cfg["site"]
    email = cfg["contact"]["email"]

    facts = "".join(f"<li>{esc(f)}</li>" for f in h.get("facts", []))
    hero = f"""<section class="band hero" aria-labelledby="hero-h">
<div class="wrap grid">
<div class="main wide">
<p class="who"><strong>{esc(h['who'])}</strong><span>{esc(h['role'])}</span></p>
<h1 id="hero-h">{h['headline']}</h1>
<p class="lede">{notes(h['lede'])}</p>
<p class="actions"><a class="btn" href="#work">See the work <span aria-hidden="true">↓</span></a><a class="link-arrow" href="#contact">Get in touch</a></p>
{f'<ul class="hero-facts" role="list">{facts}</ul>' if facts else ''}
</div>
</div>
</section>"""

    plates = []
    for item in cfg["index"]:
        name = esc(item["name"])
        if item.get("exhibit"):
            media = ex.html(item["exhibit"], plate=f"Plate {item['no']}")
        else:
            media = (f'<div class="ex-private"><p class="ex-private-k">No public screens</p>'
                     f'<p>{notes(item.get("private_note", "Private software."))}</p>'
                     + ('<ol class="ex-steps" role="list">' + "".join(f"<li>{esc(x)}</li>" for x in item["private_steps"]) + "</ol>"
                        if item.get("private_steps") else "") + '</div>')
        live = ""
        if item.get("live"):
            live = f'<a class="plate-live" href="{esc(item["live"][1])}">{esc(item["live"][0])} <span aria-hidden="true">↗</span></a>'
        plates.append(f"""<li class="plate">
<div class="plate-text">
<p class="plate-k"><span class="plate-no">{esc(item['no'])}</span>{esc(item['domain'])}</p>
<h3 class="plate-name"><a href="/work/{item['slug']}/">{name}</a></h3>
<p class="plate-sum">{notes(item['summary'])}</p>
<p class="plate-state">{esc(item['state'])}</p>
<p class="plate-links"><a class="link-arrow" href="/work/{item['slug']}/">Case study <span aria-hidden="true">→</span></a>{live}</p>
</div>
<div class="plate-media">{media}</div>
</li>""")
    work = f"""<section class="band work" aria-labelledby="work-h" id="work">
<div class="wrap">
{label('Work', 'work-h')}
<ol class="plates" role="list">
{''.join(plates)}
</ol>
<p class="reading-note">{notes(h['reading_note'])}</p>
</div>
</section>"""

    log = ""
    if latest:
        items = "".join(
            f'<li><time datetime="{esc(e["date"])}">{esc(e["date"])}</time><a href="/log/#{e["slug"]}">{esc(e["title"])}</a></li>'
            for e in latest)
        log = f"""<section class="band" aria-labelledby="log-h" id="latest">
<div class="wrap grid">
{label('Latest', 'log-h')}
<div class="main wide">
<ol class="latest" role="list">{items}</ol>
<p class="latest-more"><a class="link-arrow" href="/log/">The full log <span aria-hidden="true">→</span></a> <a class="link-arrow" href="/feed.xml">Feed</a></p>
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
    roles = "".join(
        f"""<li><span class="cv-years">{esc(r['years'])}</span><div class="cv-what"><h3>{esc(r['role'])}</h3>
<p class="cv-org">{esc(r['org'])}</p>{f'<p class="cv-detail">{esc(r["detail"])}</p>' if r.get('detail') else ''}</div></li>"""
        for r in bg.get("roles", []))
    langs = ""
    if bg.get("languages"):
        langs = ('<dl class="langs">' + "".join(
            f'<div><dt>{esc(l["name"])}</dt><dd>{esc(l["level"])}</dd></div>' for l in bg["languages"]) + "</dl>")
    skills = f'<p class="skills"><span class="skills-k">Tools</span> {esc(bg["skills"])}</p>' if bg.get("skills") else ""
    background = f"""<section class="band" aria-labelledby="bg-h" id="background">
<div class="wrap grid">
{label('Background', 'bg-h')}
<div class="main">
<p class="statement">{notes(bg['intro'])}</p>
<ol class="cv" role="list">{roles}</ol>
{langs}{skills}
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
             "knowsAbout": ["Software testing", "Quality assurance", "IT service management", "Python",
                            "AI evaluation", "Automation"],
             **({"sameAs": same} if same else {})},
        ],
    }
    return shell(
        cfg,
        head_html=head(cfg, title=site["title"], description=site["description"], path="/", css=css, jsonld=jsonld),
        body=hero + work + log + method + background + contact, body_class="home",
    )


def page_article(cfg, css, *, meta, content, path, modified, next_link=None, current="", section="", ex: Exhibits | None = None):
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
    if ex:
        content = ex.inline(content)
    sections = notes(content).replace("<section>", '<section class="art-sec">')
    cover = f'<div class="wrap cover">{ex.html(meta["cover"], eager=True)}</div>' if ex and meta.get("cover") else ""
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
{cover}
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


# Old addresses that browsers or links may still hold. Each becomes a tiny page that sends the visitor on
# without JavaScript (the CSP forbids scripts) and is never indexed. "/lander" is where GoDaddy's parking
# page sent visitors before the site existed; a browser that cached that hop lands here and is sent home.
REDIRECTS = {"/lander/": "/"}


def page_redirect(cfg, to: str) -> str:
    url = cfg["site"]["url"].rstrip("/") + to
    return f"""<!doctype html>
<html lang="{esc(cfg['site']['locale'])}">
<head>
<meta charset="utf-8">
<title>{esc(cfg['site']['name'])}</title>
<meta name="description" content="This address has moved. Continue to {esc(cfg['site']['domain'])}.">
<meta name="robots" content="noindex">
<link rel="canonical" href="{esc(url)}">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta http-equiv="refresh" content="0; url={esc(to)}">
</head>
<body>
<h1>This address has moved.</h1>
<p><a href="{esc(to)}">Continue to {esc(cfg['site']['domain'])}</a></p>
</body>
</html>
"""



def log_entries() -> list[dict]:
    """content/log.json: dated, hand-written entries about the site and what ships on it."""
    entries = json.loads(regular(CONTENT / "log.json").read_text(encoding="utf-8-sig"))["entries"]
    seen = set()
    for e in entries:
        content_date(e.get("date"), "content/log.json entry")
        if not (e.get("title") and e.get("body")):
            raise SystemExit("content/log.json: every entry needs a title and a body")
        # the slug is the entry's permanent identity: the feed id and the page anchor never change
        if not SLUG_RE.fullmatch(e.get("slug") or "") or e["slug"] in seen:
            raise SystemExit(f"content/log.json: entry {e.get('title')!r} needs a unique slug (lowercase, digits, hyphens)")
        seen.add(e["slug"])
    return sorted(entries, key=lambda e: e["date"], reverse=True)


def log_content(entries: list[dict]) -> str:
    return "".join(
        f'<section id="{e["slug"]}"><h2>{esc(e["title"])}</h2><p class="updated"><time datetime="{e["date"]}">{e["date"]}</time></p>'
        f'<p>{e["body"]}</p></section>' for e in entries)


def atom_feed(cfg, entries: list[dict]) -> str:
    base = cfg["site"]["url"].rstrip("/")
    upd = entries[0]["date"] if entries else cfg["site"]["updated"]
    items = "".join(
        f'<entry><title>{esc(e["title"])}</title><id>tag:{cfg["site"]["domain"]},{e["date"]}:{e["slug"]}</id>'
        f'<link href="{base}/log/#{e["slug"]}"/><updated>{e["date"]}T00:00:00Z</updated>'
        f'<summary>{esc(plain(e["body"]))}</summary></entry>' for e in entries)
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

    ex = load_exhibits()
    entries = log_entries()
    pages: dict[str, tuple[str, str]] = {}   # path -> (html, lastmod)
    pages["/"] = (page_home(cfg, css, ex, entries[:3]), content_date(site.get("updated"), "content/site.json site"))

    work = cfg["index"]
    for n, item in enumerate(work):
        src = CONTENT / "work" / f"{item['slug']}.html"
        meta, content = read_page(src)
        nxt = work[(n + 1) % len(work)] if len(work) > 1 else None
        p = f"/work/{item['slug']}/"
        mod = content_date(meta.get("updated"), f"content/work/{item['slug']}.html")
        pages[p] = (page_article(cfg, css, meta=meta, content=content, path=p, modified=mod,
                                 next_link=(f"/work/{nxt['slug']}/", nxt["name"]) if nxt else None,
                                 section="/#work", ex=ex), mod)
    meta, content = read_page(CONTENT / "now.html")
    mod = content_date(meta.get("updated"), "content/now.html")
    pages["/now/"] = (page_article(cfg, css, meta=meta, content=content, path="/now/",
                                   modified=mod, current="/now/"), mod)
    lmeta = {"title": "Log", "kicker": "Log · what changed and why",
             "headline": "The build <em>log.</em>",
             "description": "Dated notes on what changes on salahed.com and the products behind it. Written by hand; every entry is something that happened. Also available as a feed.",
             "updated": entries[0]["date"]}
    pages["/log/"] = (page_article(cfg, css, meta=lmeta, content=log_content(entries), path="/log/",
                                   modified=entries[0]["date"], current="/log/"), entries[0]["date"])
    pages["/404.html"] = (page_404(cfg, css), "")
    ex.publish(out)

    # page weight, measured on the final document: HTML + CSS + the fonts this page uses
    css_b = (out / css.lstrip("/")).stat().st_size
    fonts = {f.name: f.stat().st_size for f in (out / "assets" / "fonts").glob("*.woff2")}
    report = {}
    for path, (doc, _) in pages.items():
        used = [n for n in fonts if "italic" not in n or "<em" in doc]
        font_b = sum(fonts[n] for n in used)
        final = doc
        for _ in range(3):  # converge: the number is part of the page it measures
            own = len(final.encode("utf-8")) + css_b
            token = (f"This page is {kb(own)} of HTML and CSS, plus {kb(font_b)} of fonts that stay cached. "
                     f"No cookies, analytics or third-party requests.")
            final = doc.replace("%%WEIGHT%%", token)
        report[path] = len(final.encode("utf-8")) + css_b
        target = out / ("404.html" if path == "/404.html" else "index.html" if path == "/" else path.strip("/") + "/index.html")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(final, encoding="utf-8", newline="\n")

    for src, to in REDIRECTS.items():   # never in the sitemap, never indexed
        target = out / src.strip("/") / "index.html"
        if target.exists():
            raise SystemExit(f"redirect {src} would overwrite a real page")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page_redirect(cfg, to), encoding="utf-8", newline="\n")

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
