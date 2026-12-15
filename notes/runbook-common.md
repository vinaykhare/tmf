# Shared chapters — common to every Canvas version

Content that does not change between releases: what the Canvas is, the operator model, the
hard questions, the FAQ and the istio-ingress appendix. The version manuals include these
chapters verbatim, so edit them here and rebuild every runbook.

`tools/build_runbook.py` publishes this file as the **Common** entry in the version switcher.

---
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

1. **Deploy a component** — you install a chart that creates a `Component` in the `components` namespace (in the 1.2.6 manual: the Service Catalog, TMFC006). The component operator sees it and creates child resources.
2. **API exposure** — the API operator turns each `ExposedAPI` into a `VirtualService` attached to `component-gateway`, so `istio-ingress` can route to it. On Kind it needs `publicHostname` set (see the 1.2.6 manual, step 7.2).
3. **Identity** — the identity operator creates a Keycloak client so the API can be secured with OAuth2 tokens.
4. **Inspect inventory** — the resource inventory API records what is running; you query it on `localhost:8082` via port-forward.
5. **Reach a database** — PostgreSQL (auth data), MongoDB (service inventory) and the component's own Postgres (e.g. the Service Catalog's, `localhost:15432`) are internal-only; port-forward tunnels them to DBeaver and Compass.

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
- When you deploy a component, everything it owns — its Deployment, Service, PVCs and databases — lives in the `components` namespace under its own names. The Service Catalog (TMFC006) is the live example: its own Postgres StatefulSet and PVC, reached on `localhost:15432`, database `servicecatalog`.

A component that needs storage declares it in its own Helm chart or manifests. It must never write to `canvas-postgresql` or the Canvas MongoDB: those are owned by the Canvas release and will be recreated or upgraded out from under you.

[!warn] The one exception is deliberate integration, not storage: a component may be granted a Keycloak client by the identity operator, and may register itself in the Canvas inventory by declaring `ExposedAPI`. That is the Canvas acting on the component's behalf, not the component reaching into Canvas databases.

## 4. Common questions and gotchas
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

Not a bug. The inventory projects live Kubernetes objects, and no `Component` is deployed yet:

```powershell
kubectl get components -A
```

Once a component exists, `GET /resource` returns entries (the Service Catalog shows up as one `ODAComponent` resource
plus an `API` resource per exposed API). If it is ever empty again, check that `Component` CR exists first.

> [!note] A Component CR also carries a traffic-routing effect: the component operator and API operator expand it
> into the child objects (ExposedAPI, VirtualService) that appear in the inventory and in Istio. A missing Component
> means none of that exists.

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

