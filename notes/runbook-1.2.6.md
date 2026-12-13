# ODA Canvas 1.2.6 — Local Setup Manual (Windows + Podman + Kind)

A standalone, verified procedure for running **TM Forum ODA Canvas `canvas-oda` 1.2.6** on a single Windows
laptop. Every command here was executed end to end on this machine on **13 December 2026** and the expected
output is captured below.

This manual does not depend on version 1.2.5. For "what changed between releases", see
[`release-diff-1.2.5-1.2.6.md`](release-diff-1.2.5-1.2.6.md).

---

## 0. What you end up with

| Component | Version | Notes |
|---|---|---|
| Kubernetes | v1.29.2 (kind node image `kindest/node@sha256:51a1434a…`) | 1 control-plane node |
| Istio | 1.30.3 (base / istiod / gateway) | service mesh + ingress |
| Canvas | **canvas-oda 1.2.6** | umbrella Helm chart |
| Component Registry | 0.1.0 | **new in 1.2.6**, runs as `canvas-compreg` |
| CRD spec version | v1 (`apiType`: `openapi`, `mcp`, `a2a`) | `a2a` is new in 1.2.6 |

Steady state after install: **13 Running, 3 Completed, 1 `CreateContainerConfigError`** (expected).

---

## 1. Prerequisites

Verify each tool is on `PATH`:

```powershell
podman --version        # 5.7.1 (or newer)
kind version            # v0.22.0 (or newer)
kubectl version --client
helm version --short    # v3.15.x or newer
git --version
```

You also need **8 GB of memory for the Podman VM**. Check `%USERPROFILE%\.wslconfig` contains:

```ini
[wsl2]
memory=8GB
processors=8
```

> [!why] `podman machine list` reports a stale `2GiB` for the VM. It is wrong — the VM takes the value from
> `.wslconfig`. Trust `free -m` inside the machine, not Podman's metadata. With less than ~7 GB the Canvas
> pods get evicted under load.

---

## 2. Start the Podman machine and the Kind cluster

```powershell
podman machine start
$env:KIND_EXPERIMENTAL_PROVIDER = "podman"
kind create cluster --name kind --config configs/kind-config.yaml
kubectl wait --for=condition=Ready node/kind-control-plane --timeout=180s
kubectl get nodes
```

Expected:

```text
NAME                 STATUS   ROLES           AGE   VERSION
kind-control-plane   Ready    control-plane   1m    v1.29.2
```

> [!warn] **`podman machine start` does NOT start the Kind node.** It starts the WSL distros and the Podman
> engine; the `kind-control-plane` container stays `Exited` after a reboot. Always follow with
> `podman start kind-control-plane` (if the cluster already exists) and poll `kubectl get nodes` until `Ready`.
> `kind get clusters` will print `kind` even when the node is down — it is not a health check.

> [!note] `KIND_EXPERIMENTAL_PROVIDER=podman` is per-shell. Without it, `kind`/`kubectl` fail with
> `Cannot connect to Podman`. The banner `using podman due to KIND_EXPERIMENTAL_PROVIDER` on stderr is **not**
> an error.

`configs/kind-config.yaml` maps host ports 80/443 — keep it, it is part of the workspace repo.

---

## 3. Add the Helm repositories

```powershell
helm repo add istio https://blob.istio.io/istio-release/charts
helm repo add jetstack https://charts.jetstack.io
helm repo add bitnami https://charts.bitnami.com/bitnami
helm repo add oda-canvas https://tmforum-oda.github.io/oda-canvas
helm repo update
```

> [!warn] The **old** Istio chart repo `https://istio-release.storage.googleapis.com/charts` now returns
> **403 Forbidden** — it has been retired. Use `https://blob.istio.io/istio-release/charts` (this is what the
> 1.2.6 `installation/README.md` documents). If you copy an older guide, `istio/base` will fail to resolve.

> [!note] Helm's repo cache lives under `%TEMP%\<session>\helm\repository` in this environment and is
> **per session**. A fresh terminal must run `helm repo update` before `helm search` returns anything.

Confirm the chart is visible:

```powershell
helm search repo oda-canvas/canvas-oda
```

```text
oda-canvas/canvas-oda   1.2.6   v1   A Helm of helm to orchestrate the ODA installation
```

---

## 4. Install Istio 1.30.3

```powershell
kubectl create namespace istio-system
kubectl create namespace istio-ingress
kubectl label namespace istio-ingress istio-injection=enabled

helm install istio-base istio/base -n istio-system --version 1.30.3
helm install istiod istio/istiod -n istio-system --version 1.30.3 --wait
```

`istio-base` installs the CRDs and has **no pods** — that is normal. `istiod` should come up `1/1 Running`.

Now the ingress gateway:

