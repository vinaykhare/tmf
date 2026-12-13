# Teardown log — 1.2.5 environment (2026-12-13)

Goal: start a clean rebuild on **1.2.6**, following the checked-out upstream repo (standard way),
not just the instructions.

## What was preserved before destroying the cluster
| Artifact | Where |
|---|---|
| Full cluster objects (all/​cm/​secret/​pvc) | `before-cluster.yaml` (1.3 MB) |
| All CRDs | `before-crds.yaml` (1.8 MB) |
| Canvas release manifest 1.2.5 | `before-125-manifest.yaml` (759 KB) |
| Release metadata | `before-125-metadata.txt` |
| User overrides | `before-values.yaml`, `upgrade-values.yaml` (gitignored) |
| Baseline facts write-up | `M0.5-baseline.md` |

## Exact 1.2.5 install inputs (recovered from the release, for the "before" column)
- `canvas` release: **canvas-oda 1.2.5**, revision 1, namespace `canvas`, deployed 2026-08-13
- Helm repo installed from: `oda-canvas/canvas-oda` (registry flow, **not** the local chart)
- `istio-ingress` release values: `labels.app=istio-ingress`, `labels.istio=ingressgateway`,
  **`service.type: ClusterIP`** (revision 3)
- istio: base 1.30.3, istiod 1.30.3, gateway 1.30.3
- No `service.type` on the canvas release; no other overrides beyond the two `enabled=false`.

## Upstream reference snapshot
`refs-1.2.6/` holds copies of the 1.2.6 files the manual will cite, so the manual does not depend on a
local clone that can be reset:
- `Chart.yaml` (canvas-oda + oda-crds), `values.yaml`, `values.schema.json`
- `installation-README.md`, `local-demo-canvas.md`
- `canvas-ops-tutorial/` (the agentic install skill)
- `upstream-AGENTS.md`, `UPSTREAM-HEAD.txt` (`33816deade9b76fd72da39b3d2cd1d2637404730`)

## Teardown steps (recorded as they are run)
1. `kind delete cluster --name kind` — removes the node container **and** its data volume.
2. `podman rm` any leftovers; `podman volume prune -f`; `podman system prune -af` for images.
   (Note: `db-init-script` volume and the VM disk are reused, so this is fast.)
3. Confirm no containers, no `kind` context, `kubectl` cannot connect.

## Result of teardown + fresh cluster (executed 2026-12-13)
- kind delete cluster --name kind -> Deleted nodes: ["kind-control-plane"]; zero containers remain
- podman volume prune -f -> 3 stale volumes removed (incl. db-init-script); podman system prune -af -> 3.556 GB reclaimed
- kubectl: no contexts, cannot connect. Podman: 0 containers / 0 images / 0 volumes
- Recreate: kind create cluster --name kind --config configs/kind-config.yaml (KIND_EXPERIMENTAL_PROVIDER=podman)
  -> node Ready, kind v0.22.0, K8s v1.29.2, image kindest/node@sha256:51a1434a..., pods 8/8 healthy
- Upstream: git pull --ff-only -> e159bcc7 (chart **1.2.6**); helm repo has 1.2.6 + 1.2.5
- Local tool versions: podman 5.7.1, helm v3.15.0-rc.2, kubectl v1.30.0, kind v0.22.0
- Installed prerequisites (1.2.5): istio base/istiod/gateway **1.30.3**; helm repos jetstack/bitnami/istio/oda-canvas
