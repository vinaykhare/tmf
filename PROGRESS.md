# Progress log

Living log for this workspace. Newest milestone state first; decisions at the bottom.

## Phase 2 — ODA components on the Canvas (started 2026-12-08)

Direction (confirmed 2026-12-08):
1. Git: **pin upstream, no fork** — fork only if we must patch Canvas source (candidate: MCP/SSE long-connection
   handling, which the Istio operator lacks; Kong/APISIX have it).
2. First milestone: **adopt the existing SOM mock** as a proper ODA component (not a from-scratch build).
3. **REST now, MCP next** — MCP is a later milestone.

### Verified API numbering (source: official `tmforum-apis` GitHub org)

| API | Is | Notes |
|---|---|---|
| **TMF641** | **Service Order** | the SOM API (`tmforum-apis/TMF641_ServiceOrder`) |
| **TMF633** | **Service Catalog** | `tmforum-apis/TMF633_ServiceCatalog` |
| TMF640 | Activation and Configuration | *not* Service Order |
| TMF638 | Service Inventory | already a Canvas platform service (info service) |
| TMF639 | Resource Inventory | already a Canvas platform service (resource-inventory) |

ODA components: **TMFC007** Service Order Management and **TMFC006** Service Catalog Management are both
"Specified" (see `canvas-portal/.../ComponentType.java`). The TMFC007 spec says SOM selects an RFS "using the
catalog and technical inventory" — hence the Service Catalog component is required. TMFC011 (ROM) is "Future"
upstream, so SOM's resource-activation step stays stubbed.

### Milestones

