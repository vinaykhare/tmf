# M2 — Official Service Catalog Management (TMFC006) on ODA Canvas 1.2.6

Deploy TMF's official `servicecatalogmanagement` Helm chart **with default switches** (MCP server ON)
into the `components` namespace of the local ODA Canvas 1.2.6, then prove it works end to end.

- Chart: `oda-components/servicecatalogmanagement` **1.0.4** (appVersion 1.0.0)
  from the Helm repo `https://tmforum-oda.github.io/reference-example-components`
- Reference source: local clone `reference-example-components/` pinned at
  `daf9e3ad0db51fde6c9e15ff9fec7cd2a9bfe6ee` (read-only; the install itself comes from the Helm repo)
- Release name: **`svcat`** (5 chars — see the release-name constraint below)

## What the chart deploys (verified from the cloned chart 1.0.4)

| Workload | Implementation / port | Default |
|---|---|---|
| `svcat-svcatapi` | TMF633 Service Catalog — port 8080 | on |
| `svcat-svcqualapi` | TMF657 Service Quality — port 8080 | on |
| `svcat-svcatmcp` | MCP server (apiType `mcp`) — port 8080 | on (`component.MCPServer.enabled: true`) |
| `svcat-permissionspecapi` | TMF672 Roles and Permissions — port 8080 | on (`permissionspec.enabled: true`) |
| `svcat-metricsapi` | prometheus metrics — port 4000 | on |
| `svcat-mongodb` | `mongo:5.0.1`, PVC `svcat-mongodb-pv-claim`, database `tmf` | on |
| `svcat-roleinitialization`, `svcat-servicecataloginitialization` | init Jobs | on |
| `svcat-procflowapi` | TMF701 process flow | **off** (`processflow.enabled: false`) |

Exposed APIs created in the `Component` CR (`svcat-servicecatalogmanagement`):

- `svcat-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4` — TMF633
- `svcat-servicecatalogmanagement/tmf-api/serviceQualityManagement/v4` — TMF657
- `svcat-servicecatalogmanagement/mcp` — MCP server
- `svcat-servicecatalogmanagement/rolesAndPermissionsManagement/v5` — TMF672

**TMF633 base path is `/tmf-api/serviceCatalogManagement/v4/`** — from the source
`serviceCatalogMicroservice/implementation/api/swagger.yaml` (`basePath`). The source README prints
`serviceCatalog/v4` — that is a typo and would 404. Build the URL as
`http://localhost:<pf>/svcat-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4/serviceCatalog`.

## Release-name constraint (why `svcat`)

Kubernetes caps **named ports** at 15 characters (Service/container *names* are not capped — 63).
The chart names every port `<release>-<suffix>`:

| Suffix | Length | At release `svcat` |
|---|---|---|
| `-mongodb` (longest) | 8 | `svcat-mongodb` (12) |
| `-scapi`, `-sqapi`, `-scmcp`, `-prapi`, `-psapi` | 6 | 11 |

So this chart mathematically allows release ≤ 7 (7+8=15), but TMF's Canvas tutorial
(`oda-canvas/skills/canvas-ops-tutorial/references/03-deploy-component.md`) mandates the
**cross-chart safe maximum of 5 characters** (`pc1`, `pi1`, …) because other charts use longer
suffixes. The charts do not pre-validate; an overlong release fails at install with a raw API
validation error. **`svcat` (5) satisfies the documented rule and the chart ceiling.**

## Install

```powershell
$env:KIND_EXPERIMENTAL_PROVIDER = "podman"
helm repo update oda-components
helm install svcat oda-components/servicecatalogmanagement -n components --version 1.0.4
```

No `--set` overrides. Do **not** add `--wait` (istio sidecar startup makes it flaky); poll instead.

## Customising the OOTB config (local clone)

To change TMF's out-of-the-box config, install/upgrade from the pinned clone's chart directory instead of
the Helm repo — it has no dependencies (no `helm dependency build` needed). Keep the clone clean: put
overrides in a separate `-f` file.

