"""Build-level tests for salahed.com.

They run from this repository (python -m pytest tests) and in the publish workflow. They build it into a temp directory and check the things that would quietly rot:
broken internal links, third-party requests, missing metadata, secrets in anything that
would be published, an export that copies more than it should, and the site's own rule that notes are numbered and present.
"""
import datetime
import importlib.util
import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _symlink(link, target, *a):
    try:
        link.symlink_to(target, *a)
    except OSError as exc:  # Windows without Developer Mode; CI (Linux) always runs these
        pytest.skip(f"cannot create symbolic links here: {exc}")


def _load_build():
    spec = importlib.util.spec_from_file_location("salahed_build", ROOT / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.ids, self.h1, self.tags = [], [], 0, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if tag == "h1":
            self.h1 += 1
        if "id" in a:
            self.ids.append(a["id"])
        for k in ("href", "src"):
            if a.get(k):
                self.refs.append((tag, a, a[k]))


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    out = tmp_path_factory.mktemp("salahed") / "dist"
    report = _load_build().build(out)
    return out, report


def _pages(out):
    return sorted(out.rglob("*.html"))


def test_builds_every_page(dist):
    out, report = dist
    for p in ("index.html", "work/ruqora/index.html", "work/frachtio/index.html", "work/catalogferry/index.html",
              "work/french-ai-quality-lab/index.html", "work/eddyvora/index.html", "now/index.html", "log/index.html", "feed.xml", "404.html"):
        assert (out / p).is_file(), p
    for f in ("robots.txt", "sitemap.xml", "CNAME", "og.png", "favicon.svg", "apple-touch-icon.png",
              "site.webmanifest"):
        assert (out / f).is_file(), f
    assert (out / "CNAME").read_text().strip() == "salahed.com"
    # small by design: HTML + CSS + JS per page, fonts excluded
    assert all(b < 80 * 1024 for b in report.values()), report


def test_metadata_on_every_page(dist):
    out, _ = dist
    for page in _pages(out):
        doc = page.read_text(encoding="utf-8")
        c = _Collect()
        c.feed(doc)
        assert re.search(r'<html lang="en">', doc), page
        assert re.search(r"<title>[^<]{10,}</title>", doc), page
        assert re.search(r'<meta name="description" content="[^"]{30,}">', doc), page
        if page.name == "404.html":
            assert '<meta name="robots" content="noindex">' in doc and "canonical" not in doc
        else:
            assert 'rel="canonical" href="https://salahed.com/' in doc, page
        assert "Content-Security-Policy" in doc, page
        assert c.h1 == 1, f"{page}: exactly one h1"
        assert len(c.ids) == len(set(c.ids)), f"{page}: duplicate ids"
        assert "%%WEIGHT%%" not in doc and "[[n:" not in doc, page
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S):
            json.loads(m.group(1))


def test_internal_links_resolve_and_nothing_is_third_party(dist):
    out, _ = dist
    for page in _pages(out):
        c = _Collect()
        c.feed(page.read_text(encoding="utf-8"))
        ids = set(c.ids)
        for tag, attrs, ref in c.refs:
            if ref.startswith(("mailto:", "#")):
                if ref.startswith("#") and len(ref) > 1:
                    assert ref[1:] in ids, f"{page}: dangling {ref}"
                continue
            if ref.startswith("http"):
                # outbound links are fine; loading anything from elsewhere is not
                assert tag == "a" or attrs.get("rel") == "canonical", f"{page}: third-party load {ref}"
                continue
            path = ref.split("#")[0]
            target = out / path.lstrip("/")
            if path.endswith("/"):
                target = target / "index.html"
            assert target.exists(), f"{page}: broken {ref}"


