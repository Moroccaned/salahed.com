# Professional email for salahed.com

Status: **nothing is activated.** The site publishes no email address until one is proven to deliver
(see HOSTING.md, "Contact").

## What the domain has today (checked 2026-12-20)

GoDaddy holds the zone. Web: four GitHub Pages A records and `www` → `moroccaned.github.io`. Mail:
**no MX records**, so mail to any @salahed.com address bounces today. There **is** a DMARC record,
`_dmarc` → `v=DMARC1; p=quarantine; ...` (GoDaddy's default). It matters: any mail sent as
@salahed.com that is not authenticated *for salahed.com* (aligned SPF or DKIM) is likely to land in spam.

## The requirement

Free, receives **and** sends as hello@salahed.com, and the mail it sends must pass DMARC for
salahed.com (DKIM signed with d=salahed.com), or replies will go to spam.

| Option | Receive | Send as hello@ that passes DMARC | Cost | Catch |
|---|---|---|---|---|
| **A. Zoho Mail Forever Free** | Real mailbox | Yes: Zoho's own SMTP, DKIM for salahed.com | 0 | Web and Zoho mobile app only (no IMAP/POP), a separate inbox from Gmail, free plan offered only in some regions |
| **B. ImprovMX Free + Brevo Free + Gmail** | Forwarded to Gmail | Yes: Gmail "Send mail as" through Brevo's SMTP relay, DKIM for salahed.com | 0 | Two extra accounts; Brevo is a bulk-mail service (300/day free) used here for one-to-one mail |
| ImprovMX Free + Gmail's own SMTP *(the previous recommendation)* | Forwarded to Gmail | **No.** ImprovMX Free sends nothing; Gmail's SMTP signs as gmail.com, which fails DMARC for salahed.com | 0 | Replies likely land in spam under `p=quarantine` |
| Cloudflare Email Routing | Forwarded | No | 0 | Needs the nameservers moved to Cloudflare |
| GoDaddy / Microsoft 365 / Google Workspace | Mailbox | Yes | Paid | Costs money |

Sources: ImprovMX's [sending and receiving limits](https://www.improvmx.com/guides/sending-receiving-limits/)
(free plan: receive 500/day, send 0); Zoho's [pricing sheet](https://www.zoho.com/mail/images/mail-pricing-usd.pdf)
(Forever Free: up to 5 users, 5 GB each, web and mobile apps, no IMAP/POP/ActiveSync); Brevo's
[free SMTP](https://www.brevo.com/free-smtp-server) (300 emails a day); Google's
[DMARC troubleshooting](https://support.google.com/a/answer/10032578) (the From domain must align with SPF or DKIM).
Check each provider's live pricing page at signup; free tiers change.

## Recommendation: A, Zoho Mail Forever Free

One provider, a real mailbox, and mail that is authenticated for salahed.com end to end. The cost is
a second inbox (Zoho's app, not Gmail). If reading everything in Gmail matters more, choose B.

### Activation (needs the owner: account creation and DNS)

1. Sign up at Zoho Mail with the Forever Free plan, add `salahed.com`, verify it with the TXT record Zoho shows,
   and create `hello@salahed.com`. If the free plan is not offered in your region, stop and use B.
2. At GoDaddy add exactly the records Zoho's console shows (EU data centre values differ from US ones):
   three MX records, one SPF TXT on `@` (`v=spf1 include:<zoho value> ~all`), one DKIM TXT. Leave the A, CNAME,
   `_dmarc` and `_domainconnect` records alone.
3. From another account, send a message to hello@ and confirm it arrives. Reply from hello@ to a Gmail address;
   in Gmail "Show original" must say `DKIM: PASS` and `DMARC: PASS` for salahed.com.
4. Only then set `contact.email` to `hello@salahed.com` and `contact.email_confirmed` to `true` in
   `content/site.json` and push. The build then publishes the address and `/.well-known/security.txt`.

Removing it later: delete the MX, SPF and DKIM records and set `contact.email_confirmed` back to `false`.
