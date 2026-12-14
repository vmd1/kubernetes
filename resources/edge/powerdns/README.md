# PowerDNS Authoritative Server

PowerDNS is the authoritative DNS server on the ingress nodes. Each ingress node runs a secondary of a hidden primary in uk-home (see [Primary / secondary](#primary--secondary)). It steers clients (e.g. for `ingress.vmd1.homelab`) to the closest healthy edge node (UK, Europe or India) with LUA records.

## Breakdown of Files

| File | Description |
| :--- | :--- |
| [secondary.yaml](secondary.yaml) | DaemonSet `powerdns-secondary`, the public name servers. |
| [primary/](primary) | The hidden primary, the controllers that write to it, and their ServiceAccount ([rbac.yaml](primary/rbac.yaml)). |
| [lan-dns.yaml](lan-dns.yaml) | CoreDNS for tailnet-only LAN and event names. |
| [secrets.sops.yaml](secrets.sops.yaml) | SOPS-encrypted Secret `powerdns-secrets` holding `PDNS_API_KEY`, a random 64-character hex key. |
| [kustomization.yaml](kustomization.yaml) | Generates ConfigMap `powerdns-shadow-zones` from `shadow-zones/` (no name hash, so a zone edit does not restart the DNS pods). |
| [shadow-zones/](shadow-zones) | **Generated, do not edit:** the rrsets JSON the primary loads and the secondaries' `named.secondary.conf`. Rendered by [`dns/shadow/render.js`](../../../../dns/README.md#shadow-zones-for-tailnet-split-dns) from the DNSControl source. |

## Design Decisions

- **DaemonSet on ingress nodes**: the secondaries use `hostNetwork: true` to listen on port `53` and receive public traffic.
- **GeoIP routing**: LUA `ifurlup(..., pickclosest)` records return the closest healthy node, checked against `https://vmd1.homelab/health`. The database (`GeoLite2-City.mmdb`) is kept fresh by the [geoip-updater](../geoip-updater/README.md) DaemonSet in `/var/lib/geoip`; the pod mounts that directory read-only (the directory, not a `subPath`, because the updater replaces the file atomically).
- **Reload on update**: the `config-watcher` sidecar watches the database file and runs `pdns_control reload` when it changes (pdns keeps the old file mapped until then).
- **No zone transfers from outside**: the secondaries allow AXFR from localhost only.
- **No version disclosure**: `PDNS_version_string=anonymous` makes `version.bind`/`version.pdns` queries return REFUSED.


## Primary / secondary

One writer, many readers. The **primary** (`primary/`, Deployment `powerdns-primary`) is a regular pod on the hades (uk-home) nodes behind the ClusterIP Service `powerdns-primary`; it is hidden (never in the delegation) and stores every zone in the `pdns` database on the shared CNPG cluster `pg-cluster` (database `pdns`, role `pdns`, declared in [operators/cnpg](../../operators/cnpg)). The **secondaries** (`secondary.yaml`, DaemonSet `powerdns-secondary`, hostNetwork on :53) serve the zones to the world and pull them from the primary by AXFR.

| Piece | What it does |
| :--- | :--- |
| `primary/primary.yaml` | The primary: pdns (`gpgsql`, API on :8081 for in-cluster callers only) plus the `loader` sidecar. |
| `primary/loader/loader.py` | Every 30 s makes each `shadow-zones/*.rrsets.json` zone on the primary equal to git (create, or one PATCH when the file's hash changed; zones with no file are never touched). The SOA serial is the primary's (`soa-edit-api`), so it only moves when content does. |
| `primary/ingress-sync.yaml`, `loader/ingress_sync.py` | Writes `ingress.vmd1.homelab` from the nodes' `node.vmd1.homelab/public-ip` and zone labels, as LUA records (`ifurlup(..., pickclosest)`: apex = cloud nodes then the uk-home backups, one per topology zone, one A per node). NS are `ns1`-`ns4.vmd1.homelab` (see [dns/README.md](../../../../dns/README.md#name-servers-for-ingressvmd1dev)). |
| `secondary.yaml` | `bind` backend, `type slave`; zone list from the generated `named.secondary.conf`. The master is the primary Service's address, which kubelet puts in the pod's environment (`POWERDNS_PRIMARY_SERVICE_HOST`): nothing in git names a node or an IP. Zone files persist in `/var/lib/powerdns/secondary`; the `geoip` backend is loaded (no zones of its own) because LUA `pickclosest` needs it. |

- **Nothing is hand-edited on the primary.** Zones come from git (`dns/shadow/render.js` -> loader) or from a controller (ingress-sync) through the API. A zone you create by hand with `pdnsutil`/the API stays until you delete it, and the loader leaves it alone.
- **No NOTIFY.** The primary is a pod: its NOTIFYs would carry a pod address that is not the secondaries' configured master, and PowerDNS refuses them (tested). Instead the zones' SOA `refresh`/`retry` are 30 s (`SOA_TIMERS` in `render.js`), so an edit reaches every secondary within about 30 s plus the loader's 30 s pass. Changing the timers of an existing zone needs the zone recreated (the loader never rewrites a SOA); new zones get them at creation.
- **A node needs the label.** `powerdns-secondary` runs only on ingress nodes labelled `dns.vmd1.homelab/mode=secondary` (set in [node-labels](../../node-labels)). A new ingress node without it serves no DNS.
- **Known difference**: one `vmd1.homelab` TXT rrset has records with two TTLs in dnscontrol (3600 and 300). An API rrset has one TTL, so the primary serves it at 300 (the lowest); `render.js` prints a `note:` for it. Equalise it in `dns/domains/vmd1.homelab.js` if that matters (it also changes Cloudflare).
- **Failure modes**: the primary down (or the database): secondaries keep answering from their zone files and retry; nothing public breaks, edits just stop propagating. A secondary that cannot reach the Service (e.g. flannel over a stalled `tailscale0`) keeps what it has.

## ts.int (tailnet names)

`<name>.dev.ts.int.vmd1.homelab` is a tailnet device (any physical device or server: servers, laptops, phones, TVs) `<name>.lab.ts.int.vmd1.homelab` a device tagged `tag:k3s` (the cluster nodes; they are under `.dev` as well), and `<name>.srv.ts.int.vmd1.homelab` a service (`k8s-api` is the kubectl proxy's Tailscale Service address, `lan-dns` the LAN resolver). They resolve **publicly** (to `100.x` addresses, unroutable without the tailnet): `ts.int.vmd1.homelab` is delegated to ns1-ns4 in [dns/domains/vmd1.homelab.js](../../../../dns/domains/vmd1.homelab.js).

**Nothing is edited by hand.** `powerdns-tsint-sync` ([primary/tsint-sync.yaml](primary/tsint-sync.yaml), [loader/tsint_sync.py](primary/loader/tsint_sync.py)) rebuilds the zone every 30 s from three sources; for one name the first wins:

1. **The cluster:** every node's InternalIP (its tailnet address) as `<node>.dev`, every Tailscale-class Service's published address as `<service>.srv` (so `lan-dns.srv` appears by itself).
2. **The tailnet inventory:** every device and every Tailscale Service from the Tailscale API (`<MagicDNS name>.dev`, `<MagicDNS name>.lab` for `tag:k3s` devices, `<svc>.srv`; the tag list is `LAB_TAGS` in `tailnet-inventory.yaml`'s environment), published as ConfigMap `powerdns/tailnet-inventory` by the `tailnet-inventory` controller in the `tailscale` namespace ([vpn/tailscale/tailnet-inventory.yaml](../../vpn/tailscale/tailnet-inventory.yaml)). It reuses the Tailscale operator's OAuth client (`operator-oauth`), so there is no second key; the PowerDNS key stays in this namespace and the OAuth client in that one, and only the ConfigMap crosses. The operator's proxy pods (`tag:k8s-operator`, `tag:k8s-apiserver`) are not listed as devices.
3. **Static extras** in `tsInt` in [dns/shadow/config.json](../../../../dns/shadow/config.json): only what neither knows (the subnet router, which is a `tag:k8s-operator` device).

A device's name is its MagicDNS name, so renaming it in the admin console renames its record (the phone is `samsung-sm-s711b` until it is renamed, e.g. to `s23-fe`); a new device appears within about two minutes (inventory every 60 s, then the sync). The inventory is never published empty: if the Tailscale API fails, the last list stays. Check: `dig <device>.dev.ts.int.vmd1.homelab`.

## LAN names (`<name>.dev.lan.int.vmd1.homelab`, tailnet only)

`lan-dns.yaml`: a CoreDNS pinned to uk-home that rewrites `<name>.dev.lan.int.vmd1.homelab` to `<name>.lan` and forwards to the uk-home router (`XXX.XXX.XXX.XXX`, which owns the `.lan` names), then rewrites the answer back. It is published on the tailnet as `lan-dns` by the Tailscale operator (Service `lan-dns`, tag `tag:k8s-operator`) and is **not** in public DNS. Manual steps, after merge:

1. Find its tailnet IP (`tailscale status | grep lan-dns`, or `kubectl -n powerdns get svc lan-dns`).
2. Tailscale split DNS entry `lan.int.vmd1.homelab` -> that IP (admin console, DNS).
3. ACL: members need `tag:k8s-operator:53` (not in `tailscale/policy.hujson`; left for review). LAN addresses (`XXX.XXX.XXX.XXX/16`) only answer if the uk-home subnet router advertises them (it advertises no routes today).

Check: `dig <host>.dev.lan.int.vmd1.homelab @<lan-dns tailnet ip>` returns what `dig <host>.lan @XXX.XXX.XXX.XXX` returns.

### QE Comp names (`qerobotics.co.uk`, tailnet only)

The same CoreDNS also serves the zone `qerobotics.co.uk` (Corefile block in `lan-dns.yaml`): the apex and every name below it answer `A XXX.XXX.XXX.XXX`, the tailnet address of the `qecomp-server-bridge` device, which forwards every port over WireGuard to qecomp-server. A tailnet client therefore reaches the event stack by its real hostnames (`tmtools.`, `auth.`, `s3.`, `comp.`, `mumble.`, ...) without being on the venue LAN. AAAA and other record types get an empty NOERROR answer; names outside the two zones are REFUSED. The address is hardcoded: if the bridge device's tailnet IP changes (`tailscale status | grep qecomp-server-bridge`), update it in `lan-dns.yaml`.

Manual step, after merge: Tailscale split DNS entry `qerobotics.co.uk` -> the `lan-dns` tailnet IP (admin console, DNS; `tailscale/split-dns.sh` does not manage this one; turn on **Use with exit node** there too). Clients without the entry keep resolving the public name (the Cloudflare answers). The bridge device is `tag:agent`, so the existing grant only lets `group:admin` reach it on tcp 22, 80, 443 and 5000: other members resolve the name but get no connection, and Mumble (64738) is not covered.

Check: `dig tmtools.qerobotics.co.uk @<lan-dns tailnet ip>` returns `XXX.XXX.XXX.XXX`; `curl -I https://tmtools.qerobotics.co.uk` from an admin device with the entry set reaches the server (the certificate is whatever the server serves).

## Shadow zones (tailnet split DNS)

Goal: attach the `tailnet-only` middleware ([proxy/traefik](../../proxy/traefik/README.md)) to a route and the service is reachable only with Tailscale on, with no per-service DNS change.

How: PowerDNS also serves a copy of each public zone. Tailscale split DNS (admin console, below) sends tailnet clients' queries for the four domains to the PowerDNS nodes' tailnet IPs. In that copy, every name that points at `ingress.vmd1.homelab` or any name below it (`*.ingress.vmd1.homelab`, e.g. `uk-home.ingress.vmd1.homelab`; a non-tailnet source keeps the original target) is a `LUA` record that looks at the source address: a tailnet source (`XXX.XXX.XXX.XXX/10`, `fd7a:115c:a1e0::/48`) gets `CNAME ts.ingress.vmd1.homelab.`, anyone else gets `CNAME ingress.vmd1.homelab.` (apex and names that share a name with MX/TXT get the equivalent `A` records, because a CNAME cannot sit there). `ts.ingress.vmd1.homelab` is its own zone: `ifurlup('https://vmd1.homelab/health', {hades-01, hades-02 tailnet IPs}, selector='all')`, so a dead node drops out within a health-check interval. Traefik then sees a `100.x` peer and `tailnet-only` lets the request through; with Tailscale off, the name resolves publicly through Cloudflare and `tailnet-only` returns 403.

- **Everything else is copied verbatim** (MX, TXT, SRV, Pages CNAMEs, plain A), so a tailnet client loses no record type. Names IGNOREd by dnscontrol are not in its output: `home.d-ingress.vmd1.homelab` and `home.locations.vmd1.homelab` (dynamic home WAN IP) are defined in the shadow zones like any other ingress name (tailnet source: `ts.ingress.vmd1.homelab`; anyone else: `uk-home.ingress.vmd1.homelab`), and records that reference them are repointed at `uk-home.ingress.vmd1.homelab` the same way. Names queried directly inside `ingress.vmd1.homelab` are answered by the `ingress.vmd1.homelab` zone; the rest (`_acme-challenge`, Cloudflare DKIM, `gcse-results`) are listed in `dns/shadow/config.json` `allowMissing` with the reason.
- **Source address**: PowerDNS' Lua `netmask()` uses the query's source, or the EDNS client subnet when present (`PDNS_edns_subnet_processing=yes`). Tailscale's resolver sends no ECS. Spoofing a tailnet ECS from the public internet only returns tailnet IPs, which are unroutable without the tailnet. Answers differ per client and PowerDNS does not serve them from its packet cache (checked by alternating tailnet and non-tailnet queries on one name).
- **Most specific zone wins**: `ingress.vmd1.homelab` and `ts.ingress.vmd1.homelab` are hosted here as their own zones, so they never fall into the `vmd1.homelab` shadow zone's `*` wildcard (without them it would loop). The `ingress`/`*.ingress` NS delegations are therefore omitted from the shadow `vmd1.homelab`.
- **Updates**: the primary's loader applies an edited zone within about 30 s and the secondaries pull it; no restart.

### Enabling split DNS (manual, Tailscale admin console)

Nothing changes for any client until this is done, and removing it is the rollback.

1. **ACL first.** Split DNS is tailnet-wide and the queries go over the tailnet, so every member's devices must be allowed to reach the nameservers, and then the nodes' web ports (otherwise `vmd1.homelab` resolves to a tailnet IP they cannot connect to). Today only `john.doe@example.com` has `ip: *` to everything and `group:admin` only has `tag:servers:22`. Suggested grant for `tailscale/policy.hujson` (these ports are already public on the ingress nodes):
   ```
   {
     "src": ["autogroup:member"],
     "dst": ["tag:k3s"],
     "ip":  ["53", "80", "443", "853", "8448"],
   },
   ```
2. **Split DNS entries** for `vmd1.homelab`, `vmd1.homelab`, `vmd1.homelab` and `vmd1.homelab`, each with the nameservers `XXX.XXX.XXX.XXX` (hera-01), `XXX.XXX.XXX.XXX` (hera-02) and `XXX.XXX.XXX.XXX` (ares-02; the most stable ingress node by NotReady time, ares-01 flapped during the rollout). The admin console takes one IP per entry, so use the script, which sets all three, with **Use with exit node** on, through the API: [`tailscale/split-dns.sh`](../../../../tailscale/README.md#split-dns-not-part-of-the-policy-file) (`--domains vmd1.homelab` first, `--remove` to roll back). It checks every nameserver answers before changing anything.
3. Clients need **Use Tailscale DNS settings** on. Browsers using their own secure DNS (DoH) bypass it and will hit `tailnet-only` as a non-tailnet client; turn that off or select the system resolver.
4. The cluster nodes must not accept Tailscale DNS, or they (and pods, through CoreDNS) would get tailnet answers too. Done: all 8 nodes run `tailscale set --accept-dns=false` (see [docs/host-config.md](../../../../docs/host-config.md), including the CoreDNS restart gotcha). cert-manager's self-check also uses `XXX.XXX.XXX.XXX`/`XXX.XXX.XXX.XXX` explicitly.
5. The ACL grant for `autogroup:member` to `tag:k3s` (53, 80, 443, 853, 8448) is in `tailscale/policy.hujson`.

Verify from a tailnet device: `dig app.vmd1.homelab` returns `ts.ingress.vmd1.homelab` and `100.x` addresses, and `curl -I https://<service>` works; with Tailscale off the same name resolves to Cloudflare and a `tailnet-only` route answers 403.

### Adding or removing a tailnet-only service

Add `- {name: tailnet-only, namespace: traefik}` to the route's `middlewares` (and remove it to make the service public again). No DNS change. After editing `dns/domains/*.js` or `dns/shadow/config.json`, run `node dns/shadow/render.js` and commit the generated `shadow-zones/` (CI fails otherwise).

## Dependencies

- **GeoIP Database**: the [geoip-updater](../geoip-updater/README.md) DaemonSet (namespace `geoip`, all nodes) provides `/var/lib/geoip/GeoLite2-City.mmdb`. The `wait-geoip-db` init container waits up to 10 minutes for it, then falls back to the old per-node cache. The MaxMind credentials live in `geoip/maxmind-credentials`; this namespace has no MaxMind secret any more.
- **Edge Health Checks**: Relies on `https://vmd1.homelab/health` availability for DNS-level failovers.

## Services & Routers

- **Ports**: Exposes port `53` (TCP/UDP) directly on the host interface (`hostNetwork: true`).
- **API**: only the primary's API (`:8081`, in-cluster callers) is used. The key is in the SOPS Secret `powerdns-secrets`. To rotate it, generate a new one (`openssl rand -hex 32`), put it in `secrets.sops.yaml` with `sops`, merge, then restart the pods that read it (`kubectl -n powerdns rollout restart deploy/powerdns-primary deploy/powerdns-ingress-sync deploy/powerdns-tsint-sync`), as they only read it at start.

## Storage

- **GeoIP database**: hostPath `/var/lib/geoip` (written by the geoip-updater). The old `/var/lib/powerdns/geoip` cache is mounted read-only by the init container as a last-resort fallback.
- **Zone files**: each secondary keeps its transferred zones in `/var/lib/powerdns/secondary`, so it answers after a restart even if the primary is unreachable.

## Constraints & Scheduling

- **Node selectors**: `node-role.kubernetes.io/ingress=true` and `dns.vmd1.homelab/mode=secondary`.
- **Tolerations**: all taints, so DNS keeps running during node maintenance.
- **Resources** (pdns container): requests `50m` CPU, `64Mi`; limits `200m`, `256Mi`.
