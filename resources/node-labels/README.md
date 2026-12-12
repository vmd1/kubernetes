# Node Labels (`resources/node-labels/`)

One `Node` manifest per node carrying the labels workloads select on, applied by the `node-labels` Flux Kustomization ([../../clusters/vmd1/node-labels.yaml](../../clusters/vmd1/node-labels.yaml)).

## Files

| File | Description |
| :--- | :--- |
| [kustomization.yaml](kustomization.yaml) | Lists the six node files. |
| `<node>.yaml` | Labels for that node: `node-role.kubernetes.io/*`, `topology.kubernetes.io/*`, `node.vmd1.homelab/*`, `storage.vmd1.homelab/*`, `node-type`, Longhorn. |

## Design Decisions

- **Labels only, no taints**: `Node.spec.taints` is an atomic list, so Flux would own all of it and remove the `node.kubernetes.io/unreachable` / `not-ready` taints the node controller adds. Taints stay in each node's k3s flags.
- **`node.vmd1.homelab/public-ip`**: set in the cloud node files (static OCI IPs). Left out for hades-01/02: the [cf-ddns](../proxy/cf-ddns/) CronJob keeps it current (it changes on the home connection), and Flux would fight it. PowerDNS `ingress-sync`, oci-port-controller and podflow all read it; on 2026-10-25 the first `node-labels` apply took over the hand-set labels and removed them from the cloud nodes, leaving the PowerDNS `ingress.vmd1.homelab` zone with only the home IP.
- **k3s-owned labels left out**: `kubernetes.io/*`, `node.kubernetes.io/*`, `k3s.io/*` and the control-plane / etcd role labels.
- **Never pruned**: each Node is annotated `kustomize.toolkit.fluxcd.io/prune: disabled`, so removing a file can never delete a Node. Removing a label from a file does remove that label from the node.
- **`wait: false`**: Flux does not health-check Nodes here, so a NotReady node never stalls this layer.
- **New node**: join it, then add its file. Flux only patches existing Nodes; a file for a node that has not joined creates an empty Node object, so do not add one early.
- **Retiring a node**: delete the node (`kubectl delete node <name>`) *and* its file. The Node objects are never pruned, and while the file is in git Flux recreates the deleted Node as an empty placeholder (no kubelet, `NotReady`), which Traefik's DaemonSet and every other all-node DaemonSet then schedule a Pending pod for. This happened with zeus-01 and zeus-02 (removed 2026-11-23).

## Related

- [../README.md](../README.md): layer order.
- [../../../cluster-info.md](../../../cluster-info.md): node inventory.