```powershell
helm install svcat .\reference-example-components\charts\ServiceCatalogManagement -n components -f .\my-svcat-values.yaml
helm upgrade svcat .\reference-example-components\charts\ServiceCatalogManagement -n components -f .\my-svcat-values.yaml
```

Example overrides (chart README switches):

```yaml
component:
  MCPServer:
    enabled: false            # default on
permissionspec:
  enabled: false              # TMF669 Party Role instead of TMF672 (default on = TMF672)
processflow:
  enabled: true               # optional TMF701 Process Flow API (default off)
```

The published `servicecatalogmanagement-1.0.4.tgz` and this clone's chart are content-identical except
`Chart.yaml` packaging (comments stripped, field order) — verified 2026-12-17.

## Verification gates

| # | Gate | Command | Pass condition |
|---|---|---|---|
| G1 | Pods up | `kubectl get pods -n components` | app pods `2/2` Running; Jobs show `1/2` Completed (istio-proxy sidecar — cosmetic, judged by container exit, not pod phase) |
| G2 | MongoDB ping | `kubectl exec -n components deploy/svcat-mongodb -- mongosh --quiet --eval "db.adminCommand('ping')"` | `{ ok: 1 }` |
| G3 | Component CR | `kubectl get component svcat-servicecatalogmanagement -n components` + `kubectl describe` | CR exists; operator events show processing without error |
| G4 | ExposedAPIs | `kubectl get exposedapi -n components` | 4 entries: TMF633, TMF657, TMF672 (`apiType: openapi`) + servicecatalogmcp (`apiType: mcp`) |
| G5 | VirtualService | `kubectl get virtualservice -n components` | 5 exist (TMF633, TMF657, TMF672, mcp, metrics), gateway `canvas/component-gateway`, host `127.0.0.1` |
| G6 | TMF633 read | `kubectl port-forward svc/istio-ingress 8443:443 -n istio-ingress` then `curl.exe -sk -H "Host: 127.0.0.1" https://localhost:8443/svcat-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4/serviceCatalog` | HTTP 200 + JSON array, unauthenticated (gateway redirects HTTP→HTTPS, so use 443; the `Host: 127.0.0.1` header is required because `publicHostname=127.0.0.1` put that host in the VirtualService) |
| G7 | Write/persist | `curl -X POST …/serviceSpecification` with a `name`/`@type` payload, then GET it back; `mongosh` count | HTTP 201 with `id`/`href`; record reads back; `tmf.ServiceSpecification` count = 1 (the chart does **not** seed data — the init job only registers the event hub listener) |
| G8 | Resource inventory | `kubectl port-forward svc/resource-inventory 8082:80 -n canvas` → `curl http://localhost:8082/resource` | list no longer `[]` — includes the new component |
| G9 | MCP route (soft) | `curl -i http://localhost:8081/svcat-servicecatalogmanagement/mcp` | any non-404 response proves routing; full MCP/SSE handshake deferred (Istio operator does not special-case `mcp`) |
| G10 | Developer UI | browser `http://localhost:8081/svcat-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4/docs` | swagger-ui renders |

If G6 returns 401/403: get a token from Keycloak (`http://localhost:8080/auth/`) and retry with
`Authorization: Bearer <token>`.

## Known gotchas (expected, cosmetic)

- **`components` namespace has istio-proxy injection.** Job pods (`svcat-roleinitialization`,
  `svcat-servicecataloginitialization`, …) show `1/2` and never flip to `Completed` pod phase.
  Judge them by their container logs/exit, not the pod phase.
- **OTLP collector does not exist** (`observability-opentelemetry-collector.monitoring.svc.cluster.local`
  is not installed here). `svcatapi`, `svcqualapi` and metrics default `protobuffCollector.enabled: true`
  — trace export fails silently; functionality is unaffected. Upstream default, kept as-is.
