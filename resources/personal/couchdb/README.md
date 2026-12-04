# CouchDB

Single-node Apache CouchDB, used as the sync backend for the [obsidian-livesync](https://github.com/vrtmrz/obsidian-livesync)
community plugin (self-hosted alternative to Obsidian's paid Sync service).

## Breakdown of Files

| File | Description |
| :--- | :--- |
| [manifest.yaml](manifest.yaml) | PVC (`longhorn-single-replica`, 10Gi), `ConfigMap` with the `local.ini` overrides LiveSync needs (CORS, single-node, request-size limits), `Deployment` running `couchdb:3`, and `Service` on port 5984. |
| [ingressroute.yaml](ingressroute.yaml) | Traefik `IngressRoute` for `couchdb.vmd1.homelab`. |
| [secrets.sops.yaml](secrets.sops.yaml) | `COUCHDB_USER`/`COUCHDB_PASSWORD` admin credentials, sops-encrypted. |

## Design decisions

- **Tailnet only, no SSO in front**: the route carries `tailnet-only` ([proxy/traefik](../../proxy/traefik/README.md)) but no `oauth2-proxy` — the LiveSync plugin authenticates directly to CouchDB with HTTP basic auth, and a forward-auth gate would just block every sync request instead of browser logins. This is a personal notes vault with one admin user, so basic auth over the tailnet is the whole auth story; LiveSync's own end-to-end encryption passphrase protects the document bodies even from this server.
- **Single replica, `Recreate` strategy**: one PVC (`ReadWriteOnce`), one CouchDB node. No clustering — not worth the complexity for a single-user vault.
- **Pinned to `topology.kubernetes.io/zone: uk-home`** (`hades-01`/`hades-02`), same as `home-assistant`/`mqtt`/`uptime-kuma`: this is personal data, kept at home rather than drifting onto an edge/cloud node. `hades-01` is the tighter of the two on memory (control plane, ~74% requested at last check); `hades-02` has far more headroom when it's up.
- **`local.ini` via an `initContainer`, not a direct ConfigMap mount**: the image loads every file under `local.d/` on top of its defaults. Settings come straight from [LiveSync's own server setup guide](https://github.com/vrtmrz/obsidian-livesync/blob/main/docs/setup_own_server.md): `single_node=true`, CORS enabled for the `app://obsidian.md` / `capacitor://localhost` origins the desktop and mobile clients use, and `max_http_request_size` raised well past the default so large attachments don't get rejected mid-sync. The `init-config` container copies the ini from the `ConfigMap` into the `couchdb-local-d` `emptyDir` that's actually mounted at `/opt/couchdb/etc/local.d`: a `ConfigMap` volume is always read-only, and the image's own entrypoint runs `find /opt/couchdb ! (-user couchdb) -exec chown couchdb ...` on every boot, which fails outright (and aborts under `set -e`) the moment it hits a read-only file in that tree.
- **`require_valid_user_except_for_up = true`**: without it, the Deployment's own `readinessProbe` (`GET /_up`, no credentials) gets `401` under `require_valid_user = true` and the pod never goes Ready even though CouchDB itself is fine. This setting carves out just `/_up` from that requirement.
- **Namespace allows root / writable rootfs**: same as `vaultwarden` and `uptime-kuma` — the upstream image chowns `/opt/couchdb/data` as root on first start, so `pod-security.kubernetes.io/enforce: baseline` plus `policy.vmd1.homelab/allow-root` is the realistic floor rather than fighting the image.
- **Longhorn backups, not CouchDB replication**: the PVC rides the same hourly/daily/weekly Longhorn `RecurringJob`s as every other `longhorn-single-replica` volume ([operators/longhorn](../../operators/longhorn)); no extra backup job was added here.

## Network policy

`netpol-baseline` only: default-deny plus Traefik/monitoring ingress on 5984. No egress component — CouchDB never calls out, it only serves the LiveSync plugin.

## Client setup (not part of this cluster)

On each device: install the **Self-hosted LiveSync** community plugin in Obsidian, point it at `https://couchdb.vmd1.homelab/<db-name>` with the admin credentials above, set an end-to-end-encryption passphrase, then use the plugin's "Check" + "Initialize database" to create the remote DB before the first sync. Needs Tailscale connected; the route refuses any client that isn't on the tailnet.