def test_notes_are_numbered_in_order(dist):
    out, _ = dist
    # case studies carry sourced notes; any other page that has notes numbers them in order too
    must = {"work/ruqora/index.html", "work/frachtio/index.html", "work/catalogferry/index.html",
            "work/french-ai-quality-lab/index.html", "work/eddyvora/index.html"}
    for page in _pages(out):
        rel = page.relative_to(out).as_posix()
        nums = [int(n) for n in re.findall(r'class="sn-ref" aria-label="Note (\d+)"', page.read_text(encoding="utf-8"))]
        assert nums == list(range(1, len(nums) + 1)), rel
        assert nums or rel not in must, rel


# Generic secret shapes only. Patterns that name the owner's private systems are kept out of
# this (public) repository; the private repository checks the full export against them.
# Each pattern is split so this file never matches itself.
SECRETS = re.compile("|".join([
    "-----" + "BEGIN [A-Z ]*PRIVATE KEY",
    "AK" + "IA[0-9A-Z]{16}",                          # AWS access key id
    "gh" + "[pousr]_[A-Za-z0-9]{30,}",                # GitHub tokens
    "github" + "_pat_[A-Za-z0-9_]{30,}",
    "xox" + "[abprs]-[A-Za-z0-9-]{10,}",              # Slack
    "sk-" + "(?:ant-|proj-)?[A-Za-z0-9_-]{24,}",      # OpenAI / Anthropic style keys
    "AI" + "za[0-9A-Za-z_-]{35}",                     # Google API key
    r"\b\d{8,10}:" + "AA[0-9A-Za-z_-]{30,}",          # chat-bot tokens
    r"(?i:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*['\"][^'\"\s]{8,}",
    r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b|\b192\.168\.\d{1,3}\.\d{1,3}\b",   # private addresses
]))
TEXT = {".html", ".txt", ".xml", ".json", ".webmanifest", ".css", ".js", ".md", ".yml", ".mjs", ".py", ".svg"}


