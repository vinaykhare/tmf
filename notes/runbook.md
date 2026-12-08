# ODA Canvas — Local Setup Runbook (prose source)

This markdown is the authored content for the runbook body of `oda-notes.html`.
`tools/build_runbook.py` parses it into `notes/extracted/runbook.json`, which the
page renders. Edit HERE, not in the JSON.

Format: `## N. Title` starts a step; `### ...` is a subsection inside it.
Fenced code blocks become copy buttons. `[!note]`, `[!warn]`, `[!why]` and
`[!check]` callouts are rendered as coloured boxes.

---

## 1. Prerequisites
Install these once. All of them must be on `PATH` before anything else works.

```powershell
podman --version
kind --version
kubectl version --client
helm version
```

- **Podman Desktop** — from the Software Center. It supplies the Linux VM (WSL backend) that runs the cluster.
- **Kind, kubectl, Helm** — if missing, install from PowerShell:

```powershell
# Kind
curl.exe -Lo "$env:LOCALAPPDATA\Microsoft\WindowsApps\kind.exe" https://kind.sigs.k8s.io/dl/v0.22.0/kind-windows-amd64

# kubectl
curl.exe -Lo "$env:LOCALAPPDATA\Microsoft\WindowsApps\kubectl.exe" https://dl.k8s.io/release/v1.30.0/bin/windows/amd64/kubectl.exe

# Helm
curl.exe -Lo helm.zip https://get.helm.sh/helm-v3.15.0-windows-amd64.zip
Expand-Archive -Path helm.zip -DestinationPath . -Force
Move-Item -Path .\windows-amd64\helm.exe -Destination "$env:LOCALAPPDATA\Microsoft\WindowsApps\helm.exe" -Force
Remove-Item -Recurse -Force helm.zip, windows-amd64
```

[!note] TM Forum recommends 16 GB RAM. A single-node cluster works in 8 GB, which is the practical minimum on a developer laptop.

## 2. Understand what you are building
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

1. **Deploy a component** — you `kubectl apply` a `Component` into the `components` namespace. The component operator sees it and creates child resources.
2. **API exposure** — the API operator turns each `ExposedAPI` into a `VirtualService` attached to `component-gateway`, so `istio-ingress` can route to it.
3. **Identity** — the identity operator creates a Keycloak client so the API can be secured with OAuth2 tokens.
4. **Inspect inventory** — the resource inventory API records what is running; you query it on `localhost:8082` via port-forward.
5. **Reach a database** — PostgreSQL (auth data) and MongoDB (service inventory) are internal-only; port-forward tunnels them to DBeaver and Compass.

### Why nothing has an external IP

A local Kind cluster runs no cloud provider, so a `Service` of type `LoadBalancer` has nobody to ask for a public address. It waits forever at `EXTERNAL-IP <pending>`. This is not a failure. Everything in this runbook reaches the cluster through `kubectl port-forward`, which tunnels straight to the pod and ignores the Service type entirely. The separate question of which type `istio-ingress` should be is answered in the appendix.

## 3. Answering the hard questions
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

## 4. Give the Podman VM enough memory
By default the Podman machine gets only 2 GB, which the Canvas will exhaust. Raise it through WSL configuration.

