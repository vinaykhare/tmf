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
| Service Catalog (TMFC006) | `0.1.0` | **your first component** — TMF633, own Postgres |

Steady state after the Canvas install: **13 Running, 3 Completed, 1 `CreateContainerConfigError`** (expected).
After step 7 adds the Service Catalog: `components` has the API pod `2/2`, its DB pod `2/2`, and the Component
shows `DEPLOYMENT_STATUS: Complete`.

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

## 7. Deploy the Service Catalog component (TMFC006 / TMF633)

With the Canvas running, the next step is the first business component: **Service Catalog Management**
(TMF633). Its Helm chart lives in `components/service-catalog/chart` and does everything itself —
the app, the schema, the sample data, and its own database.

### 7.1 Build the image and load it into Kind

```powershell
cd components/service-catalog/app
bun install
podman build -t localhost/tmf633-service-catalog:0.1.0 .
```

Kind has no local registry, so the image must be imported into the node.

> [!warn] Import it under the **fully-qualified name** the chart asks for (`docker.io/library/...`).
> A bare `tmf633-service-catalog:0.1.0` is resolved by the kubelet to `docker.io/library/...`; if the
> image was imported only as `localhost/...` the pod ends in `ImagePullBackOff`. `kind load docker-image`
> needs the Docker CLI, which is not installed here, so use `ctr` directly:

```powershell
podman tag localhost/tmf633-service-catalog:0.1.0 docker.io/library/tmf633-service-catalog:0.1.0
podman save -o "$env:TEMP\img.tar" docker.io/library/tmf633-service-catalog:0.1.0
podman cp "$env:TEMP\img.tar" kind-control-plane:/tmp/img.tar
podman exec kind-control-plane ctr -n k8s.io images import /tmp/img.tar
podman exec kind-control-plane rm /tmp/img.tar
```

### 7.2 Let the Canvas build API URLs on Kind

The Istio API operator builds each API URL from the `istio-ingress` Service's `loadBalancer` status.
Kind has no cloud provider, so that status is empty and the operator retries forever — the component
shows `In-Progress-CompCon` with an empty `API_ENDPOINT`. Set a public hostname instead:

```powershell
helm repo update oda-canvas
helm upgrade canvas oda-canvas/canvas-oda -n canvas --reuse-values --version 1.2.6 `
  --set api-operator-istio.configmap.publicHostname=127.0.0.1
```

> [!warn] **Then restart the operator.** A ConfigMap value does not change the Deployment's pod template,
> so the running operator keeps the old environment until it is recreated:
>
> ```powershell
> kubectl rollout restart deploy/api-operator-istio -n canvas
> kubectl rollout status  deploy/api-operator-istio -n canvas --timeout=180s
> ```

> [!note] The operator **caches** `apiStatus`: `apiOperatorIstio.py` returns the existing status unless
> `name`, `path`, `port` or `implementation` changes. Editing only the component version or an
> annotation does not rebuild the URL. If you ever need to force a recompute, change one of those fields.

### 7.3 Install the component chart

```powershell
helm install service-catalog components/service-catalog/chart -n components
```

The chart creates the component's **own** PostgreSQL (StatefulSet + PVC + Secret), the API Deployment
(with a schema-applying init container), a seed Job, and the Component CR. Nothing touches the Canvas
databases.

### 7.4 Verify

```powershell
kubectl get pods -n components
kubectl get components -n components
kubectl get exposedapis -n components
```

```text
NAME                                                            READY   STATUS
…-servicecatalogmanagement-api-…                                2/2     Running
…-servicecatalogmanagement-db-0                                 2/2     Running
…-servicecatalogmanagement-seed-…                               1/2     NotReady     (sidecar; harmless)

NAME                                       DEPLOYMENT_STATUS
service-catalog-servicecatalogmanagement   Complete

NAME                                                                   API_ENDPOINT                                                                                       IMPLEMENTATION_READY
…-servicecatalogmanagement-metrics                                     https://127.0.0.1/…/metrics                                                                        true
…-servicecatalogmanagement-servicecatalogmanagement-v4                 https://127.0.0.1/…/tmf-api/serviceCatalogManagement/v4                                            true

