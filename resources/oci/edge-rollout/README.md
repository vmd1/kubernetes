# edge-rollout

Every night at 04:00 (Europe/London) this CronJob runs `nodectl --yes rollout --parallel 2`: it updates the nodes
running the edge-node image to the newest `stable-amd64` build, two at a time with cordon and drain, and stops if a
batch fails its health check. Nodes already on the newest build are skipped. A failed run leaves the affected node cordoned.

It ships suspended. To enable it:

1. Merge the PR so the ACL (`tailscale/policy.hujson`, `tag:rollout`) is applied.
2. In the Tailscale admin console create an OAuth client with the `auth_keys` write scope and the tag `tag:rollout`.
3. Store its secret (the shell prompts, so it stays out of history):
   `read -rs K && kubectl -n edge-rollout create secret generic edge-rollout-authkey --from-literal=TS_AUTHKEY="$K?ephemeral=true&preauthorized=true"`
4. Dry run (changes nothing without `--yes`):
   `kubectl -n edge-rollout create job dry --from=cronjob/edge-rollout --dry-run=client -o yaml | sed '/- --yes/d' | kubectl apply -f -`
5. Set `suspend: false` here.
