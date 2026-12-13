# ODA Canvas 1.2.5 → 1.2.6 — What Changed

A one-page answer to "what was new in 1.2.6 and what changed?". Every fact below was checked against the
upstream repo (`tmforum-oda/oda-canvas`) at `e159bcc7`, the chart `Chart.yaml` changelog, the Helm repo
index, and a live install on 13 December 2026.

---

## 1. Release shape

| | 1.2.5 | 1.2.6 |
|---|---|---|
| Chart version | `1.2.5` | `1.2.6` (GA) |
| Released | 13 Aug 2026 (local install) | Dec 2026; **GA published shortly before 10 Dec 2026** |
| Pre-releases on the repo | `1.2.5-AK1`, `1.2.5-RJ1`, `1.2.5-LT5` | `1.2.6-rc1` … `1.2.6-rc10`, plus `1.2.6-hv1` |
| `appVersion` (spec) | `v1` | `v1` (unchanged) |
| Helm repo still serves 1.2.5? | yes | yes — `canvas-oda-1.2.5.tgz` is still published |

> [!note] `1.2.6-hv1` shipped on the 1.2.6 line as a hotfix (cert-manager 1.1.3: wait for the
> cert-manager webhook before creating Issuers). `1.2.6` GA is the release to use for a fresh install.

---

## 2. New capabilities in 1.2.6

### 2.1 `a2a` is a first-class API type

The Component CRD `apiType` enum went from:

```
openapi, mcp                        (1.2.5)
openapi, mcp, a2a                   (1.2.6)
```

Verified on the live cluster:

```powershell
kubectl get crd components.oda.tmforum.org -o jsonpath='{...apiType.enum}'
# 1.2.5: ["openapi","mcp"]
# 1.2.6: ["openapi","mcp","a2a"]
```

`a2a` (Agent-to-Agent) is now accepted everywhere `apiType` appears — core, management and security
functions. It was re-added deliberately in `1.2.6-rc3` (issue 612) after being dropped in the first rc.

> [!why] This matters for any AI-native work: a component can declare it exposes an agent card / A2A
> endpoint, and the same declaration works for MCP and OpenAPI. The enum is the contract; the gateway
> operators decide how to route each type.

### 2.2 The Component Registry

A new sub-chart, `component-registry` **0.1.0**, ships enabled by default in the umbrella chart:

- It runs as a deployment in the `canvas` namespace — you see it as **`canvas-compreg`** (1/1 Running).
- The dependent-API operator now points at it: `dependentapi-simple-operator.componentRegistryUrl`.
- Purpose: a registry of components and their APIs that lets dependent-API resolution work across canvases
  (multi-canvas) instead of only within one cluster.
- Can be switched off: `--set component-registry.enabled=false` and
  `--set dependentapi-simple-operator.componentRegistryUrl=`.

In a single-canvas setup it is harmless; in fact it makes the new **UC016 — ODA Component and API Registry**
use case exercisable out of the box.

### 2.3 Carbon Management operator (TMFOP011)

`1.2.6` introduces a carbon-aware operator and a supporting **carbon-intensity service** (the chart set now
has `carbon-management-operator` and `carbon-intensity-service`). Both are optional; the validated local
install above leaves them at their defaults.

---

## 3. Behaviour changes (not new features)

### 3.1 The `canvasSystemRole` model changed

The Component CRD descriptions changed from:

- **1.2.5:** *"It must exist in the roles exposed by the partyRole API."*
- **1.2.6:** *"The Identity Config operator creates this role, so it does not have to come from a roles API."*
  …and component roles can be *"declared statically in `componentRole`, or managed dynamically by exposing the
  TMF672 User Roles and Permissions API or the TMF669 Party Role Management API"*.

Practical effect: a component no longer has to also ship a TMF669 Party Role API just to get its system
role created. Identity setup is simpler and can stand alone.

### 3.2 Terminology: "golden component" → "component specification"

The `componentMetadata` descriptions were reworded from *"must refer to the id/name/date/status of a TM Forum
published **golden component**"* to *"…of a TM Forum published **component specification**"*, with the reference
pointing at the ODA component specification list. No schema shape change — documentation only, but it reflects
a real shift in how the team talks about components.

### 3.3 Operator image bumps

The umbrella chart moved its sub-chart versions (from `Chart.yaml` / the 1.2.6 release index):

| Sub-chart | 1.2.5 | 1.2.6 |
|---|---|---|
| `component-operator` | 1.4.1 | 1.4.4 |
| `identityconfig-operator-keycloak` | 1.2.x | 1.2.8 |
| `api-operator-istio` | 1.1.2 | 1.1.5 |
| `dependentapi-simple-operator` | 1.0.x | 1.0.6 |
| `secretsmanagement-operator` | 1.0.x | 1.0.3 |
| `cert-manager-init` | 1.1.0 | 1.1.3 |
| `oda-webhook` | 1.2.1 | 1.2.4 |
| `resource-inventory` | 1.1.0 | 1.1.1 |
| `pdb-management-operator` | 0.1.0 | 0.1.2 |
| `oda-crds` | 1.3.2 | 1.3.5 |