- **Images pull straight from Docker Hub** — all 7 exist (`servicecatalogapi:1.0.0`,
  `servicequalityapi:1.0.0`, `permissionspecapi:1.0.0`, `servicecataloginitialization:1.0.0`,
  `servicecatalogmanagement-roleinitialization:1.0.0`, `servicecatalogmetrics:1.0.0`,
  `servicecatalogmcp:1.0.1`). No podman save/cp dance.
- **Failed Helm release poisons retries.** To retry: `helm uninstall svcat -n components` and delete
  the PVC `svcat-mongodb-pv-claim` (old mongo data would otherwise mismatch the new password).

## Result (2026-12-16 / 17)

Installed `svcat` (chart 1.0.4) into `components` with defaults. **All 10 gates pass:**

- G1: all 7 svcat pods `2/2 Running`; both init Jobs `Completed`.
- G2: `svcat-mongodb` ping `{ ok: 1 }`; database `tmf` present.
- G3: `Component` `svcat-servicecatalogmanagement` → **STATUS Complete**; `identityConfig.listenerRegistered: true`.
- G4: 5 ExposedAPIs `true` — TMF633, TMF657, TMF672 (`openapi`) + `servicecatalogmcp` (`mcp`) + metrics.
- G5: 5 VirtualServices, gateway `canvas/component-gateway`, host `127.0.0.1`.
- G6: `GET …/tmf-api/serviceCatalogManagement/v4/serviceCatalog` → **HTTP 200** `[]`, unauthenticated, via
  `https://localhost:8443` + `Host: 127.0.0.1`.
- G7: `POST …/serviceSpecification` → **HTTP 201** with `id`/`href`; read back via GET; MongoDB
  `tmf.ServiceSpecification` count = 1. (The chart does **not** seed catalog data — the init job only
  registers the event hub listener. The chrome DELETE returned 500 upstream — not investigated, not blocking.)
- G8: resource inventory `…/tmf-api/resourceInventoryManagement/v5/resource` lists `svcat-servicecatalogmanagement`
  (`deploymentStatus: Complete`, `resourceStatus: available`).
- G9: `GET …/mcp` → **406 Not Acceptable** with `mcp-session-id` header (correct for a plain GET on an MCP
  server; routing proven). Full SSE handshake deferred.
- G10: developer UI `…/tmf-api/serviceCatalogManagement/v4/docs/` → **200**.

### Environment issue found and fixed during M2

The `istio-ingress` pod (namespace `istio-ingress`) was in `ImagePullBackOff`: its injected proxy container
has `imagePullPolicy: Always` and re-pulls `registry.istio.io/release/proxyv2:1.30.3`, which now returns
403 (the image is already in the node's containerd). Pre-existing (pod age 3d6h — the same registry 403
that forced the Istio Helm repo switch to blob.istio.io). Fixed with:

```
kubectl patch deployment istio-ingress -n istio-ingress --type=json -p '[{"op":"replace","path":"/spec/template/spec/containers/0/imagePullPolicy","value":"IfNotPresent"}]'
```

The replica then became `1/1 Running` and Envoy ready. This patch is a local override; it is lost if the
gateway chart is reinstalled. Documented in the runbook chapter 14 warning and in `AGENTS.md`.

### Notes

- The Gateway redirects HTTP(80)→HTTPS(443) and the VirtualService host is `127.0.0.1` (from
  `publicHostname=127.0.0.1`): always call via 443 with `Host: 127.0.0.1`.
- `istio-ingress` Service is in namespace `istio-ingress` (not `canvas`), type `LoadBalancer`/`<pending>`
  (settled cosmetic fact).
- Helm repo cache is per-session: run `helm repo update` (or `helm repo add oda-components …`) first.

## Catalog data — CFS / RFS and decomposition (verified 2026-12-17)

All calls go through the ingress gateway (`kubectl port-forward svc/istio-ingress 8443:443 -n istio-ingress`,
`https://localhost:8443/...` with `-H "Host: 127.0.0.1"` and `curl.exe -sk`). Base path:
`/svcat-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4`.

