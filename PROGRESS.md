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
- [ ] **M2 — adopt the mock as a proper ODA component**: Helm `oda-chart` + **v1** Component CR (old mock CR was
      v1beta1, outside the v1/v1beta4/v1beta3 support window); `exposedAPIs` for TMF633 + TMF641 with spec URLs
      from the `tmforum-apis` repos; Istio gateway + API-key verification; deploy to `components`; verify via
      gateway port-forward (catalog query → POST serviceOrder) and the UC003 BDD feature; update runbook +
      AGENTS.md.
- [x] **M3 — Service Catalog component (TMFC006 / TMF633)**: split out of the mock (or build fresh) so SOM's
      catalog dependency is a real component, not a co-located path.
      **Done 2026-12-14** — see "M1 — Service Catalog component" below and `notes/M1-outcome.md`.
- [ ] **M4 — MCP**: FastMCP wrapper over TMF641/633 (pattern: `source/tmf-services/MCP_Resource_Inventory`),
      declare `apiType: mcp`; then the gateway decision — Istio-with-caveats vs Kong/APISIX (a Kong switch is
      also the fork-trigger for the Canvas itself).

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

## M1 — Service Catalog component TMFC006 / TMF633 — DONE (2026-12-14)
Deployed to `components`, `DEPLOYMENT_STATUS: Complete`, and verified through istio-ingress:
list, get-by-id with `reliesOn` intact, POST 201, data persists across an API pod restart.
See `notes/M1-outcome.md` and `notes/M1-design.md`; code in `components/service-catalog/`.
Four issues solved along the way: empty API URL on kind (publicHostname + operator restart), the
operator caching apiStatus, the gateway not rewriting the path, and `helm upgrade` regenerating the
Postgres password.

## M1-docs — manual step + architecture diagram (2026-12-15) — DONE
1. `notes/runbook-1.2.6.md` step 7 "Deploy the Service Catalog component (TMFC006 / TMF633)":
   image build + load into kind (fully-qualified `docker.io/library/...`), `publicHostname` +
   operator restart, `helm install`, verify, gateway curl, component DB access. Tail renumbered
   8–14; "What you end up with", flows, connect table and troubleshooting updated with the
   component facts. Mojibake (— …) repaired in both runbook files; `runbook-common.md` mirrored.
2. `notes/extracted/architecture.json`: new `compdb` node; `component` node describes the
   deployed Service Catalog; edges updated; all flows updated. `check_architecture.py` OK
   (18 nodes, 15 edges, 4 flows); `resinv → etcd` kept.
3. `M1-design.md` storage section corrected to the Postgres decision.
All Pages JSONs rebuilt (`tools/build_runbook.py`) and served OK locally.

## NEXT SESSION (agreed 2026-12-15)
1. **M2 — Service Order TMFC007 / TMF641:** declare a `DependentAPI` on TMF633, implement
   `POST /serviceOrder`, prove SOM resolves `CFS_Fiber_Broadband -> RFS_FTTH_Access`.
2. Consider mirroring the component gotchas into `AGENTS.md`.

## Open items
- Consider mirroring the component gotchas into `AGENTS.md`.
- The archived 1.2.5 manual (`notes/runbook.md`) stays unchanged.

