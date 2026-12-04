# Personal (`resources/personal/`)

Files, notes, passwords and chat. Applied by the `personal` Flux Kustomization ([../../clusters/vmd1/personal.yaml](../../clusters/vmd1/personal.yaml)), which depends only on `operators`.

## Contents

| Folder | Description |
| :--- | :--- |
| [vaultwarden/](vaultwarden/README.md) | Lightweight Bitwarden-compatible password vault (PostgreSQL + Authelia SSO). |
| [matrix/](matrix/README.md) | Self-hosted Matrix stack: `continuwuity` homeserver, FluffyChat web client, and mautrix bridges. |
| [couchdb/](couchdb/README.md) | Single-node CouchDB, sync backend for the Obsidian `obsidian-livesync` plugin. |

## Related

- [../README.md](../README.md): how the groups fit together.
- [../../../cluster-info.md](../../../cluster-info.md): cluster inventory.