### TMF633 object model in this image (from `swagger.yaml`)

| Resource | Key fields |
|---|---|
| `serviceSpecification` | `name` (required), `description`, `isBundle`, `lifecycleStatus`, `version`, `validFor`, `@type`/`@baseType`/`@schemaLocation` |
| `serviceCandidate` | `name` + `serviceSpecification` (required), `category[]`, `lifecycleStatus`, `version` |
| `serviceCategory` | `name` (required), `isRoot`, `parentId`, `category[]`, `serviceCandidate[]` |
| `serviceCatalog` | `name` (required), `category[]`, `lifecycleStatus`, `version` |

Relationship: **specification → candidate → category → catalog**. CFS/RFS are both `serviceSpecification`s.
`@type` is a free string in this schema (no enum) — it can carry the CFS/RFS marker (`@type: "CFS"` /
`"RFS"` was accepted and persisted). `isBundle: true` marks a CFS bundle.

### What works / what is broken in image `servicecatalogapi:1.0.0`

- **POST (create) and GET (list, by id) work.**
- **PATCH and DELETE are broken** (upstream bug): `swaggerUtils.getResourceId is not a function` — the
  services call it but `swaggerUtils.js` does not export it; the error handler then throws
  `ERR_HTTP_INVALID_STATUS_CODE`, giving HTTP 500/503.
- **No `serviceSpecRelationship`** in this trimmed swagger (the official TMF633 v4 spec has it, with
  `relationshipType`, `role`, `@referredType`). `strict_schema: true` rejects it with
  `400 Property: serviceSpecRelationship not allowed in resource`. **So decomposition rules cannot be
  modelled through the API of this image.**
- **`importJob` / `exportJob`** exist as API paths but only store a document — no import engine.
- Workaround to change/delete a record: MongoDB directly
  `kubectl exec -n components deploy/svcat-mongodb -c svcat-mongodb -- mongosh tmf --eval 'db.ServiceSpecification.deleteOne({id:"…"})'`,
  or recreate the record. (Bypasses the API; fine for local learning.)

### Demo catalog created 2026-12-17 (live in `tmf` DB)

| Resource | Name | id |
|---|---|---|
| serviceSpecification (RFS) | `RFS_FTTH_Access` (`@type: "RFS"`, `isBundle: false`) | `7c226033-c1f8-414a-a66e-05ea5c70ab42` |
| serviceSpecification (CFS) | `CFS_Fiber_Broadband` (`@type: "CFS"`, `isBundle: true`) | `1d878ca6-fb35-4375-9817-ac9f3829013c` |
| serviceCategory | `Fiber Services` | `de6d2d26-4b22-4afd-8b3c-9469f5d395a0` |
| serviceCandidate | `CFS_Fiber_Broadband candidate` → spec CFS, category Fiber Services | `8c21a76b-1fa7-49c0-9289-2824cdc6bfe2` |
| serviceCatalog | `Service Catalog` → category Fiber Services | `16bbea08-3289-4157-bc80-d9d3b00e670f` |

### Getting true decomposition via the local clone

The official image is a trimmed reference implementation. To support real decomposition
(`serviceSpecRelationship` CFS → RFS), customise from the local clone (step 15):

1. Add `serviceSpecRelationship` (`ServiceSpecRelationship` definition from the official TMF633 v4
   spec) to `source/ServiceCatalogManagement/serviceCatalogMicroservice/implementation/api/swagger.yaml`,
   or set `strict_schema: false` in `implementation/config.json` to let extra fields through (not
   recommended — validation off).
2. Build the API image with the change and point the chart at it, or run the service from the clone.
3. Upgrade the release from the local clone (`helm upgrade svcat .\reference-example-components\charts\ServiceCatalogManagement ...`).

Alternatively wait for the next official chart/image, or use the SOM (TMFC007) for the decomposition flow.
