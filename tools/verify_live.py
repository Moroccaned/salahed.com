"""Check the deployed salahed.com and write a dated record of the result (HOSTING.md, step 9).

    python3 tools/verify_live.py                 # checks https://salahed.com
    python3 tools/verify_live.py --out QA-live.md

Standard library only. Read-only: it makes plain GET requests and DNS lookups, and
changes nothing. Exit status 0 only if every check passed. DNS records that need
`dig` (MX, CNAME) and contact delivery cannot be checked from here; the record lists
them as manual so nobody mistakes "not checked" for "passed".
"""
import argparse
import datetime
import http.client
import json
import socket
import ssl
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GITHUB_A = {"185.199.108.153", "185.199.109.153", "185.199.110.153", "185.199.111.153"}


def _site():
    return json.loads((ROOT / "content" / "site.json").read_text(encoding="utf-8"))


def _get(scheme, host, path="/"):
    conn_cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
    kw = {"context": ssl.create_default_context()} if scheme == "https" else {}
    conn = conn_cls(host, timeout=15, **kw)
    try:
        conn.request("GET", path, headers={"User-Agent": "salahed-verify/1"})
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read(200_000)
    finally:
        conn.close()


def run(domain):
    results = []

    def check(name, fn):
        try:
            ok, detail = fn()
        except Exception as exc:  # a failed lookup or TLS error is a failed check
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        results.append((name, ok, detail))

    def apex_a():
        addrs = {ai[4][0] for ai in socket.getaddrinfo(domain, 443, socket.AF_INET)}
        return addrs == GITHUB_A, ", ".join(sorted(addrs))

    def https_ok():
        status, _, body = _get("https", domain)
        return status == 200 and b"<html" in body.lower(), f"HTTP {status}, valid certificate"

    def redirect(scheme, host):
        def fn():
            status, h, _ = _get(scheme, host)
            loc = h.get("location", "")
            return status in (301, 308) and loc.rstrip("/") == f"https://{domain}", f"HTTP {status} → {loc or '(none)'}"
        return fn

    def security_txt():
        status, _, body = _get("https", domain, "/.well-known/security.txt")
        c = _site()["contact"]
        if c.get("email") and c.get("email_confirmed") is True:
            return status == 200 and f"mailto:{c['email']}".encode() in body, f"HTTP {status}"
        # no proven mailbox: nothing may point security reports at an address
        return status == 404, f"HTTP {status} (expected 404: no confirmed address yet)"

    def canonical_home():
        _, _, body = _get("https", domain)
        return f'href="https://{domain}/"'.encode() in body, "canonical link present"

    check("apex A records are GitHub Pages", apex_a)
    check("https://apex serves the site", https_ok)
    check("http://apex redirects to https", redirect("http", domain))
    check("https://www redirects to apex", redirect("https", "www." + domain))
    check("security.txt matches the contact setup", security_txt)
    check("home page canonical URL", canonical_home)
    return results


def record(domain, results):
    when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# Live check: {domain}, {when}", "", "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {n} | {'PASS' if ok else 'FAIL'} | {d.replace('|', '/')} |" for n, ok, d in results]
    lines += ["", "Manual (not checked by this script):", "",
              "- MX/TXT records unchanged from the step-6 copy (`dig +short MX`, `dig +short TXT`).",
              "- Every contact route on the page opens (LinkedIn, GitHub, and the email address once confirmed).",
              "- The site looks right on a phone, and the share card renders."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default=_site()["site"]["domain"])
    ap.add_argument("--out", help="also write the record to this file")
    args = ap.parse_args(argv)
    results = run(args.domain)
    text = record(args.domain, results)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
