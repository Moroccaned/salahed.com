# How salahed.com is maintained

Eddyvora maintains this site on its own. Nobody needs to copy patches or hand over tokens for routine work.

```
Eddyvora task (project "salahed")
  agent edits a task branch in a network-less sandbox
  supervisor secret-scans and commits, runs the official tests itself
  a different model reviews; only an approving review can merge
        │ merge into main of Eddyvora's copy (/var/lib/eddyvora/projects/salahed/repo.git)
        ▼
salahed-publish (systemd timer, every 2 min, user salahedpub)
  fast-forward only, never forced; refuses anything that looks like a secret
        │ git push with a deploy key that can write to this repository only
        ▼
GitHub main ──▶ Actions: build tests, real-browser check, release build ──▶ GitHub Pages ──▶ salahed.com
        │                                                   (nothing is published unless all pass)
        ▼
salahed-sync (every 2 min, user eddyvora, no credentials)
  fast-forwards Eddyvora's copy when main moved on GitHub (an edit made directly on GitHub),
  and reports each publish, refusal or divergence to Eddyvora as a notification.
```

## Credentials

| What | Where | Who can use it |
|---|---|---|
| Deploy key (ed25519, write) | `/var/lib/salahed-publish/.ssh/deploy_key` on the Eddyvora server, mode 0600 | Only the `salahedpub` system user. Eddyvora's service user and its sandboxes cannot read it (checked). |
| Its scope on GitHub | Settings → Deploy keys of **this repository only** | It cannot touch any other repository or the account. |
| Eddyvora's read access | Public HTTPS clone | No credential at all. |

The publisher's scripts are root-owned (`/usr/local/lib/salahed-publish/`), so Eddyvora cannot change what
the key is used for. The publisher works in its own mirror with hooks disabled, and reads Eddyvora's
repository read-only (one traverse-only ACL on `/var/lib/eddyvora`).

**Revoke:** delete the key in GitHub → Settings → Deploy keys. **Pause:** `systemctl stop salahed-publish.timer`.
**Rotate:** delete `/var/lib/salahed-publish/.ssh/deploy_key*`, run `ssh-keygen` as `salahedpub`, add the new public key.

## Guard rails

- Eddyvora's project policy allows merging into `main` for this project only, and only after passing tests
  and an approving independent review. Every other project keeps its own rules.
- `main` on GitHub refuses force-pushes and deletion (repository ruleset), including from the deploy key.
- GitHub Actions re-runs the tests and the real-browser check before anything reaches GitHub Pages.
- A daily workflow (`monitor.yml`) checks DNS, HTTPS and redirects and opens an issue if something breaks.
- Divergence (edits on both sides) is never resolved automatically: nothing is pushed and Eddyvora is told.

## Making a change yourself

Edit on GitHub or push from your PC as usual. Within two minutes the sync job brings it into Eddyvora's copy,
so its next task starts from your version.

## What still needs the owner

DNS, email activation (see EMAIL.md), creating accounts, anything paid, and adding or replacing the deploy key.
