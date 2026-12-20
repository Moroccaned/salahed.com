# Hosting salahed.com

**GitHub Pages**, from the repository `Moroccaned/salahed.com`. Free, HTTPS certificates are
issued and renewed automatically, and DNS stays at GoDaddy (no nameserver move). Nothing here
touches Ruqora, Eddyvora or any other project's infrastructure. The site is plain static files,
so it can move to another host in minutes.

## How a change goes live

Push to `main`. The workflow (`.github/workflows/pages.yml`) runs the build tests, the
real-browser check (four widths, light and dark, keyboard, contrast, throttled phone load) and
the release build. Nothing is published unless all three pass.

## One-time setup

1. **Repository.** Create `Moroccaned/salahed.com` (public, empty) and push this folder's `main`.
   Settings → Pages → Build and deployment → Source: **GitHub Actions**.
2. **Verify the domain** (prevents anyone else's repository from claiming it): GitHub profile
   Settings → Pages → Add a domain → `salahed.com`. Add the TXT record it shows at GoDaddy, then
   click Verify.
3. **Custom domain:** repository Settings → Pages → Custom domain → `salahed.com`.
4. **DNS at GoDaddy** (My Products → salahed.com → DNS). Before this change the zone held only
   GoDaddy's parking record and `www` → `@`. There are no MX or TXT records to preserve.

   | Type | Name | Value | Note |
   |---|---|---|---|
   | TXT | `_github-pages-challenge-Moroccaned` | value shown by GitHub in step 2 | add |
   | A | `@` | `185.199.108.153` | replaces the "Parked" A record |
   | A | `@` | `185.199.109.153` | add |
   | A | `@` | `185.199.110.153` | add |
   | A | `@` | `185.199.111.153` | add |
   | AAAA | `@` | `2606:50c0:8000::153`, `2606:50c0:8001::153`, `2606:50c0:8002::153`, `2606:50c0:8003::153` | add (IPv6) |
   | CNAME | `www` | `moroccaned.github.io` | replaces `@` |

   Also turn off any GoDaddy **Forwarding** on the domain, or it overrides the A records.
5. When the certificate is issued (minutes to an hour), tick **Enforce HTTPS** in Settings → Pages.
6. Run `python tools/verify_live.py --out LIVE-CHECK.md` and keep the record.

## Contact

The site publishes only routes that are known to work: LinkedIn (primary) and GitHub. To add an
email address, put it in `content/site.json → contact.email`, send it a test message from
another account, check it arrives, then set `contact.email_confirmed` to `true` and push. It then
becomes the main contact link, and `/.well-known/security.txt` is published for it with an
`Expires` date 180 days after each build. An unconfirmed address is never published.