```powershell
Set-Content -Path "$env:USERPROFILE\.wslconfig" -Value "[wsl2]`nmemory=8GB"
Get-Content "$env:USERPROFILE\.wslconfig"
```

Expected output:

```text
[wsl2]
memory=8GB
```

[!warn] The new value takes effect only after the VM is restarted (`podman machine stop` then `podman machine start`). `podman machine list` keeps reporting the old 2 GiB figure even afterwards — it reports stored metadata, not the live VM. To see the real value, run `podman machine ssh "free -m"` and check `MemTotal`.

## 5. Start the Podman VM
```powershell
podman machine start
```

Verify the engine is reachable. This must not print a connection error:

```powershell
podman info
```

[!why] `podman machine start` starts the WSL VM and the Podman engine only. It does **not** start Kubernetes — the Kind node container stays stopped. Starting the cluster is a separate step (see step 4).

## 6. Start (or create) the Kind cluster
Tell Kind to use Podman as its container runtime. Set this in every new shell:

```powershell
$env:KIND_EXPERIMENTAL_PROVIDER="podman"
```

**If the cluster already exists** (the normal case after a reboot), just start its node:

```powershell
podman start kind-control-plane
kubectl get nodes
```

**Only if the cluster does not exist yet**, create it with the config file in `configs/`:

```powershell
kind create cluster --config kind-config.yaml
```

Wait for the API server. `Ready` is the signal that everything below will work:

```text
NAME                 STATUS   ROLES           AGE    VERSION
kind-control-plane   Ready    control-plane   116d   v1.29.2
```

[!warn] `kind get clusters` prints `kind` even while the node is stopped, so it is **not** proof that the cluster is usable. `kubectl get nodes` returning `Ready` is the only reliable check. If kubectl fails with `connection refused` on port 53680, the node is stopped — run `podman start kind-control-plane`.

[!note] Cluster data survives a VM restart: pods, PVCs and Helm releases all come back. You never need to reinstall the Canvas — only restart the node.

## 7. Install Istio
Add the Helm repositories the Canvas depends on:

```powershell
helm repo add jetstack https://charts.jetstack.io
helm repo add bitnami https://charts.bitnami.com/bitnami
helm repo add istio https://istio-release.storage.googleapis.com/charts
helm repo update
```

Install the control plane:

```powershell
kubectl create namespace istio-system
helm install istio-base istio/base -n istio-system
helm install istiod istio/istiod -n istio-system --wait
```

Install the ingress gateway:

```powershell
kubectl create namespace istio-ingress
kubectl label namespace istio-ingress istio-injection=enabled
helm install istio-ingress istio/gateway -n istio-ingress --set labels.app=istio-ingress --set labels.istio=ingressgateway --wait --timeout 10m
```

[!warn] The install can exceed even a 10-minute timeout and report `Error: INSTALLATION FAILED: context deadline exceeded`, while the pod is actually running fine. Check the pod, then the release, before reacting:

```powershell
kubectl get pods -n istio-ingress
helm list -n istio-ingress
```

If `helm list` shows `failed` but the pod is `Running`, reinstall cleanly:

```powershell
helm uninstall istio-ingress -n istio-ingress
helm install istio-ingress istio/gateway -n istio-ingress --set labels.app=istio-ingress --set labels.istio=ingressgateway --wait --timeout 10m
```

`helm list -n istio-ingress` should now show `deployed`.

### Set the gateway to ClusterIP

A local Kind cluster has no cloud provider, so a `LoadBalancer` service never receives an external IP and stays `<pending>` forever. The Canvas refuses to install in that state, so switch the gateway to `ClusterIP` first:

```powershell
helm upgrade istio-ingress istio/gateway -n istio-ingress --set labels.app=istio-ingress --set labels.istio=ingressgateway --set service.type=ClusterIP
```

```powershell
kubectl get svc -n istio-ingress
```

```text
NAME            TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)
istio-ingress   ClusterIP   10.96.165.93    <none>        15021/TCP,80/TCP,443/TCP
```

[!why] The Canvas pre-install check accepts only `LoadBalancer` **with an external IP** or `ClusterIP`. `NodePort` is rejected outright, and `LoadBalancer` stays pending locally. `ClusterIP` is the only type that passes without a cloud load balancer.

[!check] Expected end state: `TYPE` is `LoadBalancer` with `EXTERNAL-IP <pending>`. This looks like a failure but is normal — see "Why istio-ingress shows LoadBalancer" below. Everything still works through port-forward.

## 8. Install the ODA Canvas
Register the Canvas Helm repository:

```powershell
helm repo add oda-canvas https://tmforum-oda.github.io/oda-canvas
helm repo update oda-canvas
helm search repo oda-canvas
```

The search result confirms the chart is visible:

```text
oda-canvas/canvas-oda   1.2.5   v1   A Helm of helm to orchestrate the ODA installation
```

Install the umbrella chart:

```powershell
helm install canvas oda-canvas/canvas-oda -n canvas --create-namespace --set=canvas-vault.enabled=false --set=secretsmanagement-operator.enabled=false
```

[!why] Vault and the secrets-management operator are disabled because they are not needed for this local setup. With Vault absent the operator cannot start, so switching it off keeps the install honest about what is running.

If the install times out, inspect before retrying:

```powershell
kubectl get pods,jobs -n canvas
kubectl describe pod <pod-name> -n canvas
```

[!warn] A failed Helm release cannot be resumed by running `helm install` again. Purge the release record and hanging resources first, then reinstall:

```powershell
kubectl delete secret -n canvas -l owner=helm,name=canvas
```

If PostgreSQL logs `password authentication failed for user "bn_keycloak"`, a previous install left its PVC behind. Delete the release and `data-canvas-postgresql-0`, then reinstall.

### Verify the Canvas

```powershell
kubectl get pods,jobs -n canvas
kubectl get crd | Select-String "oda.tmforum.org"
kubectl get namespaces
```

Expect every pod `1/1 Running` or `Completed`, the `*.oda.tmforum.org` CRDs present, and the `canvas` and `components` namespaces created.

[!check] One pod is expected to stay unhealthy: `canvas-smanop` in `CreateContainerConfigError`. It is the secrets-management operator, which needs the Vault we disabled. It is idle and blocks nothing.

[!note] **Do not install cert-manager separately.** The Canvas chart installs its own (`canvas-cert-manager*` in the `cert-manager` namespace). A standalone install leaves certificates and leases that make the post-install hook fail with `x509: certificate signed by unknown authority`. If one is present, remove it and delete the `data-canvas-postgresql-0` PVC before reinstalling.

## 9. Connect to the Canvas
Kind cannot route external traffic to the cluster, so reach services with `kubectl port-forward`. Each command holds the terminal open while in use — run each in its own window.

```powershell
# Keycloak admin console  ->  http://localhost:8080/auth/
kubectl port-forward svc/canvas-keycloak 8080:8083 -n canvas

