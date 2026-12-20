# Deploying salahed.com

**Recommendation: GitHub Pages.** It costs nothing and issues HTTPS certificates
automatically. Your DNS stays at GoDaddy, so no nameserver move is needed and
records you don't touch keep working. It is also completely separate from
Ruqora's infrastructure.

Why not the alternatives:

- **Cloudflare Pages** is as good technically, but the apex domain would require
  moving salahed.com's nameservers to Cloudflare, which puts every DNS record at
  risk during the move.
- **Netlify and Vercel** work the same way as GitHub Pages, but add a second
  account to look after.

The site is plain static files, so you can move hosts later in minutes.

**Status: not deployed.** Everything below needs your GitHub and GoDaddy accounts.
The engineering agent that built the site is not allowed to deploy, push or change
DNS, so none of these steps has been carried out yet. Nothing here costs money.

**Order matters.**

1. Nothing points at the new site until it has published successfully, its contact
   address has been proven to deliver, and you have looked at the exact files that
   will go live (steps 1–3).
2. Prove you own the domain to GitHub and bind it to your repository (steps 4–5)
   *before* pointing DNS at GitHub. If DNS points at GitHub Pages while no verified
   repository claims salahed.com, someone else's repository could claim it and serve
   content on your domain.
3. Change DNS only after you have established what depends on the current records
   (step 6). An address that serves no web page can still be in use.

## 1. Repository (~5 min)

GitHub only runs workflows from the root of a repository, so the site needs its own.
It deliberately doesn't run from the Ruqora repository, which must never publish anything.

```
cd salahed
python3 tools/export_repo.py ../salahed.com
```

The export copies only the files in its allowlist (site source, tests, tools,
workflow) and prints them. It refuses to run if the folder contains a symbolic link.
**Read the list.** It must contain nothing you don't want public. Then stage those
files by name, using the `git add -- …` line it prints, and check:

```
cd ../salahed.com
git add -- <the files the export listed>
git status --short          # exactly those files, nothing else
git commit -m "salahed.com"
```

Create an empty repository on GitHub (public, or private if your plan supports Pages
on private repositories), add it as `origin` and push `main`. Then go to **Settings →
Pages → Build and deployment → Source: GitHub Actions**.

The workflow (`.github/workflows/pages.yml`) runs on every push. In order, it runs the
build tests (`tests/test_site.py`), the real-browser check (`tests/browser_check.mjs`:
layouts at four widths in light and dark, keyboard, contrast, notes and a throttled
load), and then the **release build**. Nothing is published unless all of them pass.

**The first run will fail at the release build. This is intended.** The contact
address isn't confirmed yet. That is step 2.

## 2. Confirm the contact address (required before the site can publish)

The site's only contact route is **hello@salahed.com** (`content/site.json →
contact.email`). Until mail for salahed.com is routed somewhere, a message sent to it
is lost. The site therefore refuses to publish an unconfirmed address:

- `python3 build.py --release` (what the workflow runs) stops with an error while
  `contact.email_confirmed` is `false`.
- `/.well-known/security.txt` is only generated for a confirmed address.

To confirm it:

1. Pick an address you control:
   - **An address you already use**, e.g. a personal mailbox. Simplest, and it
     changes no DNS.
   - **Existing mailboxes on salahed.com**: if GoDaddy's DNS page shows `MX` records
     for salahed.com, find out which service they belong to (step 6 lists how) and
     use a mailbox there that you can log in to.
   - **Forwarding only:** some GoDaddy domain plans include email forwarding
     (**Email → Forwarding**). Third-party forwarders need their own MX records. Never
     add MX records if salahed.com already has some.
2. Put it in `contact.email`, send it a test message from a different account, and
   check that it arrives.
3. Set `contact.email_confirmed` to `true`, and optionally fill in the GitHub and
   LinkedIn URLs in `contact.links` so visitors have a second route. Commit and push.

## 3. Check what will go live (~10 min)

When the workflow run for that push is green, its **Artifacts** section holds
`github-pages`: the exact files GitHub Pages serves. Download it and look at it
before anything points at it:

```
mkdir release && tar -xf artifact.tar -C release     # the zip contains artifact.tar
python3 -m http.server -d release 8000               # open http://localhost:8000
```

Click through every page on a computer and on a phone (same Wi-Fi:
`http://<computer's LAN address>:8000`). Check that the contact link opens a message
to the address you confirmed, and that `release/.well-known/security.txt` names it.
The site uses root-relative links, so the `<user>.github.io/<repo>/` preview address
GitHub shows won't render correctly. Use this local copy instead.

