# Live check: salahed.com, 2026-12-20 20:51 UTC

Run from the Eddyvora server (`python3 tools/verify_live.py`), after the GoDaddy DNS change.

| Check | Result | Detail |
|---|---|---|
| apex A records are GitHub Pages | PASS | 185.199.108.153, 185.199.109.153, 185.199.110.153, 185.199.111.153 |
| https://apex serves the site | PASS | HTTP 200, valid certificate |
| http://apex redirects to https | PASS | HTTP 301 → https://salahed.com/ |
| https://www redirects to apex | PASS | HTTP 301 → https://salahed.com/ |
| security.txt matches the contact setup | PASS | HTTP 404 (expected 404: no confirmed address yet) |
| home page canonical URL | PASS | canonical link present |

Also checked by hand:

- http://www.salahed.com → 301 → https://salahed.com/; unknown paths return 404.
- Every live page and asset is identical to the local release build (line endings normalised).
- Every outbound link resolves (LinkedIn returns its usual 999 to scripts).
- DNS zone after the change: four GitHub A records, `www` CNAME → moroccaned.github.io, the GitHub
  verification TXT; `_dmarc` TXT and `_domainconnect` CNAME left as they were.