```powershell
helm install istio-ingress istio/gateway -n istio-ingress --version 1.30.3 `
    --set labels.app=istio-ingress `
    --set labels.istio=ingressgateway `
    --timeout 5m
```

Verify:

```powershell
kubectl get pods -n istio-ingress
kubectl get svc -n istio-ingress
```

```text
NAME                              READY   STATUS    RESTARTS   AGE
istio-ingress-57f4d58466-6p26z    1/1     Running   0          30s

NAME            TYPE           CLUSTER-IP     EXTERNAL-IP   PORT(S)
istio-ingress   LoadBalancer   10.96.79.36    <pending>     15021:31616/TCP,80:31034/TCP,443:31869/TCP
```

> [!warn] **Never use `--wait` on `istio/gateway` on kind.** The readiness gate includes the Service
> `ExternalIP`, which kind never assigns. `--wait` waits the full timeout (we measured 10m10s) and then marks
> the release **`failed`** — even though the pod is `1/1 Running` and healthy the whole time. Drop `--wait`
> and verify the pod yourself. If you already hit this, `helm uninstall istio-ingress -n istio-ingress` and
> reinstall without `--wait`.

> [!check] `EXTERNAL-IP <pending>` on `LoadBalancer` is **expected** on kind and is **not** a failure. Kind
> has no cloud load balancer. You reach everything through `kubectl port-forward`.

---

## 5. Install the ODA Canvas 1.2.6

```powershell
helm install canvas oda-canvas/canvas-oda -n canvas --create-namespace `
    --version 1.2.6 `
    --set preqrequisitechecks.istio=false `
    --set=canvas-vault.enabled=false `
    --set=secretsmanagement-operator.enabled=false `
    --timeout 15m
```

What each flag does and why:

| Flag | Reason |
|---|---|
| `--version 1.2.6` | **Pin the version.** Without it, `--devel` or a bare install resolves to a pre-release (`1.2.6-rc*`) or a later chart. |
| `preqrequisitechecks.istio=false` | The 1.2.6 pre-install job (`prehook.yaml`) `exit 1`s on an `istio-ingress` of type `LoadBalancer` with no external IP. On kind that is always the case, so the check is skipped — this is the upstream-documented local path. |
| `canvas-vault.enabled=false` | Vault is not needed locally, and its post-install hook complicates the install. |
| `secretsmanagement-operator.enabled=false` | The operator needs Vault. Left enabled it fails to start. |
| no `--wait` | Canvas post-install hooks create TLS certificates and initialise Vault. `--wait` blocks until Deployments are Ready *before* the hooks run → deadlock. **Do not add `--wait`.** |

> [!why] The `preqrequisitechecks.istio=false` route is preferred over mutating the `istio-ingress` Service to
> `ClusterIP`. Both pass the check; skipping the check leaves the platform's own state untouched and is what the
> chart author documents for kind.

---

## 6. Verify the installation

```powershell
helm list -n canvas
kubectl get pods -n canvas
```

```text
NAME    NAMESPACE   REVISION   STATUS     CHART            APP VERSION
canvas  canvas      1          deployed   canvas-oda-1.2.6 v1
```

```text
NAME                                                READY   STATUS
api-operator-istio-…                                1/1     Running
canvas-compreg-…                                    1/1     Running     <- new in 1.2.6
canvas-depapi-op-…                                  1/1     Running
canvas-info-service-…                               1/1     Running
canvas-keycloak-0                                   1/1     Running
canvas-pdb-management-operator-…  (x2)              1/1     Running
canvas-postgresql-0                                 1/1     Running
canvas-resource-inventory-…                         1/1     Running
canvas-smanop-…                                     0/1     CreateContainerConfigError
canvas-svcinv-mongodb-…                             1/1     Running
compcrdwebhook-…                                    1/1     Running
component-operator-…                                1/1     Running
identityconfig-operator-keycloak-…                  2/2     Running
… (plus 3 Completed hook/job pods)
```

> [!check] **One unhealthy pod is expected:** `canvas-smanop` in `CreateContainerConfigError`. It is the
> secrets-management operator, which needs the Vault we disabled. It is idle and blocks nothing. Do not chase it.

Confirm the CRD schema (this is the 1.2.6 schema — note `a2a`):

```powershell
kubectl get crd components.oda.tmforum.org -o jsonpath='{.spec.versions[?(@.name=="v1")].schema.openAPIV3Schema.properties.spec.properties.coreFunction.properties.exposedAPIs.items.properties.apiType.enum}'
```

```text
["openapi","mcp","a2a"]
```

Confirm the namespaces:

```powershell
kubectl get namespaces
```

Expect `canvas` (the platform) and `components` (where business components go).

---

## 7. Connect to the Canvas

Everything is `ClusterIP`/`LoadBalancer<pending>` and reached through port-forward. Run each in its own terminal:

