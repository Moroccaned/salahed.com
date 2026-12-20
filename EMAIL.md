# Professional email for salahed.com: options and recommendation

Status: **nothing is activated.** No MX record has been changed. The site publishes no email
address until one is proven to deliver (see HOSTING.md, "Contact").

Current DNS: GoDaddy holds the zone; the site uses A/AAAA records to GitHub Pages and a `www`
CNAME. There were no MX or TXT records before launch.

| Option | Cost | Receive | Send as @salahed.com | DNS change | Main limit |
|---|---|---|---|---|---|
| **ImprovMX Free** + Gmail "Send mail as" | 0 | Forwards to your existing inbox | Yes, through Gmail's SMTP with an app password | 2 MX + 1 TXT (SPF) at GoDaddy, no nameserver move | Free tier: 1 domain, 25 aliases, ~500 forwards/day (sources disagree; check at signup) |
| Cloudflare Email Routing | 0 | Forwards | Not natively | **Nameservers must move to Cloudflare** | Changes how the whole domain is managed |
| Zoho Mail Forever Free | 0 | Real mailbox | Yes | MX, SPF, DKIM | Web and Zoho apps only (no IMAP/POP), availability depends on region |
| GoDaddy email | Paid | Mailbox | Yes | n/a | Costs money, so excluded |

## Recommendation: ImprovMX Free + Gmail "Send mail as"

- Zero cost, and no nameserver move, so the working GitHub Pages setup is not touched.
- You read and reply from the Gmail you already use, and replies show `you@salahed.com`.
- Reversible: delete three DNS records.
- Fallback if you want a separate mailbox: Zoho Free, accepting the no-IMAP limit.

Suggested address: `hello@salahed.com`. Add SPF (`v=spf1 include:spf.improvmx.com include:_spf.google.com ~all`)
and, when sending through Gmail, check results with a test message to an outside account.

## Activation steps (needs your approval; I will not do these unattended)

1. Create the ImprovMX account with your own email, add `salahed.com` and alias `hello`.
2. At GoDaddy DNS add the MX and TXT records ImprovMX shows. Leave the A/AAAA/CNAME records alone.
3. Send a test message from another account; confirm it arrives.
4. Set up Gmail "Send mail as" for the alias, send a test back, confirm it arrives and is not in spam.
5. Only then set `contact.email` and `contact.email_confirmed: true` in `content/site.json` and push. The
   build then publishes the address and `/.well-known/security.txt`.

Sources (checked 2026-12-20): [comparison of ImprovMX, Cloudflare and Zoho](https://www.yuurrific.com/indie-hacking/improvmx-vs-cloudflare-vs-zoho),
[Free Custom Domain Email: 5 Options & Real Limits](https://mailafiniti.com/blog/free-custom-domain-email).
Verify each provider's current limits on its own pricing page before signing up.
