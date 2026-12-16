# Home Assistant

Home Assistant is a home automation platform running locally in the cluster. It integrates smart home components and runs a file manager sidecar to permit direct configuration edits.

## Breakdown of Files

| File | Description |
| :--- | :--- |
| [manifest.yaml](manifest.yaml) | Defines the namespace, deployment running `home-assistant` (with a `filebrowser` sidecar container), PVC, services, and two Traefik `IngressRoute` records. |
| [migrate.ps1](migrate.ps1) | A PowerShell migration script that waits for the seed pod, copies local configuration data via `kubectl cp` into the cluster PVC, and then scales up the Home Assistant deployment. |

| [config-sync.yaml](config-sync.yaml) | Nightly CronJob that snapshots the non-secret config to git (see [Config sync to git](#config-sync-to-git)). |
| [config-sync/](config-sync/) | The sync script, the allowlisting snapshot script and GitHub's pinned host keys. |
| [config-sync-secret.sops.yaml](config-sync-secret.sops.yaml) | SOPS-encrypted SSH deploy key with write access to `vmd1-lab/home-assistant` only. |

## Design Decisions

- **Host Network Mode**: Runs with `hostNetwork: true` and `dnsPolicy: ClusterFirstWithHostNet`. This is crucial for local mDNS/SSDP smart home device auto-discovery (e.g. LIFX, Apple HomeKit, Google Cast) which relies on broadcast domains.
- **Embedded File Browser Sidecar**: Integrates a `filebrowser/filebrowser` container in the same pod sharing the `/config` mount. This permits secure browser-based edits of YAML configurations without needing terminal access.
- **SSO Gate on Editor**: The File Browser management dashboard (`edit-home.vmd1.homelab`) is gated behind oauth2-proxy (Authelia).
- **Tailnet only**: the route has the `tailnet-only` middleware first ([proxy/traefik](../../proxy/traefik/README.md)), so it is reachable only with Tailscale on; everyone else gets the branded 403. Applies to `edit-home.vmd1.homelab` and `matter.vmd1.homelab`. `home.vmd1.homelab` uses `tailnet-or-lan`, which also admits the uk-home LAN (`XXX.XXX.XXX.XXX/16`); remote clients need Tailscale.
- **Sign-in through Authelia**: the dashboard (`home.vmd1.homelab`) uses the `hass-oidc-auth` custom component (see [Single Sign-On](#single-sign-on-authelia)). The old LLDAP command-line auth provider was removed.
- **Filebrowser Auth**: the filebrowser sidecar runs without `--noauth` (the flag only matters when its database is first created, and the existing database already requires a login). It is reachable on the host network of the uk-home node as well as through `edit-home.vmd1.homelab` (behind oauth2-proxy), so its own login stays enabled.


## Dependencies

- **Local Discovery Network**: Requires binding directly to host network interface card on home node.
- **oauth2-proxy**: Requires `oauth2-proxy-kmnet-uk` middleware inside the `oauth2-proxy` namespace to protect the config file editor route.

## Services & Routers

- **Kubernetes Services**:
  - `home-assistant` (ClusterIP, port `8123` routing to Home Assistant).
  - `home-assistant-filebrowser` (ClusterIP, port `80` routing to File Browser port `8082`).
- **Ingress Routes**:
  - `home.vmd1.homelab` routing to `home-assistant` on port `8123` (websecure).
  - `edit-home.vmd1.homelab` routing to `home-assistant-filebrowser` on port `80` (websecure), gated by oauth2-proxy (Authelia) middleware.

## Storage

- **PVC**: `home-assistant-pvc`
  - **Storage Class**: `longhorn-single-replica` (Longhorn replicated volume pinned locally).
  - **Size**: `10Gi`
  - **Mount Point**: Mounted to `/config` in both the `home-assistant` and the `filebrowser` sidecar containers.
  - **Data Persistence**: Holds all configuration state, integration caches, sqlite database history, and the File Browser database.

## Constraints & Scheduling

- **Deployment Strategy**: Enforces `Recreate` deployment strategy. This ensures that only a single instance of the Home Assistant pod runs at any time, preventing multi-pod writes/locks on the single-replica block volume.
- **Node Selectors**: Bound to `region: uk-home` nodes (`hades-01`) to reside on the physical home LAN interface for IoT device polling.
- **Network Capabilities**: Grants container permissions `NET_ADMIN` and `NET_RAW` to allow network utility access.
- **Resource Constraints**:
  - Request: `200m` CPU, `512Mi` RAM.
  - Limit: `1Gi` RAM (no CPU limit specified to allow quick startup spikes).

## Configs & Credentials

- Configurations are stored directly inside files on the persistent volume `/config` (e.g., `configuration.yaml`).
- Configured with Timezone `TZ: Europe/London`.

## Config sync to git

`config-sync` runs at 03:30 (Europe/London) and commits to the public repo `vmd1-lab/home-assistant` when something changed. It is **one-way**: edits made in that repo are overwritten. The repo is **public**, so whatever the job commits is published without review. It mounts `/config` read-only on the node Home Assistant runs on (the volume is `ReadWriteOnce`).

`config-sync/snapshot.py` copies only `configuration.yaml`, `integrations/` and the dashboards. Automations, scripts, scenes, blueprints, themes and registries are not synced. It writes nothing if an allowed file looks like it contains a secret. It is not a backup; Longhorn backs up the volume.

The snapshot is redacted, so it cannot be copied back as is. Names of Home Assistant people (plus any word listed one per line in `/config/.snapshot-redact`), rooms, domains, email, MAC and IPv4 addresses, serial numbers, device models and tracker, zone, notify and camera ids are replaced or blanked. `integrations/auth_oidc.yaml` and `shell_command.yaml` are left out. A name or model the rules do not know is not caught.

Run it now:

```bash
kubectl -n home-assistant create job --from=cronjob/config-sync config-sync-manual
```

## Integrations and config (on the `/config` volume, not in this repo)

State after the 2026-12-15 overhaul. Everything here lives on the PVC; this repo only holds the deployment.

- **In-cluster endpoints**: UniFi is reached at `unifi.unifi.svc.cluster.local:8443` and MQTT at `mosquitto.mqtt.svc.cluster.local:1883` (both are config-entry fields, so a VIP change does not break them). The old LAN addresses (`XXX.XXX.XXX.XXX`, `XXX.XXX.XXX.XXX`) are gone.
- **Removed**: the `ntfy` integration, the `rpi_power` entry, the RoboVac State helper, and the unused automations/scripts (never fired, or not fired before 2025-11-22). Nothing else depended on them.
- **Custom components kept**: `auth_oidc`, `browser_mod`, `dreo`, `googlefindmy`, `wiser`, `bambu_lab` (v3.0.0; the printer is added through the UI. The 3D Printer page uses our own cards built from its entities rather than the bundled `ha-bambulab-cards`) (v4.1.2; the 3.x line breaks on current HA because of the removed `via_device` parameter and the `LovelaceData` change, so keep it on 4.x; Wiser hub is at `XXX.XXX.XXX.XXX`). Components with no config entry (`auto_backup`, `bambu_lab`, `eufy_security`, `hildebrandglow_dcc`, `octopus_energy`, `robovac`, `technitiumdns`, `uptime_kuma`, `webrtc`) were moved out of `custom_components/`.
- **Backups**: Home Assistant's built-in scheduled backup (daily, 3 copies, encrypted) sits on the same volume; off-cluster copies come from Longhorn's `default` recurring-job group (hourly, daily and weekly to Backblaze B2). The old `auto_backup` automation was removed. Spotify was removed entirely (integrations, OAuth credential, automation, card). TP-Link, Ring, Samsung and Tuya may need the owner's own sign-in.
- **Dashboards**: one dashboard (`/lovelace`, plus the `map` strategy dashboard) in the [Rounded](https://community.home-assistant.io/t/rounded-dashboard-guide/543043) style, every page single-column (`custom:vertical-layout`). `home` is the overview (room tiles and the CCTV/3D Printer/Speakers/Heating shortcuts); each room has its own subview page (Living Room, Kitchen + Dining, Hallway, Master/Admin's/Shray's Bedroom, Guest, Family, Garden), plus Heating (per-room Wiser controls) and 3D Printer (status, controls and AMS cards for the A1). Repeated cards are **reusable components** defined once under `decluttering_templates` in the dashboard (room title, light tile, light sliders, volume slider, now playing, media controls, heat tile, mode button, home room tiles, printer status/controls/AMS); pages call them with a few variables, so a style change is one edit. Light tiles grey out while unavailable and lights that only support on/off have no dimmer. Card JavaScript uses null-safe state lookups so a missing entity shows `--` instead of an error tile. The old Home, Home 2, Devices, System and tablet dashboards were merged or removed. Renamed Cast entities were remapped (bedroom speaker group `media_player.admin_s_bedroom`, living room TV `media_player.living_room_tv`, Bravia `media_player.sony_kdl_40w705c`).
- **Layout**: `configuration.yaml` only loads `integrations/` as packages, one file per integration with a header comment. Integrations Home Assistant always loads have no file.
- **Recorder** (`integrations/recorder.yaml`): only the listed domains are recorded. `sensor` was added on 2026-12-16; without it sensor graphs have no history.
- **Later changes (2026-12-15/16)**: automations are named `Area · Function – detail`, with categories and labels. Removed: the Android TV, Android TV Remote, HomeKit Controller, Bluetooth, Broadlink, DLNA, Google Assistant and Speedtest.net integrations.
- **Network page** (`/lovelace/network`, chip on the Home header): router stats come from Netdata on the router (`integrations/router_netdata.yaml`), plus the UniFi APs and the Tailscale integration (its OAuth client was entered in the UI).
- **Restarting Home Assistant**: use the `homeassistant.restart` service, not `kubectl rollout restart`. The rollout annotation is stripped by Flux at its next sync, which rolls the pod a second time.

## Matter (matterjs-server sidecar)

The sidecar runs `ghcr.io/matter-js/matterjs-server` with its data in the `matter-server-data` subPath of the PVC. It was migrated from python-matter-server on 2026-08-06; the legacy `chip.json` and `<id>.json` files are still on disk and are re-read on every start (harmless once the native store, `server-1-fff1/`, exists).

**Failure mode seen on 2026-12-15**: the server crashed with `Fabric with index 1 is already present but not under the control of the Fabric Authority`. Cause: the native store had two root CAs. The Fabric Authority (`certificates` key) held a fresh root created during the first migration, while the devices and the `credentials` key held the original one (all nodes trust the original root). matter.js refuses to start when the provided fabric is not controlled by the authority; a newer image does not change that.

**Recovery without re-pairing** (stop Home Assistant first; take a copy of `matter-server-data`):

1. Compare root public-key fingerprints of `certificates`, `credentials` and `fabrics` in `server-1-fff1/snapshot.json.gz`, and check which one the nodes' operational-credentials data contains. Devices trust that root.
2. Append one entry to `server-1-fff1/wal/00000001.jsonl` that sets `certificates` (root and ICAC fields) and `fabrics.fabrics[0]` to the original CA and fabric record from `credentials` (keep the fabric label). Copy the stored values verbatim; the write-ahead log uses the same encoding as the snapshot.
3. Start Home Assistant; the log should show `Loaded stored credentials with ID 1` and the nodes reconnect.

## Single Sign-On (Authelia)

Home Assistant signs in through the cluster-wide Authelia using the [`hass-oidc-auth`](https://github.com/christiaangoossens/hass-oidc-auth) custom component (v1.2.1). Everything below lives on the `/config` volume, not in this repo:

- **Component**: installed manually into `/config/custom_components/auth_oidc` (from the release zip, not through HACS). Update it by replacing that folder and restarting.
- **`integrations/auth_oidc.yaml`**: an `auth_oidc:` block with client `home-assistant` (confidential client; the secret is `oidc_client_secret` in `secrets.yaml`), discovery URL `https://identity.vmd1.homelab/.well-known/openid-configuration`, groups scope `groups`, username claim `preferred_username`, and roles `admin: homeassistant_admin` / `user: homeassistant_user` (users in neither group are refused). In Authelia the client uses `client_secret_post` with PKCE.
- **Auth providers**: Authelia and the built-in `homeassistant` login (a local backup login is also at `/?skip_oidc_redirect=true`). `trusted_networks` was removed on 2026-12-16, so the home LAN no longer signs in without a password. The LLDAP `command_line` provider and its script (`lldap-ha-auth.sh`) are no longer used; sessions that were created through it must sign in again.
- **Account linking**: `features.automatic_user_linking: true` links existing Home Assistant users to OIDC logins by username. It is meant to be temporary: once everyone has signed in once, set it to `false` and restart.
- Backups of the configuration before the change: `configuration.yaml.bak-oidc` and `secrets.yaml.bak-oidc` in `/config`.