Also fixed along the way: Kong and APISIX operators no longer block `ExposedAPI` deletion (`1.2.6-rc6`); a
configmap is no longer left behind after Canvas uninstall (`rc2`); canvas images no longer use end-of-life or
floating base images (`rc5`).

---

## 4. The local install got harder, and changed

These are not release notes — they are what a *laptop* setup experiences. Two commands in the 1.2.5 runbook
no longer work, and the CRDs now carry more.

### 4.1 The Istio chart repository URL changed

| | 1.2.5 setup | 1.2.6 setup |
|---|---|---|
| Chart repo | `https://istio-release.storage.googleapis.com/charts` | **`https://blob.istio.io/istio-release/charts`** |

The old URL now returns **403 Forbidden**. An old guide copy fails at `helm install istio-base`.

### 4.2 `--wait` on the gateway fails on kind

In 1.2.5 the gateway install used `--wait` and it completed. In 1.2.6 it does not: the readiness gate waits
for a `LoadBalancer` `ExternalIP` that kind never assigns. We measured **10m10s → `context deadline exceeded`**
with the pod healthy the whole time, and the release left **`failed`**.

| | 1.2.5 | 1.2.6 |
|---|---|---|
| Gateway install | `helm install … --wait` | **drop `--wait`**, use `--timeout 5m` and verify the pod |

### 4.3 The pre-install istio check

| | 1.2.5 | 1.2.6 |
|---|---|---|
| How a kind user got past `prehook.yaml` | set `istio-ingress` `service.type=ClusterIP` first | **skip the check**: `--set preqrequisitechecks.istio=false` |

Both work; the 1.2.6 way is the one the chart author documents for local clusters and leaves the platform
state untouched.

### 4.4 Steady-state changed

| | 1.2.5 | 1.2.6 |
|---|---|---|
| Pods in `canvas` | 12 Running / 2 Completed / 1 Err | **13 Running / 3 Completed / 1 Err** |
| The extra pod | — | `canvas-compreg` |
| CRD `apiType` | `openapi, mcp` | `openapi, mcp, a2a` |
| `istio-ingress` final type | `LoadBalancer` `<pending>` | same (cosmetic; use port-forward) |

---

## 5. Documentation and agent support (new in 1.2.6)

The repo now ships agent-facing material that 1.2.5 did not:

- **`AGENTS.md`** at the root and in `charts/`, `source/`, `source/operators/`,
  `feature-definition-and-test-kit/`, `canvas-portal/`, `usecase-library/`. These describe the module,
  conventions and commands so an AI coding assistant can work on the repo.
- **`skills/`** — seven skills, notably:
  - `canvas-ops-tutorial` — a numbered-menu tutorial whose **option 2 is "Install ODA Canvas"**, with
    gateway choice, optional features, and kind troubleshooting tables.
  - `helm-chart-development`, `create-oda-operator`, `write-bdd-feature`, `canvas-usecase-documentation`,
    `github-actions-debugging`, `skill-creator`.
- **`installation/local-demo-canvas.md`** — a one-script local demo (kind + Canal + Portal v2 at
  `localhost:8090`), tested upstream with kind 0.29 / K8s 1.33 / `1.2.6-rc9` / Portal `0.1.0`.
- The public docs site <https://tmforum-oda.github.io/oda-ca-docs/> was rebuilt (Sphinx) and now includes the
  AI-Native Canvas design, an ODA Component tutorial, an Architecture Decision Log (ADR 0016 MCP for TM
  Forum Open APIs, 0019 A2A), and UC016 Component/API Registry.

> [!warn] The agent skill's install reference is **optimistic about kind**. It says an `istio-ingress` of
> `LoadBalancer` with `<pending>` is *"acceptable"* for local clusters. That is true for *running* the Canvas,
> but **not** for the pre-install check — it `exit 1`s. Use `preqrequisitechecks.istio=false` regardless of what
> the skill says, and drop `--wait` on the gateway.

---

## 6. What is *not* in 1.2.6

- `appVersion` is still `v1`; the component spec the Canvas serves is still v1. `v1beta4`/`v1beta3`/`v1beta2`
  remain served with the same conversion webhook.
- The AI Gateway / Model Manager operator described in the AI-Native design is **still design-stage**. The
  `a2a` enum and Component Registry are the concrete AI-adjacent deliverables in this release; the model
  operator itself is not shipped.

---

## 7. Decision for this workspace

We rebuilt from scratch on **1.2.6** rather than upgrading 1.2.5 in place, because:

1. The manual is the deliverable; a fresh install is the *correct* path a reader follows.
2. The 1.2.5 upgrade path is already captured (`notes/upgrade/M0.5-baseline.md`), including its own blockers
   (Bitnami postgres password replay).
3. The 1.2.5 cluster was preserved as a snapshot set (`before-cluster.yaml`, `before-crds.yaml`,
   `before-125-manifest.yaml`) before teardown.

Full procedure: [`runbook-1.2.6.md`](runbook-1.2.6.md).
