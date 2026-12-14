# M1 outcome — Service Catalog (TMFC006 / TMF633) running on the Canvas 1.2.6

Executed and verified 2026-12-14. The first ODA business component is deployed, the Canvas wired it,
and TMF633 answers through the API gateway.

## Verified end to end

| # | Check | Result |
|---|---|---|
| 1 | `helm install` the component chart into `components` | 3 pods Running (api + istio-proxy, db) |
| 2 | Component CR accepted by the component operator | `DEPLOYMENT_STATUS: Complete` |
| 3 | Canvas created the child ExposedAPIs | 2 (`…-v4` and `…-metrics`) |
| 4 | Canvas built the API URL | `https://127.0.0.1/service-catalog-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4` |
| 5 | API operator wrote a VirtualService | on `canvas/component-gateway`, host `127.0.0.1`, to our Service:8080 |
| 6 | `GET /serviceSpecification` **through the gateway** | 200, both seeded specs |
| 7 | `GET /serviceSpecification/{id}` through the gateway | 200, `reliesOn` relationship intact |
| 8 | `POST /serviceSpecification` through the gateway | **201** |
| 9 | restarted the API pod | catalog data still there (Postgres PVC) |

## What was built

```
components/service-catalog/
  app/                    Bun + Express TMF633 implementation
    src/server.js         routes; accepts both "/" and the Canvas-prefixed path
    src/specifications.js TMF633 <-> SQL mapping, transactional writes
    src/seed.js           seeds CFS_Fiber_Broadband -> reliesOn -> RFS_FTTH_Access via the API
    src/db.js             pool + wait-for-DB
    schema.sql            Postgres schema
    Dockerfile            oven/bun:1.4.5-slim, runs as the unprivileged bun user
  chart/                  Helm chart
    templates/component.yaml         the Component CR (ODA v1)
    templates/api.yaml               Deployment + Service + schema initContainer
    templates/postgres.yaml          Secret + PVC + StatefulSet + Service
    templates/seed-job.yaml          Job (waits for the API, then seeds)
    templates/schema-configmap.yaml  ships schema.sql
    templates/_helpers.tpl           password that survives `helm upgrade`
```

## Does TM Forum define the table structure?

**No.** TMF Open APIs standardise the *interface* (the TMF633 v4 Swagger), and the SID model defines
entities and relationships — but there is no published SQL schema. `schema.sql` is our implementation:
columns mirror the TMF633 v4 resource definitions one-for-one, so a row round-trips to the API shape.
Every field name in the SQL comment header is traceable to the Swagger.

## Four issues hit, and what each taught

### 1. The API URL was empty on kind (the predicted risk)
`In-Progress-CompCon`, `API_ENDPOINT` empty. Cause: the Istio API operator builds the URL from the
`istio-ingress` Service `status.loadBalancer`, which kind never populates. The operator raised a retry,
not a failure, matching the source (`apiOperatorIstio.py:1225`).

**Fix (supported, declarative):**
```powershell
helm upgrade canvas oda-canvas/canvas-oda -n canvas --reuse-values --version 1.2.6 `
  --set api-operator-istio.configmap.publicHostname=127.0.0.1
```
**Then restart the operator** — a ConfigMap change does not recreate the pod, so the old pod keeps
running without the new value:
```powershell
kubectl rollout restart deploy/api-operator-istio -n canvas
```

### 2. The operator caches status and will not recompute the URL
`apiOperatorIstio.py:169-176`: if `name`, `path`, `port` and `implementation` are unchanged, the handler
**returns the existing status** and never re-derives the URL. Tweaks that do not change those fields
(component version, annotations) do nothing. To force a recompute, change one of them — we changed the
component name, saw the URL appear, then reverted.

### 3. The gateway forwards the path unchanged — no rewrite
The VirtualService matches `prefix: /<release>-<component>/tmf-api/...` and routes **without** a
`rewrite`, so the app receives the full prefix. The app now mounts its router on any path ending at the
TMF base (`server.js`), so it answers both behind the gateway and when called directly.

### 4. `helm upgrade` regenerated the Postgres password
`randAlphaNum` is evaluated on every render, but the PVC keeps the password the server was initialised
with → `password authentication failed for user "svccat"` on the second upgrade. Fixed with
`_helpers.tpl`: the password is taken from values if set, else reused from the live Secret via `lookup`,
else generated. **The DB must be reinitialised once** if the Secret and the PVC have already diverged
(delete the PVC and reinstall).

Also caught by a probe: `POST` with an omitted `version` wrote an explicit `NULL`, overriding the column
default. Defaulted columns are now omitted from the INSERT so the DB default applies.

## Building and deploying locally (no registry)

`kind load docker-image` needs the Docker CLI, which is not on this machine. Provider-neutral route:

```powershell
podman build -t localhost/tmf633-service-catalog:0.1.0 components/service-catalog/app
podman tag localhost/tmf633-service-catalog:0.1.0 docker.io/library/tmf633-service-catalog:0.1.0
podman save -o "$env:TEMP\img.tar" docker.io/library/tmf633-service-catalog:0.1.0
podman cp "$env:TEMP\img.tar" kind-control-plane:/tmp/img.tar
podman exec kind-control-plane ctr -n k8s.io images import /tmp/img.tar
```

> [!warn] The image **must** be imported under the fully-qualified name the manifest requests
> (`docker.io/library/tmf633-service-catalog:0.1.0`). Importing it as `localhost/...` gives
> `ImagePullBackOff`, because the kubelet resolves a bare name to `docker.io/library/`.

## Next: M2 — Service Order (TMFC007 / TMF641)

The catalog now has `CFS_Fiber_Broadband → reliesOn → RFS_FTTH_Access`, which is exactly what SOM needs.
M2 will declare a `DependentAPI` on TMF633 and implement `POST /serviceOrder`.