| What | Command | URL |
|---|---|---|
| Keycloak admin console | `kubectl port-forward svc/canvas-keycloak 8080:8083 -n canvas` | <http://localhost:8080/auth/> |
| PostgreSQL (auth DB) | `kubectl port-forward svc/canvas-postgresql 5432:5432 -n canvas` | DBeaver, user `postgres` |
| Resource Inventory (TMF639) | `kubectl port-forward svc/resource-inventory 8082:80 -n canvas` | <http://localhost:8082> |
| Service Inventory MongoDB | `kubectl port-forward svc/canvas-svcinv-mongodb 27017:27017 -n canvas` | MongoDB Compass |
| Component Registry | `kubectl port-forward svc/canvas-compreg 8083:80 -n canvas` | <http://localhost:8083> |

Verify the inventory serves TMF639 v5 (returns `[]` because no component is deployed yet — correct):

```powershell
(Invoke-WebRequest http://localhost:8082/tmf-api/resourceInventoryManagement/v5/resource -UseBasicParsing).Content
```

```text
[]
```

Decode the Keycloak admin password (user is `admin`):

```powershell
[System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String((kubectl get secret -n canvas canvas-keycloak -o jsonpath="{.data.admin-password}")))
```

> [!note] The Resource Inventory API is **TMF639** and is a read-through projection over the Kubernetes API —
> it lists `Component` and `ExposedAPI` objects and returns `[]` when none exist. It does **not** use the
> MongoDB instance; that belongs to the canvas-info-service (TMF638 Service Inventory), a different API.

---

## 8. Recovering after a reboot

The cluster data lives on the Podman VM disk and survives restarts. You only need to bring the node back:

```powershell
podman machine start
podman start kind-control-plane
kubectl get nodes         # poll until Ready (~60 s; Keycloak is slowest)
```

> [!warn] Do **not** re-run `helm install` after a restart. The release already exists; a second install fails.
> Pods churn briefly (2–5 restarts) while the cluster settles; they return to `1/1` within about a minute.

---

## 9. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `istio-ingress` helm release `failed`, pod healthy | `--wait` on the gateway | `helm uninstall istio-ingress -n istio-ingress`; reinstall with `--timeout 5m` and **no** `--wait` |
| `istio/base` "chart not found" | Old Istio repo URL (403) | `helm repo remove istio`; add `https://blob.istio.io/istio-release/charts` |
| `helm search` returns nothing | Per-session repo cache | `helm repo update` |
| Canvas install `BackoffLimitExceeded` in a pre-install job | `istio-ingress` had no IP and the check was not skipped | add `--set preqrequisitechecks.istio=false` |
| Canvas release `failed`, install hangs | `--wait` was used | delete the release secret (`kubectl delete secret -n canvas -l owner=helm,name=canvas`), then reinstall without `--wait` |
| `password authentication failed for user "bn_keycloak"` on reinstall | Old PVC reused | delete the release and `data-canvas-postgresql-0`, reinstall |
| `kubectl` connection refused on `127.0.0.1:53680` | Kind node not running | `podman start kind-control-plane` |
| `kind get clusters` fails "Cannot connect to Podman" | Provider not set | `$env:KIND_EXPERIMENTAL_PROVIDER="podman"` |

---

## 10. Resetting to a clean Canvas

To go back to a blank slate (for example before reinstalling):

```powershell
kind delete cluster --name kind
podman volume prune -f
podman system prune -af
$env:KIND_EXPERIMENTAL_PROVIDER="podman"
kind create cluster --name kind --config configs/kind-config.yaml
```

> [!warn] `kind delete cluster` removes the node and its data volume. Anything running inside the Canvas is
> lost. Snapshots of a previous cluster (objects, CRDs, release manifests) can be taken first with
> `kubectl get all,cm,secret,pvc -A -o yaml` and `kubectl get crd -o yaml`, but **rendered secrets in those
> dumps are real credentials** — never commit them to a public repo.

---

## Appendix: upstream references

- Installation README (1.2.6): `oda-canvas/installation/README.md` — generic flow and the kind-specific
  "Local clusters (kind)" section that documents `preqrequisitechecks.istio=false`.
- One-script demo: `oda-canvas/installation/local-demo-canvas.md` — builds a demo Canvas with the Portal on
  `localhost:8090` (tested upstream with kind 0.29 / K8s 1.33 / 1.2.6-rc9). Useful to compare, not the
  procedure this manual follows.
- Agentic install: `oda-canvas/skills/canvas-ops-tutorial/` — an agent-driven tutorial whose option 2 is
  "Install ODA Canvas". See the release diff for where its local-cluster advice differs from the verified
  behaviour above.
- Design docs: <https://tmforum-oda.github.io/oda-ca-docs/>

If you change `architecture.json`, keep `resinv` → `etcd` and do not re-add `resinv` → `mongo` (see AGENTS.md).
