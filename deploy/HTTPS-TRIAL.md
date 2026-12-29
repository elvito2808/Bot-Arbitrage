# F08 private HTTPS and owner MFA (F09-A installation)
 
The dashboard stays on VPS loopback 127.0.0.1:8765; public TCP 443 belongs
to Xray and is not changed. DNS-01 proves domain control without a public
dashboard listener. The client maps bot.elvito.site to its own loopback
and forwards local 443 using a trusted SSH session. No public A/AAAA DNS
record or Cloudflare Access subscription is needed for this private route.

## Upgrade
Use a clean detached checkout of the exact reviewed F08 commit in
`/root/Bot-Arbitrage-web-trial`. Run as root:
`bash deploy/upgrade-f08-trial.sh "$(git rev-parse HEAD)"`.
Only the previously installed F09-A SHA is accepted. A separate unprivileged
builder downloads dependency wheels and npm cache, builds and seals a new
slot. The offline systemd test gate must pass. Use the existing web panel
to Safe Stop each worker and disable boot intent before activation. Stop
and reconcile using the CLI if a worker cannot stop cleanly; do not
force-kill. Type ACTIVATE at the prompt only after verifying workers stopped.
A root-only verified backup precedes the code switch. No worker starts
automatically. Existing Dry-Run guard remains installed. A missing
/etc/metis-bot/approved-mode is the expected disarmed state from F09-A;
never create the marker to satisfy the upgrade preflight. Conflicting
approvals or non-Dry-Run configuration are rejected.

When prompted, enter the existing admin password in the SSH terminal, add
the displayed setup key manually to a time-based authenticator on the
owner's phone, and enter the current six-digit code. Do not send the setup
key/password/code to chat, Git, screenshots, logs or other people. Wait for
the next code before logging in. All previous sessions are revoked.
The web service requires MFA and refuses pre-F08 rollback code. For a failed
enrollment (after the release switch), run from /opt/bot-arbitrage-web:
 
    runuser -u bot-dashboard -- .web-venv/bin/python -EsB -m web.backend.admin /var/lib/bot-dashboard --enroll-mfa
    systemctl start bot-dashboard-control.socket web-dashboard.service
    systemctl start metis-telegram.socket metis-telegram.service

Recovery of a lost authenticator uses the same local-only command with
`--replace-mfa`, the existing owner password and a fresh authenticator.
Stop the web service first. All sessions are revoked. Seed and password
digest live in owner-only SQLite; backup copies are root-only but not
encrypted at rest. Do not share or export this state. MFA is time-based,
not phishing-resistant. The server and authenticator clocks must agree.

## Owner-approved session policy (2026-12-29)

Successful password + authenticator login authorizes protected dashboard
operations for that valid authenticated session. There is no separate
five-minute verification window and no Verify form. Existing idle and
absolute session expiry, logout/revocation, MFA enrollment/recovery,
TOTP replay prevention, login rate limits, secure cookies, Origin and
CSRF checks remain unchanged. The older /auth/reauth endpoint remains
compatible with the installed F10 proxy, but no operation requires it.
All broker action restrictions, explicit confirmations, revision checks,
audit, local-only Normal authorization and the hard Dry-Run guard remain.


## HTTPS
On Ubuntu install Certbot from the package manager:
 
    apt update && apt install -y certbot
    certbot certonly --manual --preferred-challenges dns -d bot.elvito.site

Use your own email if requested; read the terms. In Cloudflare, zone
elvito.site → DNS → Records → Add record → TXT, name
`_acme-challenge.bot`, content exactly as Certbot requests, TTL Auto.
Wait for DNS propagation before pressing Enter in Certbot. Do not add a
public A/AAAA pointing to the VPS dashboard. If a record exists for bot,
review it separately rather than overwriting it blindly.

After certificate issuance, in the reviewed checkout:
 
    bash deploy/enable-trial-https.sh

This applies a separate web-dashboard-only systemd drop-in, loads the
certificate and private key with systemd credentials, restarts web only,
verifies trusted TLS and unauthenticated API rejection, and restores the
prior web configuration if verification fails. No public port or Xray change.
 
On Windows, open Notepad as Administrator, open
`C:\Windows\System32\drivers\etc\hosts` (All files), add:
 
    127.0.0.1 bot.elvito.site

Close the old SSH forward, then in PowerShell keep this process open:
 
    ssh -o ExitOnForwardFailure=yes -N -L 127.0.0.1:443:127.0.0.1:8765 root@169.40.32.97
 
Open https://bot.elvito.site. The SSH session is intentionally silent.
Check valid certificate, login with password plus new authenticator code,
Security panel, logout, and Dry-Run only. Never bypass a TLS warning.
Other devices without a configured local mapping and tunnel cannot use
this endpoint, by design. Manual certificate renewal requires repeating
the Certbot command with new TXT and restarting web-dashboard.service
after renewal. Never allow the certificate to expire. 
