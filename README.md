# salahed.com

The source of salahed.com. Static HTML and CSS with no JavaScript, built by a single
standard-library Python file. Nothing to install, no framework to upgrade.

```
python3 build.py          # writes ./dist (preview build)
python3 -m http.server -d dist 8000   # preview at http://localhost:8000
python3 build.py --release   # what the publish workflow runs; refuses an unconfirmed contact address
```

## Editing content

| What | Where |
|---|---|
| Headline, intro, work index, the "Also" line, principles, background, contact lines, email | `content/site.json` |
| A case study | `content/work/<slug>.html` (JSON front matter, then HTML) |
| The /now page | `content/now.html`. Update `updated` and the kicker date when you change it. |

**Dates:** every page has an explicit `updated` date (`site.updated` in site.json for the
home page, `"updated"` in each page's front matter). Change it when you edit the page.
The sitemap and structured data use it, and the build fails if it is missing or in the future.

**Adding a project:** a one-line mention goes in `also`. A full entry goes in
`index` with a `slug` (lowercase letters, digits, hyphens) and a matching
`content/work/<slug>.html`. The build links it, adds it to the sitemap and chains
"next case study" automatically. A `content/work/*.html` file whose slug is not in
`index` is a private draft: neither the build nor `tools/export_repo.py` publishes it.

**Assets:** the build publishes only the fonts matching `PUBLISH_FONTS` and the files named
in `PUBLISH_STATIC` (both at the top of `build.py`); anything else in `assets/fonts/` or
`static/` stays behind, and a symbolic link there stops the build. Add new public files to
those lists (and to `ALLOW` in the export) on purpose.

**Notes:** write `[[n: source or detail]]` after a claim. It becomes a numbered
margin note on wide screens and a tap-to-open note on phones, with no
JavaScript. Claims about the projects get a note naming their source, and a note
says "(private)" when its source isn't public.

**Your languages, profiles and name:** fill `background.languages` (e.g. `["English", "..."]`) and
the `contact.links` URLs (GitHub, LinkedIn). Empty values are simply not shown. If you want your full name on the site, change `person.name`, `hero.who` and `site.title`.

## Design system

- Paper `#f2efe6`, ink `#17160f`, one signal colour `#b8361a`. Signal marks only
  things that point at evidence or state: note numbers, the mark's middle bar,
  focus, the current step. Dark mode follows the visitor's system setting.
- Type: Newsreader (text and display) and JetBrains Mono (labels and data), self-hosted, OFL.
- The mark is a seven-segment "S", the way an instrument displays a reading.
- Layout: section rail / 40rem text measure / margin-note column.

## Guarantees and tests

`python -m pytest tests` runs the build tests (`tests/test_site.py`; while the site lives in
the Ruqora repo, `../tests/test_salahed_site.py` runs them as part of that suite).
`npm install && npx playwright install chromium-headless-shell && node tests/browser_check.mjs dist`
runs the real-browser check: four widths in light and dark, overflow, contrast, keyboard
focus order and visibility, phone notes, no third-party requests, and a throttled mobile
load with LCP/CLS budgets. The publish workflow runs both before every deploy.

No cookies, analytics, JavaScript or third-party requests (enforced by a CSP meta tag). Every
internal link resolves. Each page has one h1, a canonical URL, a description and
valid JSON-LD. No key or token shapes appear anywhere in the site or this repository. The build refuses to delete any
output directory it didn't create. The colophon's page weight is
measured at build time, not typed in.

`tools/og.html` + `tools/render.mjs` regenerate the social image and touch icon (dev-only, needs Playwright).

`tools/export_repo.py <dir>` creates the standalone repository. It copies only the files
listed in its `ALLOW` table and refuses to run if any symbolic link is present. A new
kind of file has to be added to `ALLOW` on purpose.

Hosting and DNS: see [HOSTING.md](HOSTING.md).