# PostgreSQL (auth database)  ->  DBeaver / any SQL client on localhost:5432
kubectl port-forward svc/canvas-postgresql 5432:5432 -n canvas

# Resource Inventory API  ->  http://localhost:8082
kubectl port-forward svc/resource-inventory 8082:80 -n canvas

# Service inventory MongoDB  ->  MongoDB Compass on localhost:27017
kubectl port-forward svc/canvas-svcinv-mongodb 27017:27017 -n canvas
```

[!note] `canvas-keycloak` and `resource-inventory` are also `LoadBalancer` and also stay `<pending>`. That does not block anything — port-forward bypasses the service's external IP entirely.

Read credentials from their Secrets rather than storing them in notes:

```powershell
# Keycloak admin password (user: admin)
[System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String((kubectl get secret -n canvas canvas-keycloak -o jsonpath="{.data.admin-password}")))

# PostgreSQL password (user: postgres)
[System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String((kubectl get secret -n canvas canvas-postgresql -o jsonpath="{.data.postgres-password}")))
```

## 10. Deploy a component
There is currently **no component deployed**: `kubectl get components -A` returns nothing, and the `components` namespace holds only Istio config maps. To host a business component, apply its `Component` resource into that namespace and let the operators wire it up:

```powershell
kubectl get components -A
kubectl get exposedapis -A
kubectl get dependentapis -A
```

[!why] The component operator watches the `components` namespace. Creating a `Component` triggers decomposition into `ExposedAPI` / `IdentityConfig` resources, and the API operator then creates the Istio `VirtualService` behind `canvas/component-gateway`. No `VirtualService` exists until a component is deployed.

[!check] When a component is running, its service appears under `kubectl get svc -n components` and is reachable the same way, e.g. `kubectl port-forward svc/<component-service> 8085:<port> -n components`.

## 11. Recovering after a reboot
The short version of steps 6–7. Run these in order and wait for `Ready`.

```powershell
podman machine start
podman info
$env:KIND_EXPERIMENTAL_PROVIDER="podman"
podman start kind-control-plane
kubectl get nodes
kubectl get pods -n canvas
```

[!note] Pods restart briefly after the node comes back and settle within about a minute; Keycloak is the slowest. Seeing `0/1` or a few restarts immediately after start is normal.

[!check] A healthy cluster looks like this:

```text
kubectl get pods -n canvas
  12 Running   2 Completed   1 CreateContainerConfigError (canvas-smanop)

kubectl get svc istio-ingress -n istio-ingress
  istio-ingress   LoadBalancer   10.96.165.93   <pending>
```

## 12. Common questions and gotchas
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

No. Everything Helm created lives in etcd inside the node container, on the Podman VM's disk. Only the node needs restarting (step 6). Re-running `helm install` against an existing release fails.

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

Remember that the Canvas inventory does not use this database — see step 3.

### The `resource` endpoint returns an empty list

Not a bug. The inventory projects live Kubernetes objects, and no `Component` is deployed yet:

```powershell
kubectl get components -A
```

Once a component exists, `GET /resource` returns entries.

### Secret passwords cannot be decoded in one PowerShell line

PowerShell will not run a .NET static call directly after a pipe. Wrap the `kubectl` call inside the decoder instead of piping into it:

```powershell
[System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String((kubectl get secret -n canvas canvas-keycloak -o jsonpath="{.data.admin-password}")))
```

## Appendix: why istio-ingress shows LoadBalancer while Helm says ClusterIP
This is the most confusing part of the local setup, so it is recorded here rather than left as a mystery.

| Stage | istio-ingress type | Result |
| --- | --- | --- |
| Default | `LoadBalancer` | Pre-install check fails: no external IP, `BackoffLimitExceeded` |
| First attempt | `NodePort` | Pre-install check rejects `NodePort` outright |
| Fix applied | `ClusterIP` | Pre-install check passes, Chart installs |

After the install, the live service reads `LoadBalancer` again even though Helm's stored values say `ClusterIP`. The Canvas chart runs a post-install hook that patches the gateway back:

```powershell
helm get values istio-ingress -n istio-ingress
kubectl get svc istio-ingress -n istio-ingress
kubectl logs job/canvas-loadbalancer-svc-istio-ingress -n canvas
```

```text
# helm get values ...          ->  service: {type: ClusterIP}
# kubectl get svc ...          ->  TYPE=LoadBalancer, EXTERNAL-IP <pending>
# job logs                     ->  Service patched to LoadBalancer type.
```

[!why] `charts/api-operator-istio/templates/EnableIstioLB.yaml` defines a `post-install,post-upgrade` hook that patches `istio-ingress` to `LoadBalancer`. It runs after the pre-install check has already passed, so the check and the final state disagree. This is expected and harmless locally: routing happens inside the cluster, and access uses port-forward.

[!warn] `helm upgrade` of the Canvas re-runs this hook. Do not be surprised to see the service flip back to `LoadBalancer` after any Canvas upgrade.