NAME                                            COMPLETIONS   DURATION   AGE
…-servicecatalogmanagement-seed                 0/1           18h        18h
```

The `api` and `db` pods show `2/2` because the `components` namespace injects an Istio sidecar. The seed
Job shows `0/1` completions and its pod `1/2`: the `istio-proxy` sidecar never exits, so the Job is never
marked complete. That is cosmetic — the seed ran and the rows are in the database.

### 7.5 Call TMF633 through the gateway

Forward the ingress and call the **collection** URL (the bare `…/v4` root is a legitimate 404):

```powershell
kubectl port-forward -n istio-ingress svc/istio-ingress 18443:443
```

```powershell
$U = "https://127.0.0.1:18443/service-catalog-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4"
curl.exe -sk "$U/serviceSpecification"
```

```text
[{"id":"cfs-fibre-broadband","name":"CFS_Fiber_Broadband","version":"1.0","lifecycleStatus":"active",
  "serviceSpecRelationship":[{"id":"rfs-ftth-access","name":"RFS_FTTH_Access","relationshipType":"reliesOn"}],
  "specCharacteristic":[{"name":"DownloadSpeed","valueType":"integer", …}]},
 {"id":"rfs-ftth-access","name":"RFS_FTTH_Access","version":"1.0","lifecycleStatus":"active",
  "specCharacteristic":[{"name":"Port","valueType":"string", …}]}]
```

> [!note] The gateway redirects HTTP to HTTPS (`httpsRedirect: true`), so forward port **443** (as above)
> or follow the redirect with `-L`. The VirtualService matches the component-prefixed path and forwards
> it **unchanged** — the app is written to answer on its own `/tmf-api/...` base and on the prefixed path.

### 7.6 Look inside the component's database

The component's Postgres is a separate instance from `canvas-postgresql`:

```powershell
kubectl port-forward -n components svc/service-catalog-servicecatalogmanagement-db 15432:5432
```

| Field | Value |
|---|---|
| Host | `127.0.0.1` |
| Port | `15432` |
| Database | `servicecatalog` |
| User | `svccat` |
| Password | `kubectl get secret -n components service-catalog-servicecatalogmanagement-db -o jsonpath="{.data.password}" \| %{ [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($_)) }` |

Or query it directly:

```powershell
kubectl exec -n components service-catalog-servicecatalogmanagement-db-0 -c postgres -- `
  psql -U svccat -d servicecatalog -c "SELECT name, lifecycle_status FROM service_specification;"
```

> [!why] TM Forum standardises the **API**, not the database: there is no published table structure.
> The schema in `components/service-catalog/app/schema.sql` is ours, with columns mirroring the TMF633
> v4 resource shapes one-for-one. Seeded data — `CFS_Fiber_Broadband → reliesOn → RFS_FTTH_Access` —
> was inserted through the API by the seed Job, not by SQL.

---

## 8. Understand what you are building
Before installing anything, it helps to see what the pieces are and how they connect. The Canvas is an **execution environment**: it does not implement telecom business logic itself. It reads declarations written in TM Forum standards and configures the underlying platforms so that business components can run and talk to each other safely.

[!arch]

### The five layers

Read the diagram outside-in. Each layer only knows about the one beneath it, which is what keeps components portable between deployments.

| Layer | What lives here | Who owns it |
| --- | --- | --- |
| Your laptop | PowerShell, port-forward tunnels, browsers, DB clients | You |
| Kind node | The Kubernetes control plane and kubelet, inside a Podman container | Kind |
| Ingress | `istio-ingress` gateway and the `canvas/component-gateway` | Istio, configured by the Canvas |
| Canvas plane (`canvas` namespace) | Operators, Keycloak, PostgreSQL, MongoDB, resource inventory | The ODA Canvas chart |
| Business components (`components` namespace) | Your ODA Components and their pods | You and component vendors |

### What the Canvas operators do

