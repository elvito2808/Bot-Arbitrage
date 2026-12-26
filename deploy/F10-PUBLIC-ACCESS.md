# F10: public hostname, owner-only authenticated access

Deployment-only change. The installed F08 release, MFA, CSRF, secure cookies,
Dry-Run guard, current worker state, SSH and Xray listener stay unchanged.
Cloudflare Free proxy is used without Zero Trust/Access or extra user login.
Visitors can use a changing VPN IP. This is internet-facing, not a private
network: the login page is reachable; data and controls require app MFA.
Do not enable Normal mode.

## Stage the origin on the VPS

In a clean reviewed checkout, run as root:

    bash deploy/install-public-f10.sh

The independent Nginx listener uses TCP 8443, valid Let's Encrypt TLS, and
verified TLS to the existing loopback HTTPS app. A dedicated nftables input
chain drops all non-Cloudflare traffic to TCP 8443 (except loopback); no
existing chains, ports, services or firewall policies are replaced. If an
existing firewall denies 8443, this script does not override it. The origin
accepts only a locally generated shared secret, in addition to the firewall.
Local smoke tests must pass before enabling the unit. Do not share the secret,
dump Nginx config, or publish screenshots containing the secret.

## Cloudflare dashboard (zone elvito.site)

Use the exact hostname condition `http.host eq "bot.elvito.site"` on each rule.

1. Rules → Transform Rules → Modify Request Header: set static header
   `X-Bot-Origin-Verify` to the value shown **privately** by
   `sudo cat /etc/bot-dashboard-public/origin-key` on the VPS. Set (overwrite),
   not append. Never paste the value into chat. Do not use a response rule.
2. Rules → Origin Rules: destination port override 8443. No hostname override.
3. SSL/TLS: Full (strict); use a hostname-scoped configuration rule if other
   origins would be affected. Ensure Universal SSL is active and includes bot.
   Set an HTTP→HTTPS redirect for this hostname, preserving path/query.
4. Rules → Cache Rules: bypass cache for this exact hostname. Do not configure
   caching of private responses or cookies. Do not add geography/IP filters.
5. DNS → Records: add or review A `bot` → `169.40.32.97`, Proxied (orange),
   TTL Auto. No conflicting AAAA or CNAME. Do not change unrelated records.
   Apply DNS last, after all preceding controls are in place.

## Verify from a device without the SSH tunnel

Open https://bot.elvito.site in a private browser window on mobile. Check
trusted HTTPS, login with password and 2FA, four workers, and logout. Verify
unauthenticated /api/v1/workers returns 401. On a client without a hosts
override, test that the direct IP origin is unreachable (port 8443).
An existing Cloudflare-side firewall or VPS provider firewall can still
prevent connectivity; never open all ports to troubleshoot. Windows: remove
only the local hosts entry for bot.elvito.site and close the old tunnel once
mobile tests pass. Restore them for emergency owner access as needed.

## Operations

Public proxy emergency stop: `systemctl disable --now bot-dashboard-public-proxy.service`.
Private SSH route stays usable; firewall table remains in place. Never disable
the dedicated firewall while public proxy runs. Existing app-wide attempt
limits still apply; a distributed attack may cause a temporary owner lockout.
The proxy additionally throttles login/reauth requests per Cloudflare-reported
visitor IP (shared VPN users may temporarily receive HTTP 429). No permanent
visitor IP allowlist or country blocking. No extra authentication prompt.
Only the root owner can update the origin header key; coordinate both sides.

Monitor current Cloudflare IPv4 ranges and refresh the root-only configuration
and dedicated firewall in a future reviewed maintenance step. Old allowlists can
cause connectivity loss when Cloudflare changes ranges. The secret is defense
in depth, not a replacement for MFA. Do not expose port 8765.

Renew the existing manual DNS-01 certificate before 2027-03-24; after renewal,
restart web-dashboard.service to reload credentials and then restart the public
proxy. Verify both private and public trusted TLS. No automatic renewal is
configured by F10.