def _export_module():
    spec = importlib.util.spec_from_file_location("salahed_export", ROOT / "tools" / "export_repo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_no_secrets_in_the_published_site_or_the_exported_repository(dist):
    out, _ = dist
    # the published output, and every file the export would put in the public repository,
    # this test file included
    files = [f for f in out.rglob("*") if f.is_file()]
    files += [ROOT / rel for rel in _export_module().select(ROOT)]
    for f in files:
        if f.suffix in TEXT:
            hit = SECRETS.search(f.read_text(encoding="utf-8"))
            assert not hit, f"{f}: {hit.group(0)}"


def test_site_ships_no_javascript(dist):
    out, _ = dist
    assert not list(out.rglob("*.js"))
    for page in _pages(out):
        doc = page.read_text(encoding="utf-8")
        assert "<script src" not in doc and "script-src 'none'" in doc, page


def test_note_parser_edge_cases():
    b = _load_build()
    html = b.Notes()("A[[n: see [1]]] and B[[n: two]].")
    assert 'aria-label="Note 1"' in html and 'aria-label="Note 2"' in html
    assert "see [1]</span>" in html and "]]" not in html
    assert b.plain("x[[n: gone]] <em>y</em>&amp;") == "x y&"


def test_build_refuses_dangerous_output_dirs(tmp_path):
    b = _load_build()
    for bad in (b.ROOT, b.ROOT.parent, Path("/")):
        with pytest.raises(SystemExit):
            b.safe_out(bad)
    keep = tmp_path / "keep"
    keep.mkdir()
    (keep / "precious.txt").write_text("x")
    with pytest.raises(SystemExit):
        b.safe_out(keep)
    assert (keep / "precious.txt").exists()


def test_every_case_study_has_content_and_a_safe_slug():
    b = _load_build()
    cfg = json.loads((ROOT / "content" / "site.json").read_text(encoding="utf-8"))
    for item in cfg["index"]:
        assert b.SLUG_RE.fullmatch(item["slug"]), item["slug"]
        assert (ROOT / "content" / "work" / f"{item['slug']}.html").is_file(), item["slug"]


def _cfg():
    return json.loads((ROOT / "content" / "site.json").read_text(encoding="utf-8"))


def test_release_build_refuses_a_site_with_no_verified_contact_route(tmp_path):
    b = _load_build()
    cfg = _cfg()
    cfg["contact"].update(email="hello@example.com", email_confirmed=False, links=[])
    with pytest.raises(SystemExit, match="no verified contact route"):
        b.build(tmp_path / "rel", release=True, cfg=cfg)
    assert not (tmp_path / "rel").exists()
    # an http (not https) link or an empty one is not a route either
    cfg["contact"]["links"] = [{"label": "X", "url": ""}, {"label": "Y", "url": "http://example.com"}]
    with pytest.raises(SystemExit, match="no verified contact route"):
        b.build(tmp_path / "rel2", release=True, cfg=cfg)


def test_an_unconfirmed_address_is_never_published(tmp_path):
    b = _load_build()
    cfg = _cfg()
    cfg["contact"].update(email="unproven@example.com", email_confirmed=False)
    b.build(tmp_path / "rel", release=True, cfg=cfg)   # the profile links are enough to release
    for f in (tmp_path / "rel").rglob("*"):
        if f.is_file() and f.suffix in TEXT:
            assert "unproven@example.com" not in f.read_text(encoding="utf-8"), f
    assert not (tmp_path / "rel" / ".well-known" / "security.txt").exists()
    home = (tmp_path / "rel" / "index.html").read_text(encoding="utf-8")
    assert "mailto:" not in home
    assert 'href="https://www.linkedin.com/' in home      # the primary route is the big link


def test_confirmed_email_becomes_the_primary_route(tmp_path):
    b = _load_build()
    cfg = _cfg()
    cfg["contact"].update(email="hello@example.com", email_confirmed=True)
    b.build(tmp_path / "rel", release=True, cfg=cfg)
    home = (tmp_path / "rel" / "index.html").read_text(encoding="utf-8")
    assert '<p class="email-big"><a href="mailto:hello@example.com">' in home
    assert home.count("mailto:hello@example.com?subject=") == len(cfg["engage"]["intents"])
    assert '"email": "mailto:hello@example.com"' in home
    cfg["contact"].update(email="", email_confirmed=True)
    with pytest.raises(SystemExit, match="email is empty"):
        b.build(tmp_path / "bad", cfg=cfg)


def test_confirmed_contact_ships_security_txt(tmp_path):
    b = _load_build()
    cfg = _cfg()
    cfg["contact"].update(email="hello@example.com", email_confirmed=True)
    b.build(tmp_path / "rel", release=True, cfg=cfg)
    txt = (tmp_path / "rel" / ".well-known" / "security.txt").read_text()
    assert "Contact: mailto:hello@example.com" in txt
    exp = re.search(r"Expires: (\d{4}-\d{2}-\d{2})", txt).group(1)
    days = (datetime.date.fromisoformat(exp) - datetime.date.today()).days
    assert b.SECURITY_TXT_DAYS - 2 <= days <= b.SECURITY_TXT_DAYS + 1
    assert f"{b.SECURITY_TXT_DAYS} days" in (ROOT / "HOSTING.md").read_text()


def test_published_facts_match_the_public_record(dist):
    """The identity and links that were missing in the sandbox build: guard them against drift."""
    out, _ = dist
    home = (out / "index.html").read_text(encoding="utf-8")
    assert "Salah Eddine Saadouni" in home
    for url in ("https://ruqora.trade", "https://github.com/Moroccaned"):
        assert url in home or any(url in p.read_text(encoding="utf-8") for p in _pages(out)), url
    for slug in ("ruqora", "frachtio", "catalogferry", "french-ai-quality-lab", "eddyvora"):
        assert f'href="/work/{slug}/"' in home, slug
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', home, re.S).group(1))
    person = next(g for g in ld["@graph"] if g["@type"] == "Person")
    assert person["knowsLanguage"] == ["Arabic", "French", "English", "Polish"]
    assert "email" not in person or person["email"].startswith("mailto:")


def test_dates_come_from_content_not_git_or_the_clock(dist):
    out, _ = dist
    b = _load_build()
    cfg = _cfg()
    expected = {"https://salahed.com/": cfg["site"]["updated"],
                "https://salahed.com/now/": b.read_page(ROOT / "content" / "now.html")[0]["updated"]}
    expected["https://salahed.com/frames/"] = cfg["site"]["updated"]
    expected["https://salahed.com/credits/"] = b.read_page(ROOT / "content" / "credits.html")[0]["updated"]
    expected["https://salahed.com/log/"] = max(e["date"] for e in b.log_entries())
    for item in cfg["index"]:
        meta, _ = b.read_page(ROOT / "content" / "work" / f"{item['slug']}.html")
        expected[f"https://salahed.com/work/{item['slug']}/"] = meta["updated"]
        doc = (out / "work" / item["slug"] / "index.html").read_text(encoding="utf-8")
        assert f'"dateModified": "{meta["updated"]}"' in doc
    sitemap = (out / "sitemap.xml").read_text()
    got = dict(re.findall(r"<loc>([^<]+)</loc><lastmod>([^<]+)</lastmod>", sitemap))
    assert got == expected


def test_missing_or_future_dates_fail_the_build():
    b = _load_build()
    for bad in (None, "", "December", "2999-01-01"):
        with pytest.raises(SystemExit):
            b.content_date(bad, "x")
    assert b.content_date("2026-01-31", "x") == "2026-01-31"


def test_publish_workflow_tests_before_it_deploys():
    wf = (ROOT / ".github" / "workflows" / "pages.yml").read_text()
    steps = [wf.index(s) for s in ("python -m pytest", "browser_check.mjs", "build.py --release", "upload-pages-artifact")]
    assert steps == sorted(steps), "tests and the browser check must run before the release build and upload"
    assert "needs: build" in wf


def test_export_makes_a_self_contained_repository(tmp_path):
    mod = _export_module()
    files = set(mod.export(tmp_path / "repo"))
    for f in (".github/workflows/pages.yml", "build.py", "tests/test_site.py", "tests/browser_check.mjs",
              "content/site.json", "package.json", "HOSTING.md"):
        assert f in files, f
    assert not any(f.startswith(("dist/", "node_modules/")) or "__pycache__" in f for f in files)
    on_disk = sorted(p.relative_to(tmp_path / "repo").as_posix() for p in (tmp_path / "repo").rglob("*") if p.is_file())
    assert on_disk == sorted(files)
    with pytest.raises(SystemExit):
        mod.export(tmp_path / "repo")          # never overwrites


def _fake_site(tmp_path):
    """A copy of the site with the private clutter a working folder accumulates."""
    site = tmp_path / "site"
    for rel in _export_module().select(ROOT):
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        (site / rel).write_bytes((ROOT / rel).read_bytes())
    for rel in (".env", ".env.local", "notes.md", "private/plan.md", "content/draft-notes.txt",
                "content/work/.secret.html.swp", "assets/css/id_rsa", "tests/creds.json",
                ".github/workflows/deploy-token.txt", "content/work/old/ruqora.html", "keys.pem"):
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        (site / rel).write_text("PRIVATE")
    return site


def test_export_copies_only_allowlisted_files(tmp_path):
    mod = _export_module()
    site = _fake_site(tmp_path)
    files = mod.export(tmp_path / "out", root=site)
    assert files == mod.select(ROOT)                 # exactly the real site's files, nothing added
    leaked = [p for p in (tmp_path / "out").rglob("*") if p.is_file() and p.read_bytes() == b"PRIVATE"]
    assert not leaked, leaked


@pytest.mark.parametrize("link", ["content/work/extra.html", "notes", "content/linked-dir"])
def test_export_refuses_symbolic_links(tmp_path, link):
    mod = _export_module()
    site = _fake_site(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.html").write_text("PRIVATE")
    target = outside if link.endswith("dir") else outside / "secret.html"
    _symlink((site / link), target)
    with pytest.raises(SystemExit, match="symbolic link"):
        mod.export(tmp_path / "out", root=site)
    assert not (tmp_path / "out").exists()


def test_export_leaves_unindexed_case_study_drafts_behind(tmp_path):
    mod = _export_module()
    site = _fake_site(tmp_path)
    (site / "content" / "work" / "unpublished.html").write_text("PRIVATE")
    files = mod.export(tmp_path / "out", root=site)
    assert "content/work/unpublished.html" not in files
    assert not (tmp_path / "out" / "content" / "work" / "unpublished.html").exists()
    cfg = _cfg()
    assert {f for f in files if f.startswith("content/work/")} == {
        f"content/work/{i['slug']}.html" for i in cfg["index"]}


def test_export_leaves_unpublished_static_and_asset_files_behind(tmp_path):
    mod = _export_module()
    site = _fake_site(tmp_path)
    for rel in ("static/draft.png", "static/draft.svg", "static/notes.png", "static/work/draft-1440.webp", "assets/img/draft.png",
                "assets/img/sketch.svg", "assets/css/old.css", "assets/fonts/notes.md"):
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        (site / rel).write_text("PRIVATE")
    files = mod.export(tmp_path / "out", root=site)
    assert files == mod.select(ROOT)
    leaked = [p for p in (tmp_path / "out").rglob("*") if p.is_file() and p.read_bytes() == b"PRIVATE"]
    assert not leaked, leaked
    # the export ships exactly the static files the build publishes
    b = _load_build()
    exhibits = {f"static/work/{n}-{w}.webp" for n in b.load_exhibits().data for w in b.EXHIBIT_WIDTHS}
    assert {f for f in files if f.startswith("static/")} == {f"static/{n}" for n in b.PUBLISH_STATIC} | exhibits


def _build_from(site):
    """build.py pointed at a copy of the site instead of the real folder."""
    b = _load_build()
    b.ROOT, b.CONTENT, b.ASSETS, b.STATIC = site, site / "content", site / "assets", site / "static"
    return b


def test_build_publishes_only_listed_assets(tmp_path):
    site = _fake_site(tmp_path)
    for rel in ("static/notes.txt", "static/.env", "static/private/plan.md", "static/draft.png",
                "assets/fonts/id_rsa", "assets/fonts/private/key.woff2", "assets/fonts/notes.md"):
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        (site / rel).write_text("PRIVATE")
    out = tmp_path / "dist"
    _build_from(site).build(out)
    leaked = [p for p in out.rglob("*") if p.is_file() and p.read_bytes() == b"PRIVATE"]
    assert not leaked, leaked
    assert sorted(p.name for p in (out / "assets" / "fonts").iterdir()) == sorted(
        p.name for p in (ROOT / "assets" / "fonts").iterdir() if p.suffix == ".woff2" or p.name == "LICENSES.txt")
    for name in _load_build().PUBLISH_STATIC:
        assert (out / name).read_bytes() == (ROOT / "static" / name).read_bytes()


@pytest.mark.parametrize("link", ["static/extra.txt", "static/og.png", "assets/fonts/extra.woff2",
                                  "assets/fonts/linked-dir", "assets/css/site.css", "content/now.html"])
def test_build_refuses_symbolic_links(tmp_path, link):
    site = _fake_site(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret").write_text("PRIVATE")
    target = outside if link.endswith("dir") else outside / "secret"
    if (site / link).exists():
        (site / link).unlink()
    _symlink((site / link), target)
    out = tmp_path / "dist"
    with pytest.raises(SystemExit, match="symbolic link"):
        _build_from(site).build(out)
    assert not [p for p in out.rglob("*") if p.is_file() and p.read_bytes() == b"PRIVATE"]


def _verify_module():
    spec = importlib.util.spec_from_file_location("salahed_verify", ROOT / "tools" / "verify_live.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fake_host(mod, monkeypatch, *, addrs, http_redirects=True):
    home = b'<html><link rel="canonical" href="https://salahed.com/"></html>'

    def get(scheme, host, path="/"):
        if scheme == "http" or host.startswith("www."):
            return (301, {"location": "https://salahed.com/"}, b"") if http_redirects else (200, {}, home)
        if path == "/.well-known/security.txt":
            return 404, {}, b""     # no confirmed address in site.json yet
        return 200, {}, home

    monkeypatch.setattr(mod, "_get", get)
    monkeypatch.setattr(mod.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 443)) for ip in addrs])


def test_live_check_passes_only_a_correct_deployment(monkeypatch):
    mod = _verify_module()
    _fake_host(mod, monkeypatch, addrs=sorted(mod.GITHUB_A))
    results = mod.run("salahed.com")
    assert all(ok for _, ok, _ in results), results
    assert "Manual (not checked by this script)" in mod.record("salahed.com", results)

    # a stale apex record and a missing http→https redirect must each fail
    _fake_host(mod, monkeypatch, addrs=["203.0.113.7"], http_redirects=False)
    failed = {n for n, ok, _ in mod.run("salahed.com") if not ok}
    assert failed == {"apex A records are GitHub Pages", "http://apex redirects to https",
                      "https://www redirects to apex"}


def test_old_parking_address_sends_visitors_home(dist):
    """GoDaddy's parking page sent visitors to /lander; browsers that cached that hop must reach the site."""
    out, _ = dist
    doc = (out / "lander" / "index.html").read_text(encoding="utf-8")
    assert '<meta http-equiv="refresh" content="0; url=/">' in doc
    assert '<meta name="robots" content="noindex">' in doc and '<a href="/">' in doc
    assert "<script" not in doc
    assert "/lander" not in (out / "sitemap.xml").read_text(encoding="utf-8")
def test_log_page_and_feed_are_built_from_log_json(dist):
    import xml.etree.ElementTree as ET
    out, _ = dist
    n = len(_load_build().log_entries())
    feed = ET.fromstring((out / "feed.xml").read_text(encoding="utf-8"))
    assert len(feed.findall("{http://www.w3.org/2005/Atom}entry")) == n
    assert (out / "log" / "index.html").read_text(encoding="utf-8").count("<section") >= n
    assert 'rel="alternate" type="application/atom+xml"' in (out / "index.html").read_text(encoding="utf-8")


def test_feed_ids_are_permanent(dist):
    """An entry's feed id comes from its slug and date, never its position, so adding entries re-announces nothing."""
    import xml.etree.ElementTree as ET
    out, _ = dist
    ns = "{http://www.w3.org/2005/Atom}"
    ids = [e.find(ns + "id").text for e in ET.fromstring((out / "feed.xml").read_text(encoding="utf-8")).findall(ns + "entry")]
    assert len(ids) == len(set(ids)) and all(i.startswith("tag:salahed.com,") for i in ids)
    entries = _load_build().log_entries()
    assert {f"tag:salahed.com,{e['date']}:{e['slug']}" for e in entries} == set(ids)
    page = (out / "log" / "index.html").read_text(encoding="utf-8")
    assert all(f'id="{e["slug"]}"' in page for e in entries)


def test_every_exhibit_is_real_captioned_and_published_only_when_used(dist):
    """Product screens carry alt text, a caption and a public https source; only screens a page uses are published."""
    out, _ = dist
    b = _load_build()
    ex = b.load_exhibits()
    used = set()
    for page in _pages(out):
        doc = page.read_text(encoding="utf-8")
        for m in re.finditer(r'<img src="/img/work/([a-z0-9-]+)-1440\.webp"[^>]*>', doc):
            used.add(m.group(1))
            tag = m.group(0)
            assert 'width="1440" height="900"' in tag and 'alt="' in tag and 'alt=""' not in tag, tag
        assert "[[exhibit:" not in doc, page
    assert used and used <= set(ex.data)
    published = {f.name for f in (out / "img" / "work").iterdir()}
    assert published == {f"{n}-{w}.webp" for n in used for w in b.EXHIBIT_WIDTHS}
    for n, e in ex.data.items():
        assert len(e["alt"]) > 60 and e["source"].startswith("https://"), n


def test_home_page_loads_only_the_opening_photograph_first(dist):
    """The opening Polaroid is the one image fetched eagerly (it is the first thing seen); every other photograph
    and product screen on the home page is lazy-loaded, so the phone budget holds."""
    out, _ = dist
    home = (out / "index.html").read_text(encoding="utf-8")
    imgs = re.findall(r"<img [^>]*>", home)
    eager = [i for i in imgs if 'loading="lazy"' not in i]
    assert len(imgs) >= 12 and len(eager) == 1 and 'fetchpriority="high"' in eager[0] and "/photos/" in eager[0]


GENERIC_HEADINGS = {"The problem", "The approach", "The idea", "The architecture", "What it does", "What it is",
                    "Overview", "Operations", "Features", "Results", "Background", "Introduction",
                    "The solution", "How it works", "Architecture", "Limits", "Limitations", "Honest limits",
                    "What it cannot catch", "What it can't catch", "What I learned", "Lessons learned",
                    "Getting paid", "Built for real company data", "Support, from the support side",
                    "Outcome", "Outcomes", "Impact", "Next steps", "Summary", "Context", "Challenges"}


def test_case_study_headings_are_specific(dist):
    """A case-study heading names something about that product, not a template slot like "The problem"."""
    out, _ = dist
    for slug in ("ruqora", "frachtio", "catalogferry", "french-ai-quality-lab", "eddyvora"):
        doc = (out / "work" / slug / "index.html").read_text(encoding="utf-8")
        heads = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<h2[^>]*>(.*?)</h2>", doc, re.S)]
        assert heads, slug
        generic = {g.casefold().rstrip(".") for g in GENERIC_HEADINGS}
        assert not [h for h in heads if h.casefold().rstrip(".") in generic], (slug, heads)


def test_now_page_is_dated_with_the_launch(dist):
    """The now page carries the launch date as a machine-readable date and links to the log of what changed since."""
    out, _ = dist
    doc = (out / "now" / "index.html").read_text(encoding="utf-8")
    assert '<time datetime="2026-12-20">20 December 2026</time>' in doc
    assert 'href="/log/"' in doc
    assert "calmer interface" not in doc


def test_no_resume_or_technical_footer_content_is_published(dist):
    out, _ = dist
    banned = ["Diebold", "Majorel", "Webhelp", "ServiceNow", "Jira", "IT support", "customer support",
              "service management", "2019", "Built with Eddyvora", "SIL Open", "fonts that stay cached", "No cookies, analytics"]
    for f in out.rglob("*.html"):
        if f.parent.name == "credits":
            continue
        doc = f.read_text(encoding="utf-8")
        for w in banned:
            assert w not in doc, (f.relative_to(out), w)


def test_photos_are_published_only_when_listed_and_present(tmp_path, monkeypatch):
    b = _load_build()
    monkeypatch.setattr(b, "photo_items", lambda: [])
    out = tmp_path / "d"
    b.build(out)
    assert not (out / "photos").exists() and 'id="frames"' not in (out / "index.html").read_text(encoding="utf-8")


def _rule(css, selector):
    """Declarations of the first top-level (not media-wrapped) rule for exactly this selector."""
    top = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    m = re.search(r"(?:^|\})\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", top)
    assert m, selector
    return dict((k.strip(), v.strip()) for k, v in (d.split(":", 1) for d in m.group(1).split(";") if ":" in d))


def test_contact_profile_rows_fit_a_320px_screen():
    """Review #96: at 320 px the IMDb row pushed its arrow to ~347 px. The browser check measures this
    for real (narrow viewport); this guard keeps the mobile-first grid from regressing without a browser:
    fixed label column + gaps + arrow must leave room in 320 px minus the page gutters, and the middle
    column must be able to shrink and wrap."""
    css = (ROOT / "assets" / "css" / "site.css").read_text(encoding="utf-8")
    wrap = _rule(css, ".wrap")["padding-inline"]
    gutter = float(re.search(r"clamp\(([\d.]+)rem", wrap).group(1)) * 16
    a = _rule(css, ".elsewhere a")
    cols = a["grid-template-columns"]
    label = re.match(r"([\d.]+)rem\s", cols)
    assert label, cols
    assert "minmax(0, 1fr)" in cols and cols.endswith("auto"), cols
    gap = float(re.match(r"([\d.]+)rem", a["gap"].split()[-1]).group(1)) * 16
    arrow = 16  # one "↗" glyph at body size
    room = 320 - 2 * gutter - float(label.group(1)) * 16 - 2 * gap - arrow
    assert room >= 80, f"only {room:.0f}px left for the middle column at 320px"
    assert _rule(css, ".elsewhere a > span:nth-child(2)").get("overflow-wrap") == "anywhere"
    check = (ROOT / "tests" / "browser_check.mjs").read_text(encoding="utf-8")
    assert "narrow: [320," in check and "OVERFLOW, w" in check


def test_software_card_story_links_name_their_product(dist):
    out, _ = dist
    doc = (out / "index.html").read_text(encoding="utf-8")
    cfg = json.loads((ROOT / "content" / "site.json").read_text(encoding="utf-8"))
    links = re.findall(r'<a class="link-arrow" href="/work/([^/"]+)/"([^>]*)>The story', doc)
    assert len(links) == len(cfg["index"])
    names = {i["slug"]: i["name"] for i in cfg["index"]}
    for slug, attrs in links:
        label = re.search(r'aria-label="([^"]*)"', attrs)
        assert label, slug
        # the visible words stay in the name (WCAG 2.5.3), and the product makes it unique
        assert label.group(1).startswith("The story") and names[slug] in label.group(1), (slug, label.group(1))
    assert len({a for _, a in links}) == len(links)


def test_review_96_copy_fixes(dist):
    out, _ = dist
    now = (out / "now" / "index.html").read_text(encoding="utf-8")
    head = now.split('<header class="band art-head">', 1)[1].split("</header>", 1)[0]
    lede = re.search(r'<p class="lede">(.*?)</p>', head, re.S).group(1)
    assert "Saadouni" not in lede and "making" not in lede.casefold(), lede
    assert head.count("2026-12-20") + head.count("20 December 2026") == 2, head  # the one datetime + its text
    assert "updated 20 December" not in head

    home = (out / "index.html").read_text(encoding="utf-8")
    assert "before anything important" not in home
    assert "larger changes need my approval" in home
    edd = (out / "work" / "eddyvora" / "index.html").read_text(encoding="utf-8")
    assert "larger changes need my approval" in edd  # the home card quotes the case study

    for slug in ("frachtio", "eddyvora"):
        doc = (out / "work" / slug / "index.html").read_text(encoding="utf-8")
        terms = re.findall(r"<dt>([^<]*)</dt>", doc.split('<dl class="facts">', 1)[1].split("</dl>", 1)[0])
        assert terms[-1] == "Stack" and terms[0] == "My part", (slug, terms)

    frames = (out / "frames" / "index.html").read_text(encoding="utf-8")
    assert "dated by the camera" not in frames