Each operator watches a different custom resource and configures a different platform. This division is the whole point of the design: a component declares intent, and specialists act on it.

| Operator | Watches | Configures | TMF relevance |
| --- | --- | --- | --- |
| Component operator | `Component` | Decomposes into `ExposedAPI`, `DependentAPI`, `IdentityConfig`, `SecretsManagement` | The ODA Component model — the contract a vendor ships |
| API operator (Istio) | `ExposedAPI` | Istio `VirtualService` routes on `component-gateway` | TMF Open API exposure (e.g. TMF620, TMF641) |
| Identity config operator | `IdentityConfig` | Keycloak clients, roles and scopes in realm `odari` | Standardised security for APIs |
| Dependent API operator | `DependentAPI` | Registers dependencies in the resource inventory | API discovery between components |
| Resource inventory | — | Stores components and APIs; serves `resource-inventory` | TMF639 Resource Inventory API |
| Credentials / secrets operators | `SecretsManagement` | Vault-backed secrets (disabled here) | Credential handling |
| PDB management operator | Deployments | Pod Disruption Budgets | Resilience, not TMF-specific |

### How a request actually flows

The numbered paths in the diagram correspond to what you will do in this runbook:

1. **Deploy a component** — you install a chart that creates a `Component` in the `components` namespace (here the Service Catalog, TMFC006). The component operator sees it and creates child resources.
2. **API exposure** — the API operator turns each `ExposedAPI` into a `VirtualService` attached to `component-gateway`, so `istio-ingress` can route to it. On Kind it needs `publicHostname` set (step 7.2).
3. **Identity** — the identity operator creates a Keycloak client so the API can be secured with OAuth2 tokens.
4. **Inspect inventory** — the resource inventory API records what is running; you query it on `localhost:8082` via port-forward.
5. **Reach a database** — PostgreSQL (auth data), MongoDB (service inventory) and the component's own Postgres are internal-only; port-forward tunnels them to DBeaver and Compass.

### Why nothing has an external IP

A local Kind cluster runs no cloud provider, so a `Service` of type `LoadBalancer` has nobody to ask for a public address. It waits forever at `EXTERNAL-IP <pending>`. This is not a failure. Everything in this runbook reaches the cluster through `kubectl port-forward`, which tunnels straight to the pod and ignores the Service type entirely. The separate question of which type `istio-ingress` should be is answered in the appendix.

## 9. Answering the hard questions
Three things confuse almost everyone the first time. Each answer below was verified against this running cluster, not taken from documentation.

### Does the resource inventory write to MongoDB?

**No.** This is the most common misconception, and the naming invites it.

- The `resource-inventory` deployment has **no database connection at all** — its only environment variable is `SERVER_URL`.
- Its service account has exactly two permissions: `list`/`get` on `components` and `exposedapis`. It cannot read Secrets, ConfigMaps, or any database.
- The MongoDB instance (`canvas-svcinv-mongodb`) belongs to the **canvas-info-service** chart, not to the resource inventory.
- Querying that MongoDB directly shows only default databases — no inventory data:

```powershell
kubectl exec -n canvas deploy/canvas-svcinv-mongodb -- mongosh --quiet --eval "db.adminCommand({listDatabases:1}).databases.forEach(d=>print(d.name))"
```

```text
admin
config
local
```

So what is it? The resource inventory is a **read-through projection over the Kubernetes API**. It lists `Component` and `ExposedAPI` objects and returns them as TMF639 `Resource` entities on the fly. Kubernetes is the database; there is nothing to keep in sync.

[!why] This design is deliberate. If the inventory copied state into MongoDB, the two would drift the moment a Component was deleted or a pod crashed mid-write. Reading from the API server means the inventory can never be stale. It also explains why `GET /resource` returns an empty list: with no `Component` deployed, there is genuinely nothing to project.

[!check] Verify it yourself. Deploy any Component later, then re-query — resources appear without any database ever being written to.

### Is this inventory TMF639-compliant, and does my component still need its own?