## 4. Verify salahed.com with GitHub (~5 min, required)

1. GitHub → your **profile** Settings (not the repository's) → **Pages → Add a
   domain** → `salahed.com`.
2. GitHub shows a TXT record: name `_github-pages-challenge-<your-username>`, plus a value.
3. In GoDaddy (**My Products → salahed.com → DNS**) add exactly that TXT record. This
   adds a record and changes nothing that exists.
4. Back on GitHub click **Verify**. It can take a few minutes for DNS to propagate.
   Don't go on until it shows **Verified**.

Verification covers salahed.com and its subdomains (including `www`) for your account.
From then on no other account can publish GitHub Pages on them.

## 5. Bind the domain to the repository (~1 min)

Repository → **Settings → Pages → Custom domain** → `salahed.com` → **Save**. The build
also ships a `CNAME` file with this value. GitHub will report that the DNS check is
failing. That's expected until step 7.

## 6. Find out what depends on the current records (~15 min, before changing anything)

Step 7 replaces the `A` and `AAAA` records on `@` (the apex, salahed.com itself) and the
`www` record. Anything else that uses those addresses stops working when they change.
That includes things that aren't web pages: mail servers, FTP or SSH to a hosting
account, other DNS names that point at the apex. So "the website doesn't load" is
not evidence that nothing depends on them.

1. **Keep a rollback copy.** In GoDaddy's DNS page, export or screenshot every record.
2. **Save what the world sees now:**

   ```
   for t in A AAAA CNAME MX TXT NS CAA SRV; do echo "== $t"; dig +short salahed.com $t; done
   dig +short www.salahed.com CNAME; dig +short www.salahed.com A
   ```

3. **List GoDaddy products on the domain.** In **My Products**, note every product
   attached to salahed.com: Websites + Marketing / Website Builder, web hosting or
   cPanel, email (Microsoft 365 or Workspace Email), SSL certificates, forwarding. A
   hosting or website product usually owns the apex `A` record. An email product owns the
   `MX` records and sometimes `autodiscover` or `email` CNAMEs.
4. **Look for records that lean on the apex or on `www`.** In the DNS list, check
   whether any of these exist:
   - an `MX` whose value is `salahed.com` or `www.salahed.com`, or a name such as
     `mail` that is a CNAME to `@` or has the same address as `@`;
   - a `CNAME` (any name) whose value is `@`, `salahed.com` or `www.salahed.com`;
   - an `SRV` record whose target is `salahed.com`;
   - another `A` record with the same address as `@` (a shared host that other
     services may use).
5. **Classify everything:**

| Record | Usually means | What to do |
|---|---|---|
| `NS`, `SOA` | GoDaddy runs your DNS | Never change |
| `MX`, TXT with `v=spf1`, `_dmarc`, `*._domainkey` | Email for the domain | Keep |
| Other TXT (`google-site-verification`, `MS=`, etc.) | Verification for another service | Keep |
| `CAA` | Limits which certificate authorities may issue for the domain | Keep. If CAA records exist and none allows `letsencrypt.org`, add `0 issue "letsencrypt.org"`, or GitHub can't issue HTTPS |
| `A @` / `AAAA @` / `CNAME www` / domain **Forwarding** | Whatever uses the apex and www today | See below |
| Anything else (other subdomains, `SRV`, …) | Another service | Keep |

**Replace `A @`, `AAAA @`, `www` and forwarding in step 7 only if one of these is true:**

- GoDaddy's DNS page shows the apex record's value as **Parked** (or the domain is
  set to GoDaddy's default parking/forwarding), **and** step 3 found no hosting,
  website or email product on the domain, **and** step 4 found nothing leaning on
  the apex or `www`; or
- you know exactly what the current addresses are (for example an old site you are
  retiring), and steps 3–4 show nothing else uses them.

**Stop and keep the current records if:** an `MX` points at the apex or at a name that
shares its address (moving the apex would break mail); a hosting, website or email
product uses those addresses and you still need it; or you can't tell what an address
is. In those cases ask GoDaddy support what the record serves before changing it. The
site isn't harmed by waiting. It just isn't on the domain yet.

## 7. Point DNS at GitHub (~5 min)

Only after steps 2–3 (a published, checked release with a confirmed contact address),
steps 4–5 (Verified and Saved) and step 6 (the records are safe to replace). In
GoDaddy's DNS page:

1. **Remove every existing `A` record on `@`.** Mixing GitHub's addresses with old ones
   makes some visitors land on the old host, and stops GitHub from validating the
   domain or issuing the certificate.
2. **Remove every existing `AAAA` record on `@`** for the same reason. IPv6 visitors
   would otherwise reach the old host.
3. If domain **Forwarding** is on, turn it off. It overrides the records below.
4. Add:

| Type | Name | Value | TTL |
|---|---|---|---|
| A | `@` | `185.199.108.153` | 1 hour |
| A | `@` | `185.199.109.153` | 1 hour |
| A | `@` | `185.199.110.153` | 1 hour |
| A | `@` | `185.199.111.153` | 1 hour |
| AAAA | `@` | `2606:50c0:8000::153` | 1 hour |
| AAAA | `@` | `2606:50c0:8001::153` | 1 hour |
| AAAA | `@` | `2606:50c0:8002::153` | 1 hour |
| AAAA | `@` | `2606:50c0:8003::153` | 1 hour |
| CNAME | `www` | `<your-github-username>.github.io` (replaces the existing `www` record) | 1 hour |

Leave every other record exactly as it was. These are GitHub's published Pages
addresses. Check them against GitHub's docs ("Managing a custom domain for your GitHub
Pages site") on the day you make the change.

**Rollback:** restore the records from your step-6 copy. Nothing else in this guide
needs undoing.

## 8. HTTPS (~2 min, then a wait)

1. Wait for the DNS check under **Settings → Pages** to pass. Usually this takes
   minutes, occasionally a few hours.
2. Tick **Enforce HTTPS** once it's offered. GitHub issues and renews the certificate.

## 9. Check it

One command runs the automatic checks (DNS A records, HTTPS, both redirects,
security.txt, canonical URL) and writes a dated record you can commit next to the QA file:

```
python3 tools/verify_live.py --out QA-live-$(date +%F).md   # exit 0 only if all pass
```

The same checks by hand, plus the ones the script can't run:

```
dig +short salahed.com A          # exactly the four 185.199.x.153 addresses
dig +short salahed.com AAAA       # exactly the four 2606:50c0:800x::153 addresses
dig +short www.salahed.com CNAME  # <user>.github.io.
dig +short salahed.com MX         # unchanged from your step-6 copy
curl -sI https://salahed.com | head -1                  # HTTP/2 200
curl -sI http://salahed.com | grep -i location          # https://salahed.com/
curl -sI https://www.salahed.com | grep -i location     # https://salahed.com/
curl -s https://salahed.com/.well-known/security.txt    # your confirmed address
```

Then open https://salahed.com on a phone, send yourself a message through the Contact
section, and paste the URL into a LinkedIn or Slack message to see the share card. If
the domain has existing mail, send a test message to it too, to confirm mail still arrives.

## Security notes

- No backend, no forms that post anywhere, no cookies and no third-party scripts. A
  Content-Security-Policy meta tag blocks everything except the site's own files.
- GitHub Pages can't set custom response headers, so `frame-ancestors` and HSTS
  aren't available there. If you need them later, the same `dist/` folder can be
  served from Cloudflare Pages or Netlify with a `_headers` file.
- `.well-known/security.txt` expires 180 days after each build, so republish at least
  twice a year. Any push rebuilds it.
- Page dates (sitemap, structured data, "Last updated") come from the `updated` field
  in each content file. Change it when you edit the page.
