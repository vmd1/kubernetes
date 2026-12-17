# Matrix Stack (continuwuity + bridges)

Self-hosted Matrix: the `continuwuity` homeserver for `vmd1.homelab`, a FluffyChat web client at
`chat.vmd1.homelab`, and one mautrix bridge per network.

## Bridges

| Network | Manifest | Image | Bot | Port | State |
| :--- | :--- | :--- | :--- | :--- | :--- |
| WhatsApp | [bridges/whatsapp.yaml](bridges/whatsapp.yaml) | `mautrix/whatsapp` | `@whatsappbot` | 29318 | running |
| Instagram | [bridges/instagram.yaml](bridges/instagram.yaml) | `mautrix/meta:ig-*` | `@metabot` | 29319 | running |
| X | [bridges/twitter.yaml](bridges/twitter.yaml) | `mautrix/twitter` | `@twitterbot` | 29327 | running |
| Telegram | [bridges/telegram.yaml](bridges/telegram.yaml) | `mautrix/telegram` | `@telegrambot` | 29317 | **0 replicas** until it has API credentials |
| Discord | [bridges/discord.yaml](bridges/discord.yaml) | `mautrix/discord` (legacy layout) | `@discordbot` | 29334 | running |
| LinkedIn | [bridges/linkedin.yaml](bridges/linkedin.yaml) | `mautrix/linkedin` | `@linkedinbot` | 29341 | running |

Instagram keeps the appservice id `meta`, the `meta_*` ghost names and the `mautrix_meta`
database from the old combined Meta bridge, which upstream split into separate Instagram and
Messenger bridges in v26.07.

## Configuration

- [config/](config/) holds each bridge's `config.yaml`: only what differs from upstream defaults, in
  plain text. Kustomize hashes the ConfigMap name, so a change rolls the pod.
- [secrets.sops.yaml](secrets.sops.yaml) holds one Secret per bridge with `secrets.yaml` (tokens,
  database URI, keys) and `registration.yaml` (what continuwuity is told about the bridge). A secret
  change does not roll the pod by itself: `kubectl -n matrix rollout restart deploy/mautrix-<name>`.
- An init container merges the two with `yq` into an `config.yaml` in an `emptyDir`. Bridges run
  with `-n`, so they never rewrite it.
- State lives in Postgres (CNPG `pg-cluster`, one `mautrix_<name>` database each); pods are stateless.

## Appservice registration

Declarative: an init container on continuwuity turns every `registration.yaml` in the bridge Secrets
(plus `mautrix-doublepuppet`, the token bridges use to post as you) into `admin_execute` commands, run
at each start. After editing a registration, `kubectl -n matrix rollout restart deploy/continuwuity`.
To add a bridge, add its Secret and list it in the `registrations` volume in
[manifest.yaml](manifest.yaml). Command results, including `appservices list`, are in the
homeserver log. Log in by sending `login` to the bridge bot.

## Enabling Telegram

1. Create an app at <https://my.telegram.org> and note `api_id` and `api_hash`.
2. `sops secrets.sops.yaml`, and in `mautrix-telegram` set `network.api_id` / `network.api_hash`.
3. Restart continuwuity, then set `replicas: 1` in [bridges/telegram.yaml](bridges/telegram.yaml).

## Routing

- `matrix.vmd1.homelab` (client-server) and `federation.vmd1.homelab`, plus `/.well-known/matrix/support`.
- `api.vmd1.homelab/v1/bridges/<name>` for each bridge, prefix stripped. The provisioning API under it
  (`/_matrix/provision`) accepts the user's own Matrix token, so a client can drive bridge login.
- Bridges and continuwuity talk in-cluster (`http://continuwuity:8008` and each bridge Service).
- `matrix-rate-limit` is deliberately lenient (600/600): federation peers and clients behind one
  Cloudflare PoP share a bucket. Bridge routes use the cluster `rate-limit`.

## Scheduling, storage and network policy

Everything is pinned to `uk-home`. continuwuity's data is the `continuwuity-data` PVC (20Gi,
`longhorn-single-replica`). NetworkPolicy: baseline, db-client, egress-public; ingress on 8008, 80
and the bridge ports.
