# Mosquitto MQTT Broker

Mosquitto is a lightweight open-source message broker implementing the MQTT protocol. In this homelab, it acts as the primary messaging bus for smart home devices and Home Assistant telemetry integrations.

## Breakdown of Files

| File | Description |
| :--- | :--- |
| [manifest.yaml](manifest.yaml) | Defines PersistentVolumeClaim for storage, ConfigMap containing the broker settings and ACL, Deployment running `eclipse-mosquitto:2.0.23`, and a `LoadBalancer` Service. |
| [secrets.sops.yaml](secrets.sops.yaml) | Secret `mosquitto-auth`: the password file and each login's password. |

## Design Decisions

- **Logins required**: both listeners refuse anonymous clients. Users are `homeassistant` (every topic except `router/#`) and `router` (`router/#` only): the router's TR-369/USP agent takes commands on `router/#` with full access, so no other login may publish there. Add a login per new device (hash with `mosquitto_passwd`, add an ACL block), and bump `vmd1.homelab/config-revision` so the pod restarts.
- **Reading the passwords**: `sops -d --extract '["stringData"]["router-password"]' resources/home/mqtt/secrets.sops.yaml` (or `homeassistant-password`). Changing one means updating both the key and its hash in `passwd`.
- **Before a 2.1+ upgrade**: 2.0 only warns that the mounted password and ACL files are world-readable and not owned by `mosquitto`; it says later versions will refuse them.
- **WebSocket Protocol Support**: Exposes a secondary listener on port `9001` running over WebSockets to support browser-based clients or web integrations.
- **Physical Node Binding**: Pinned to home hardware (`hades-01` in `region: uk-home`) to align with physical local network discovery and lower connection latencies.
- **Direct LoadBalancer Access**: Exposed via a standard `LoadBalancer` type service with a static Kube-VIP address (`XXX.XXX.XXX.XXX`, ARP on the uk-home LAN) for external hardware integration.

## Dependencies

- **Tailscale/K3s LoadBalancer**: Relies on k3s internal load balancer provider to assign IP mapping on host interface.

## Services & Routers

- **Kubernetes Service**: `mosquitto` (LoadBalancer type).
  - Port `1883` mapping to container port `1883` (Standard MQTT).
  - Port `9001` mapping to container port `9001` (WebSockets).
- No external HTTP ingress routes are defined since communication is non-HTTP TCP.

## Storage

- **PVC**: `mqtt-pvc`
  - **Storage Class**: `longhorn-single-replica`
  - **Size**: `2Gi`
  - **Mount Point**: Mounted to `/mosquitto/data`.
  - **Data Persistence**: Stores persistent message queues and broker state between container cycles.

## Constraints & Scheduling

- **Deployment Strategy**: Set to `Recreate` deployment strategy. This restricts execution to a single replica to avoid volume locking conflicts on the backing Longhorn storage.
- **Scheduling Constraint**: Uses `nodeSelector` targeting `region: uk-home`.
- **Resource Constraints**:
  - Request: `50m` CPU, `64Mi` RAM.
  - Limit: `200m` CPU, `256Mi` RAM.

## Configs & Credentials

- **ConfigMap**: `mosquitto-config`
  - Mounts `mosquitto.conf` detailing listeners, ports, allowed connections, and persistence settings.