The Canvas inventory **implements TMF639 Resource Inventory Management v5** — the same API version the Canvas test kit uses. But it is a *platform* inventory, and it is deliberately narrow.

| | Canvas inventory | Your component's inventory |
| --- | --- | --- |
| Scope | Which components and APIs are deployed on this Canvas | The actual network and service resources your domain manages |
| Backed by | Live Kubernetes API reads | Your own database |
| Answers | "What is running here?" | "Which ports, circuits, CFS/RFS instances exist?" |
| TMF API | TMF639 v5 | Usually TMF639 too — same standard, different data |

[!why] Both implement the same TMF standard; they just hold different things. TM Forum's intent is that an operator can query the Canvas to learn what is installed, and query each component for the detailed resources it owns. The standard is the common language, not a shared database.

[!note] Note the second inventory in this cluster: the `info` service is `tmf638-service-inventory-api` — **TMF638 Service Inventory**, a different TM Forum API, meant for service instances rather than resources. Do not confuse the two.

### Will future components change these databases, or bring their own?

**Their own.** The existing PostgreSQL and MongoDB are Canvas infrastructure, not shared application storage.

- `canvas-postgresql` holds **Keycloak's** authentication data only.
- `canvas-svcinv-mongodb` exists for the info service.
- When you deploy a component, everything it owns — its Deployment, Service, PVCs and databases — lives in the `components` namespace under its own names.

A component that needs storage declares it in its own Helm chart or manifests. It must never write to `canvas-postgresql` or the Canvas MongoDB: those are owned by the Canvas release and will be recreated or upgraded out from under you.

[!warn] The one exception is deliberate integration, not storage: a component may be granted a Keycloak client by the identity operator, and may register itself in the Canvas inventory by declaring `ExposedAPI`. That is the Canvas acting on the component's behalf, not the component reaching into Canvas databases.

## 10. Common questions and gotchas
Short answers to the things that trip people up. Each was verified on this cluster.

### Podman Desktop shows the Canvas under "Kubernetes" but "Podman Pods" is empty

Correct and expected. Kind runs the entire cluster inside a **single** Podman container called `kind-control-plane`. Inside that container, a second container runtime (containerd) runs all the Canvas pods. Podman Desktop therefore lists the cluster under Kubernetes, while its Podman view shows only the one node container:

```powershell
podman ps -a
```

```text
CONTAINER ID  IMAGE                     STATUS
<id>          kindest/node:...          Up
```

### Do I need to re-run `helm install` after restarting the machine?

No. Everything Helm created lives in etcd inside the node container, on the Podman VM's disk. Only the node needs restarting (see "Recovering after a reboot"). Re-running `helm install` against an existing release fails.

### Can I see Helm releases in Podman Desktop?

No. Podman Desktop shows Kubernetes objects, not Helm release metadata. Use:

```powershell
helm list -A
```

### How do MongoDB concepts map to SQL terms?

If you open MongoDB Compass on `localhost:27017`:

| MongoDB | Closest relational term |
| --- | --- |
| Database | Database |
| Collection | Table |
| Document | Row |
| Field | Column |

Remember that the Canvas inventory does not use this database — see "Answering the hard questions".

### The `resource` endpoint returns an empty list

Not a bug: the inventory projects live Kubernetes objects, and if the list is empty no `Component` is deployed:

```powershell
kubectl get components -A
```

Before step 7 this is empty and `GET /resource` returns `[]`. After the Service Catalog is installed it lists
the component and its exposed API — and if it is ever empty again, check that `Component` CR exists first.

### Secret passwords cannot be decoded in one PowerShell line

PowerShell will not run a .NET static call directly after a pipe. Wrap the `kubectl` call inside the decoder instead of piping into it:

```powershell
[System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String((kubectl get secret -n canvas canvas-keycloak -o jsonpath="{.data.admin-password}")))
```

---

## 11. Connect to the Canvas

Everything is `ClusterIP`/`LoadBalancer<pending>` and reached through port-forward. Run each in its own terminal:

| What | Command | URL |
|---|---|---|
| Keycloak admin console | `kubectl port-forward svc/canvas-keycloak 8080:8083 -n canvas` | <http://localhost:8080/auth/> |
| PostgreSQL (auth DB) | `kubectl port-forward svc/canvas-postgresql 5432:5432 -n canvas` | DBeaver, user `postgres` |
| Resource Inventory (TMF639) | `kubectl port-forward svc/resource-inventory 8082:80 -n canvas` | <http://localhost:8082> |
| Service Inventory MongoDB | `kubectl port-forward svc/canvas-svcinv-mongodb 27017:27017 -n canvas` | MongoDB Compass |
| Component Registry | `kubectl port-forward svc/canvas-compreg 8083:80 -n canvas` | <http://localhost:8083> |
| Service Catalog DB | `kubectl port-forward -n components svc/service-catalog-servicecatalogmanagement-db 15432:5432` | DBeaver, user `svccat`, DB `servicecatalog` |

Verify the inventory serves TMF639 v5 (before step 7 it returns `[]`; after the Service Catalog is installed it lists one component and its two exposed APIs):

```powershell
(Invoke-WebRequest http://localhost:8082/tmf-api/resourceInventoryManagement/v5/resource -UseBasicParsing).Content
```

```text
[{"id":"service-catalog-servicecatalogmanagement","category":"ODAComponent","name":"service-catalog-servicecatalogmanagement",…},
 {"id":"service-catalog-servicecatalogmanagement-metrics","category":"API",…},
 {"id":"service-catalog-servicecatalogmanagement-servicecatalogmanagement-v4","category":"API",…}]
```

Decode the Keycloak admin password (user is `admin`):

```powershell
[System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String((kubectl get secret -n canvas canvas-keycloak -o jsonpath="{.data.admin-password}")))
```

> [!note] The Resource Inventory API is **TMF639** and is a read-through projection over the Kubernetes API —
> it lists `Component` and `ExposedAPI` objects and returns `[]` when none exist. It does **not** use the
> MongoDB instance; that belongs to the canvas-info-service (TMF638 Service Inventory), a different API.

---

## 12. Recovering after a reboot

The cluster data lives on the Podman VM disk and survives restarts. You only need to bring the node back:

```powershell
podman machine start
podman start kind-control-plane
kubectl get nodes         # poll until Ready (~60 s; Keycloak is slowest)
```

> [!warn] Do **not** re-run `helm install` after a restart. The release already exists; a second install fails.
> Pods churn briefly (2–5 restarts) while the cluster settles; they return to `1/1` within about a minute.

The Service Catalog comes back with the cluster on its own — the `components` namespace, its Postgres PVC and
its `Component` all live in etcd. Check it with `kubectl get pods -n components` and `kubectl get components -n components`.

---

## 13. Troubleshooting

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
| Component stuck `In-Progress-CompCon`, `API_ENDPOINT` empty | Kind has no `istio-ingress` external IP, so the API operator cannot build URLs | set `api-operator-istio.configmap.publicHostname=127.0.0.1` (step 7.2) and restart the operator |
| Component still has the old (empty) API URL after the upgrade | The API operator caches `apiStatus` unless name/path/port/implementation changes | change one of those fields, or restart the operator (`kubectl rollout restart deploy/api-operator-istio -n canvas`) |
| Component pod `ImagePullBackOff` | Image not in Kind's containerd, or loaded under the wrong name | load it as `docker.io/library/<name>:<tag>` via `ctr -n k8s.io images import` (step 7.1) |
| `curl` to the API returns 404 at `…/v4` | The API serves collections only at `…/v4/<collection>` (e.g. `serviceSpecification`) | call the full collection URL (step 7.5) |
| `curl` to the API returns 301 | The gateway redirects HTTP 80 to HTTPS | forward port 443, or use `curl -L` |
| Seed Job shows `0/1` completions | Its `istio-proxy` sidecar never exits, so the Job is never "complete" | cosmetic — check the data or Job logs instead |

---

## 14. Resetting to a clean Canvas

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