- [x] **M0 — repo & progress foundation** (2026-12-08): this repo (`vinaykhare/tmf`); upstream pinned at
      `23e0b1198414f590ba41ca6c60fe8c163429eaf1`; `README.md` + `PROGRESS.md` + `.gitignore`;
      `oda-precheck.ps1` moved out of the upstream clone into `scripts/`; pushed to `vinaykhare/tmf`
      (commit `25e3525` on top of the repo's initial `c3528ab`, which added the GPL-3.0 LICENSE — kept).
      GitHub Pages for `notes/oda-notes.html` is pending enablement in the repo's Settings
      (Deploy from branch: `main`, root).
- [ ] **M1 — recover the SOM mock**: start the kind node (`podman start kind-control-plane`); dump in-cluster
      artifacts from `components` to `components/som/mock-original.yaml`. Note: verified state 2026-12-07 shows
      **no component deployed**, so if the namespace is empty, rebuild the mock from `notes/faq.txt`
      (Node.js `node:18-alpine`; TMF633 `/serviceSpecification` with CFS_Fiber_Broadband + RFS_FTTH_Access;
      TMF641 `/serviceOrder` with `action: add|delete`).
- [x] **M2 — Service Catalog component, official chart TMFC006** (2026-12-17): replaced the hand-built
      component with TMF's official `servicecatalogmanagement` chart **1.0.4** from the Helm repo
      `https://tmforum-oda.github.io/reference-example-components` (repo `oda-components`), release
      **`svcat`**, installed with **default switches** (MCP server on, TMF672 on, processflow off).
      Component `svcat-servicecatalogmanagement` → **Complete**; ExposedAPIs TMF633/TMF657/TMF672/mcp/metrics;
      TMF633 answered 200 unauthenticated via istio-ingress (443, `Host: 127.0.0.1`); a POSTed
      serviceSpecification persisted to its own MongoDB (`tmf` db) and read back; resource-inventory lists the
      component. Full chapter: `notes/M2-servcat-official.md`; runbook step 14; architecture diagram updated
      (18 nodes — component + svcat-mongodb added). Also fixed a pre-existing environment issue: the
      istio-ingress pod was ImagePullBackOff (proxyv2 registry 403) — patched its Deployment to
      `IfNotPresent` (image already on node). The `reference-example-components/` clone is the read-only
      reference (pinned `daf9e3ad0db51fde6c9e15ff9fec7cd2a9bfe6ee`).
- [ ] **M3 — Service Order component (TMFC007 / TMF641)**: official `serviceordermanagement` chart 1.0.3 —
      install with `component.dependentAPIs.enabled=true`, resolve the spec-URL mismatch (SOM's dependent
      TMF633 spec URL is an S3 bucket; SC's exposed URL is raw.githubusercontent.com — dependentapi-operator
      matches on exact URL), verify SOM↔SC communication.
- [ ] **M4 — MCP**: official MCPServer components are already exposed (`apiType: mcp`); exercise the MCP
      route (SSE) — note the Istio operator does not special-case `mcp`; gateway decision (Istio-with-caveats
      vs Kong/APISIX) stays open.

## Phase 1 — local Canvas install (complete, verified 2026-12-07)

- Canvas 1.2.5 installed on Kind cluster `kind` (kubectl context `kind-kind`).
- Steady state: 12 Running, 2 Completed, 1 `CreateContainerConfigError` (`canvas-smanop` — expected, idle).
- No business component deployed; `istio-ingress` is `LoadBalancer`/`<pending>` (settled: cosmetic, port-forward).
- All gotchas documented in `AGENTS.md` and `notes/runbook.md` (web: the Pages page in README).
- Cluster data survives restarts — restart the node, never re-install.

## Decisions log

- **2026-12-08** — Workspace repo: `https://github.com/vinaykhare/tmf` (public); `oda-canvas/` gitignored and
  pinned to `23e0b1198414f590ba41ca6c60fe8c163429eaf1`; no fork for now.
- **2026-12-08** — Phase 2 direction: pin-not-fork, adopt-the-mock-first, REST-before-MCP (see above).
- **2026-12-08** — Service Order API is **TMF641** (not TMF640); Service Catalog API is **TMF633**.
- **2026-12-07** — Resource Inventory does **not** use MongoDB; it is a read-through projection over the
  Kubernetes API (etcd behind it). See AGENTS.md.
- **2026-11-18** — SOM mock not deployed as a live component (verified); its YAML existed only in-cluster.

## M0.5-b — fresh Canvas 1.2.6 on this machine (2026-12-13) — DONE
1.2.5 environment torn down (kind delete + podman prune, 3.5 GB reclaimed; snapshots kept in notes/upgrade/).
Rebuilt fresh, following the checked-out repo. Verified: **13 Running / 3 Completed / 1 expected error**,
CRD apiType = openapi, mcp, **a2a**, Component Registry running, resource-inventory v5 -> 200 [].
Full procedure: notes/upgrade/M0.5-install-1.2.6.md
New learnings vs 1.2.5: istio repo URL changed (old one 403s), --wait on istio/gateway fails on kind,
preqrequisitechecks.istio=false replaces the ClusterIP workaround.

## M1 — Service Catalog component TMFC006 — ROLLED BACK (2026-12-15)
The hand-built `components/service-catalog/` (Bun+Express+Postgres) and all its docs were removed.
Reason: TMF ships official reference charts (`tmforum-oda/reference-example-components`):
`servicecatalogmanagement` (TMFC006) and `serviceordermanagement` (TMFC007), both on MongoDB.
The learning goal is to follow the standard, so the official charts will be used instead.
Cluster cleanup: `helm uninstall service-catalog -n components` (checked: no CRs / VirtualService /
PVC / identity config left, resource-inventory back to `[]`).

## M2 — official Service Catalog (TMFC006) — DONE (2026-12-17)
Installed `svcat` (chart 1.0.4) into `components` with defaults (MCP server on). All 10 verification gates
passed — see `notes/M2-servcat-official.md` (Result section). Chart facts, release-name constraint (≤5
chars; port names `<release>-<suffix>` capped at 15), TMF633 base path, gateway HTTPS + `Host: 127.0.0.1`,
and the istio-ingress ImagePullBackOff fix are recorded there and in the runbook step 14.

## NEXT SESSION (agreed 2026-12-17)
1. **Service Order Management from the official TMF chart** — install `serviceordermanagement` (TMFC007,
   chart 1.0.3) from `oda-components` with `component.dependentAPIs.enabled=true`; address the spec-URL
   mismatch between SOM's dependent TMF633 URL (S3 bucket) and SC's exposed URL (raw.githubusercontent.com)
   so the DependentAPI resolves; verify SOM↔SC communication.
2. Mirror the component gotchas into `AGENTS.md` (done in M2 — see AGENTS.md "components" notes).

## Open items
- Consider mirroring the component gotchas into `AGENTS.md`.
- The archived 1.2.5 manual (`notes/runbook.md`) stays unchanged.

