# Vaultwarden (Bitwarden Server)

Vaultwarden is an alternative Bitwarden server API implementation written in Rust. It provides a lightweight backend compatible with official Bitwarden clients, integrating with CNPG PostgreSQL and Authelia for SSO.

## Breakdown of Files

| File | Description |
| :--- | :--- |
| [manifest.yaml](manifest.yaml) | Defines Deployment running `vaultwarden/server:latest`, Service, and Traefik `IngressRoute`. |
| [secrets.sops.yaml](secrets.sops.yaml) | SOPS-encrypted Secret `vaultwarden-secrets` (stores `DATABASE_URL` and `ADMIN_TOKEN`), Secret `vaultwarden-keys` (RSA signing key), and ConfigMap `vaultwarden-config` (`config.json` with SSO credentials, admin token, and SMTP credentials). |

## Design Decisions

- **PostgreSQL Database Backend**: Configured with `DATABASE_URL` pointing to the cluster's CloudNativePG cluster. This ensures that all login credentials, vaults, and configuration records are fully replicated and backed up off-instance, allowing Vaultwarden to operate as a stateless workload.
- **SSO Integration**: Configured with OIDC authentication pointing to the [Authelia](../../auth/authelia/README.md) OIDC authority (`https://identity.vmd1.homelab`, client `vaultwarden`) to permit Single Sign-On (SSO) login.
- **Strict Registration Limits**: Disables new signups (`"signups_allowed": false`) to prevent unauthorized public registrations, while leaving organization invitations open (`"invitations_allowed": true`).
- **SMTP relaying**: Connects to SMTP2Go using encrypted STARTTLS over port 587 for dispatching secure 2FA tokens, organizational invitations, and vault sharing emails.
- **Admin Panel Behind SSO**: a second route (`PathPrefix(`/admin`)`, priority 100) adds the `oauth2-proxy-vmd1-dev` forward-auth middleware (Authelia, 2FA, `Domain: vmd1.homelab` group) in front of Vaultwarden's own `ADMIN_TOKEN` prompt. No Bitwarden client uses `/admin`, so vault access is unaffected.
- **Tailnet only**: the route has the `tailnet-only` middleware first ([proxy/traefik](../../proxy/traefik/README.md)), so it is reachable only with Tailscale on; everyone else gets the branded 403. Applies to the `/admin` route only; the vault and the Bitwarden clients stay public.


## Dependencies

- **Database**: CloudNativePG PostgreSQL Cluster (`pg-cluster-rw.cnpg.svc.cluster.local`).
- **OIDC Identity Provider**: [Authelia](../../auth/authelia/README.md) (`identity.vmd1.homelab`).
- **Mail Relay**: Outbound access to SMTP2Go (`mail-eu.smtp2go.com:587`).

## Services & Routers

- **Kubernetes Service**: `vaultwarden` (ClusterIP, port `80`).
- **Ingress Route**:
  - Host `vault.vmd1.homelab` on `websecure` entrypoint routing to service port `80`.

## Storage

- **Two replicas, uk-home only**: the Deployment runs 2 replicas with `nodeSelector: topology.kubernetes.io/zone=uk-home` (hades-01 and hades-02) and a *preferred* hostname anti-affinity, so they spread across the two nodes when both are up and both run on hades-01 when hades-02 is down. It used to spread across regions (required anti-affinity) and tolerated every taint, which put it on the 1 GB edge nodes; those are CPU-starved and memory-overcommitted, so it was pinned to uk-home on 2026-12-10.
- **Zone-local routing**: the Service sets `trafficDistribution: PreferClose` and the IngressRoute uses `nativeLB: true`, so Traefik sends to the Service ClusterIP and kube-proxy prefers a replica in the caller's zone. It only knows "same zone" (not distance): from a zone without a replica, requests go to either replica.
- **Attachments disabled**: `USER_ATTACHMENT_LIMIT=0` and `ORG_ATTACHMENT_LIMIT=0` turn off attachment uploads, because `/data` is a per-pod `emptyDir` and an attachment would only exist on one replica. Send *files* are also stored under `/data`, so they have the same limitation. WebSocket push notifications only reach clients connected to the same replica; normal sync is unaffected.
- **Stateless Volume Setup**: Because user accounts, passwords, and vaults are stored inside the PostgreSQL database cluster, the local `/data` mount is backed by a transient `emptyDir: {}` volume.
- **Static Configurations**: ConfigMap `vaultwarden-config` (`config.json`) and Secret `vaultwarden-keys` (`rsa_key.pem`) are projected as read-only subPath files into `/data` at start.

## Constraints & Scheduling

- **Tolerations**: Exists (tolerates all node taints).
- **Resource Constraints**:
  - Request: `100m` CPU, `128Mi` RAM.
  - Limit: `300m` CPU, `384Mi` RAM.

## Configs & Credentials

- **ConfigMap**: `vaultwarden-config`
  - Mounts `config.json` containing authority scopes, client IDs, secrets, SMTP relay credentials, and password iterations.
- **Secret**: `vaultwarden-keys`
  - Holds private RSA key for signing JWT login tokens.
- **Secret**: `vaultwarden-secrets` (Stores `DATABASE_URL` and `ADMIN_TOKEN`).

## Network policy

Enrolled in the NetworkPolicy baseline (docs/cluster-hardening-plan.md, Appendix F): baseline, db-client, egress-public. Ingress port 80. Same-namespace traffic is allowed; everything else is denied by default.

