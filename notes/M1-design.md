# M1 — First ODA Components: Service Catalog (TMFC006/TMF633) then Service Order (TMFC007/TMF641)

Design notes for the first real components on the local Canvas 1.2.6. Written before any code, so the
decisions are reviewable.

## 1. Build order, and why

**Catalog first, then Service Order** — the order the user proposed is the right one:

1. A service order is *unintelligible* without a catalog. TMF641 `serviceOrderItem` refers to a service
   by `service.id` plus `serviceSpecification`; without a spec in the catalog there is nothing to order.
2. SOM's own ODA definition says it works "using the catalog and technical inventory" to pick an RFS. The
   catalog is SOM's dependency, not the other way round.
3. It gives us a clean, cheap proof of the whole Canvas plumbing (Component CR → ExposedAPI →
   VirtualService → gateway → TMF API) before we attempt orchestration.

## 2. Component chart layout (both components)

Model: copy `feature-definition-and-test-kit/testData/productcatalog-v1/` wholesale and change names/APIs.
That chart already proves the pattern on this Canvas (Component CR + app Deployment + Service + mongo +
init Job).

```
components/
  service-catalog/                 # TMFC006
    Chart.yaml
    values.yaml                    # component.id/name, image, apis
    templates/
      component-servicecatalog.yaml   # the Component CR (v1)
      deployment-api.yaml             # the TMF633 API app
      service-api.yaml
      job-seed.yaml                   # seeds the sample catalog at install
  som/                             # TMFC007 (M2)
```

### Component CR — key fields per component

| Field | Service Catalog (TMFC006) | Service Order (TMFC007) |
|---|---|---|
| `componentMetadata.id` | `TMFC006` | `TMFC007` |
| `.functionalBlock` | `Production` | `Production` |
| `exposedAPIs[0].id` | `TMF633` | `TMF641` |
| `exposedAPIs[0].name` | `servicecatalogmanagement` | `serviceordermanagement` |
| `specification[].url` | `https://raw.githubusercontent.com/tmforum-apis/TMF633_ServiceCatalog/main/TMF633-ServiceCatalog-v4.0.0.swagger.json` | `https://raw.githubusercontent.com/tmforum-apis/TMF641_ServiceOrder/main/TMF641-ServiceOrdering-v4.2.0.swagger.json` |
| `path` | `/<release>-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4` | `/<release>-serviceordermanagement/tmf-api/serviceOrdering/v4` |
| `port` | 8080 | 8080 |
| `dependentAPIs` | none | TMF633 (catalog), TMF638 (service inventory) |

The OAS file names were verified to exist in both repositories. TMF641 v4.2.0 is the newest
Service Ordering swagger in `TMF641_ServiceOrder`.

## 3. The sample catalog (seed data)

Deliberately tiny, and matched to the mock's fibre-broadband story so M2 has something to order:

| Spec | Type | Notes |
|---|---|---|
| `CFS_Fiber_Broadband` | Customer Facing Service | Has `serviceSpecRelationship` → RFS with `relationshipType: reliesOn` |
| `RFS_FTTH_Access` | Resource Facing Service | The RFS the SOM will select |

Seeded through the **TMF633 API itself** (POST `/serviceSpecification` in the install Job), not by writing
to a database — so the seeded data is guaranteed consistent with the implementation.

## 4. Storage decision — final: own Postgres

The mock was stateless. Our catalog needs to remember specs, so it needs storage. Three options:

| Option | Effort | Fidelity | Chosen |
|---|---|---|---|
| In-memory + seed Job | lowest | resets on pod restart | rejected |
| Own MongoDB in the chart | medium | persists | rejected |
| PostgreSQL in the chart | medium | persists, extra pod | **yes** |

Decision: **the component owns a PostgreSQL StatefulSet + PVC in its own chart** (`postgres.yaml`,
database `servicecatalog`, user `svccat`). Persistence is proven: the seed data survives pod restarts and a
full cluster restart (the PVC lives on the Kind node disk). This also exercises the "components bring
their own storage" rule for real — the component never touches `canvas-postgresql` or the Canvas MongoDB.

> [!note] A chart `lookup()` keeps the DB password stable across `helm upgrade` (it reuses the existing
> Secret value — see `_helpers.tpl`). Details and the failure mode without it are in `M1-outcome.md` #4.

## 5. The application

One small Node.js/Express service per component (same image, `API=633` / `API=641`), because:

- the mock was Node, so we are re-using a known-good runtime;
- Express + the TM Forum swagger needs no code generation for the subset we serve;
- it keeps the diff readable.

Served routes for M1 catalog: `GET/POST /serviceSpecification`, `GET /serviceSpecification/{id}`,
`GET/POST /serviceCandidate` (optional). That is enough for SOM to read specs and for us to verify the
API end to end.

## 6. Verification plan

1. `kubectl get components -n components` → `COMPLETE` (not `In-Progress`).
2. `kubectl get exposedapis -n components` → two entries with a non-empty `apiStatus.url`.
3. `kubectl get virtualservices -n canvas` (or `-n components`) → one per exposed API.
4. Through the gateway via port-forward on `istio-ingress`:
   `GET /<component>/tmf-api/serviceCatalogManagement/v4/serviceSpecification` → the seeded specs.
5. `GET` the resource inventory on 8082 → the new component now appears (it was `[]` before). This also
   proves the "empty list is not a bug" note in the manual.
6. M2: POST a `serviceOrder` referencing `CFS_Fiber_Broadband`; expect SOM to resolve the RFS from the
   catalog and return an order in `acknowledged`.

## 7. Risks and open questions (confirmed with the user before building)

- **Gateway URL on kind.** The upstream 1.2.6 notes say the API operator builds ExposedAPI URLs from the
  ingress address, and on kind there is none — components can stick at `In-Progress-CompCon`. Our install
  used `preqrequisitechecks.istio=false` and left `istio-ingress` at `LoadBalancer/<pending>`. **We may
  need the `kubectl patch svc istio-ingress --subresource=status` IP trick** from the upstream local-demo
  doc. This is the first thing to check if `apiStatus.url` comes back empty.
- **OAS content type.** TM Forum swaggers are Swagger 2.0; the 1.2.6 API operator handles both, but
  `OASValidation` is left **off** in our chart to avoid a validation rabbit hole on the first pass.
- **Image distribution.** kind cannot pull a locally built image unless it is `kind load docker-image`'d
  or pushed to a registry. Plan: build locally, `kind load docker-image`, `imagePullPolicy: IfNotPresent`.
- **Scope of "catalog" in M1.** We do CFS/RFS *specifications* only — no offerings, no pricing. Pricing
  belongs to the Product Catalog (TMF620), a different component.
