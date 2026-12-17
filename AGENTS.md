# AGENTS.md — TM Forum ODA Canvas workspace

Workspace for running the **TM Forum ODA Canvas** locally and (next phase) adding AI capabilities (MCP tools, agentic components, AI Gateway).

## Layout

- `oda-canvas/` — full clone (not shallow) of `https://github.com/tmforum-oda/oda-canvas` (branch `main`, chart `1.2.5`, `appVersion: v1`). Upstream repo docs and all code live here.
- `reference-example-components/` — full clone (not shallow) of `https://github.com/tmforum-oda/reference-example-components` (branch `master` @ `daf9e3ad0db51fde6c9e15ff9fec7cd2a9bfe6ee`, 2026-12-14): TMF's reference ODA Component implementations (Node.js microservices + MongoDB + Helm charts). `charts/` + `source/` have the same 7 components (TMFC001/002/005/006/007/008/028); `skills/` has the `create-oda-component` skill that documents the conventions. Read-only for git, same rule as `oda-canvas/`; both are gitignored and cloned by `scripts/setup.ps1`.
- `notes/ODA Notes.docx` — **living runbook**: the verified, step-by-step local install commands. Update it whenever a command changes. `notes/Data.xlsx` is supporting data.
- `AGENTS.md` (this file) — workspace-level contract shared by all sessions.

Upstream already has, and you should read before touching that subtree:
`oda-canvas/AGENTS.md` (root), plus per-area `AGENTS.md` in `charts/`, `source/`, `source/operators/`, `feature-definition-and-test-kit/`, `canvas-portal/`, `usecase-library/`.
`CLAUDE.md` and `.github/copilot-instructions.md` only point at `AGENTS.md` — do not duplicate guidance into them.

## Do not push to upstream

`oda-canvas/` is a clone of the public TM Forum repo on `main`. Treat it as **read-only for git**: no commits, pushes, or branch changes there without explicit user confirmation. Keep local work in this workspace root (`notes/`, `scripts/`, `components/`, new files) or ask for a fork/branch first.
**The clone must stay clean** — the `oda-precheck.ps1` helper was moved out of it into `scripts/` (2026-12-08); `git status` in `oda-canvas/` should show nothing.

## Workspace repo (since 2026-12-08)

This workspace root is a git repo: `https://github.com/vinaykhare/tmf` (public, GPL-3.0). `oda-canvas/` is gitignored and **pinned to `23e0b1198414f590ba41ca6c60fe8c163429eaf1`** (chart 1.2.5), and `reference-example-components/` is gitignored and **pinned to `daf9e3ad0db51fde6c9e15ff9fec7cd2a9bfe6ee`** — both pins are recorded in `README.md` and reproduced by `scripts/setup.ps1`. Progress is logged in `PROGRESS.md`; the web runbook is served from this repo via GitHub Pages at `notes/oda-notes.html` (main branch root), so committed `notes/extracted/runbook.json` + `architecture.json` must stay in sync with their sources.

## Local environment (verified)

Windows 11 + Podman Desktop (WSL backend) + Kind + Podman provider. Tools on PATH: `kubectl`, `helm`, `kind`, `podman`, `node`, `python`, `git`.

- Kind needs the **Podman provider**, set per shell: `$env:KIND_EXPERIMENTAL_PROVIDER="podman"`. Without it `kind get clusters` fails with `Cannot connect to Podman` (and `kind` prints a scary-looking stderr banner even when it works — that is not an error).
- **`podman machine start` does NOT start the Kind cluster.** It starts two WSL distros (`podman-machine-default`, `podman-net-usermode`) and the engine, but `kind-control-plane` stays `Exited`. `kind get clusters` still prints `kind`, so the cluster *looks* present while `kubectl` gets connection refused on `127.0.0.1:53680`. Always follow with:
  `podman start kind-control-plane` then poll `kubectl get nodes` until `Ready`.
- Cluster data survives restarts (node AGE keeps incrementing; Helm releases stay `deployed`). Do **not** re-run installs — only restart the node.
- **After a host reboot, WSL user-mode networking can come up broken** (seen 2026-12-17):
  `podman machine start` fails with `error setting up user-mode networking: ... wsl -u root -d podman-net-usermode bash failed: exit status 3`
  (the helper script exits 3 when `ip route show default` is empty in that distro); and if the machine does start,
  pods land in `ImagePullBackOff`/`ErrImagePull` with `lookup registry-1.docker.io ... i/o timeout` (VM DNS dead).
  Fix: `wsl --shutdown`, wait ~5 s, then `podman machine start` → `podman start kind-control-plane` → poll `kubectl get nodes`.
  Verify DNS with `podman machine ssh "getent hosts registry-1.docker.io"`. Data survives.
- After the node starts, pods churn briefly (2-5 restarts, some `0/1`) and settle to `1/1` in ~60s. Keycloak is slowest.
- `podman machine list` / `machine inspect` report **stale** `MEMORY 2GiB` and `CPUS 4`. The VM actually gets ~7.75 GiB (`free -m` → 7942 MB) and 8 CPUs, taken from `%USERPROFILE%\.wslconfig` (`[wsl2]` / `memory=8GB`). Trust `.wslconfig` + `free -m`, not Podman's metadata.
- kubectl context is `kind-kind`.

## Local install gotchas (these cost the most time)

Read `oda-canvas/installation/README.md` for the generic flow, then apply these local overrides from `notes/ODA Notes.docx`:

1. **`istio-ingress` Service type is a trap.** In this cluster it is **`LoadBalancer` with `<pending>`** EXTERNAL-IP forever, because the Canvas chart ships a `post-install,post-upgrade` hook (`charts/api-operator-istio/templates/EnableIstioLB.yaml` → job `canvas-loadbalancer-svc-istio-ingress`) that patches the service *back* to `LoadBalancer` on every install/upgrade.
   - You still need `--set service.type=ClusterIP` **before** installing Canvas, because `pre-install-check-istio` (`charts/canvas-oda/templates/prehook.yaml`) fails a `LoadBalancer` with no external IP.
   - But ClusterIP is **not** the final state. Expect the flip-back, and expect `<pending>`.
   - This is harmless: routing is in-cluster and access is via `port-forward`. Do not chase the pending IP.
2. **Do not pre-install cert-manager.** The Canvas umbrella chart ships `cert-manager-init`; the running pods are `canvas-cert-manager*` in the `cert-manager` namespace and `helm list` has no standalone `cert-manager` release. A standalone install breaks the post-install hook (`x509: certificate signed by unknown authority`). Uninstall + `kubectl delete pvc -n canvas data-canvas-postgresql-0` before retrying.
3. **Disable Vault-dependent secrets management** on install: `--set=canvas-vault.enabled=false --set=secretsmanagement-operator.enabled=false`.
   The umbrella `Canvas.yaml` has **no `condition:` on `secretsmanagement-operator`**, so the flag only blanks its values; `canvas-smanop` may still be created and sit in `CreateContainerConfigError`. It is idle and does not block the Canvas — do not chase it. Components requesting `secretsManagement` will hang in `InProgress-SecretsConfig`.
4. **A failed Helm release poisons retries.** Before reinstalling:
   `kubectl delete secret -n canvas -l owner=helm,name=canvas` and clean hanging jobs/pods. `helm install` will not resume a `failed` release.
5. Re-running an install re-runs hooks. If PostgreSQL reports `password authentication failed for user "bn_keycloak"` the old PVC is being reused — delete the release and `data-canvas-postgresql-0`.

## Accessing the running Canvas (port-forwards)

Namespace `canvas` holds the platform, `components` holds business components (the component-operator watches `components,odacompns-*` — see `charts/component-operator/values.yaml`).

| What | Command | URL |
|---|---|---|
| Keycloak | `kubectl port-forward svc/canvas-keycloak 8080:8083 -n canvas` | http://localhost:8080/auth/ |
| PostgreSQL (AuthDB) | `kubectl port-forward svc/canvas-postgresql 5432:5432 -n canvas` | DBeaver, user `postgres` |
| Resource Inventory | `kubectl port-forward svc/resource-inventory 8082:80 -n canvas` | http://localhost:8082 |
| MongoDB (Inventory) | `kubectl port-forward svc/canvas-svcinv-mongodb 27017:27017 -n canvas` | MongoDB Compass |
| Mock SOM component | `kubectl port-forward svc/som-catalog-service 8085:8080 -n components` | http://localhost:8085/som-component/... |
| Service Catalog (svcat) via ingress | `kubectl port-forward svc/istio-ingress 8443:443 -n istio-ingress` | `https://localhost:8443/svcat-servicecatalogmanagement/tmf-api/serviceCatalogManagement/v4/serviceCatalog` with `-H "Host: 127.0.0.1"` and `curl -k` (gateway redirects HTTP→HTTPS; VirtualService host is `127.0.0.1`) |
| Service Catalog MongoDB | `kubectl exec -n components deploy/svcat-mongodb -c svcat-mongodb -- mongosh tmf` | database `tmf` |

Credentials are never in plaintext. Decode them, e.g.:
`[System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String((kubectl get secret -n canvas canvas-keycloak -o jsonpath="{.data.admin-password}")))`

Local artifacts you may encounter that **are not in upstream**: the namespace `components` content and the `TMFC007-ServiceOrderManagement` mock (Node.js ConfigMap + `node:18-alpine` Deployment exposing TMF633/TMF641). Upstream does not ship a SOM mock.

**As of 2026-11-18 that mock is NOT deployed** — `kubectl get components -A` returns nothing and `components` holds only Istio CA configmaps. Verify before assuming any component exists; do not treat its absence as a broken checkout.

## Deployed components (official TMF charts) — verified 2026-12-17

Use the **official reference charts**, not hand-built components:
`helm repo add oda-components https://tmforum-oda.github.io/reference-example-components` (per-session
cache: `helm repo update` first). The read-only clone `reference-example-components/` is the source
reference (pinned `daf9e3ad0db51fde6c9e15ff9fec7cd2a9bfe6ee`).

- **`svcat` — Service Catalog Management TMFC006, chart `servicecatalogmanagement` 1.0.4**, installed
  with defaults (`component.MCPServer.enabled: true`, `permissionspec.enabled: true`,
  `processflow.enabled: false`). Component CR `svcat-servicecatalogmanagement` → **Complete**.
  ExposedAPIs: TMF633, TMF657, TMF672, mcp (`/svcat-servicecatalogmanagement/mcp`), metrics.
  Its own MongoDB: `svcat-mongodb` (`mongo:5.0.1`, db `tmf`). Full details: `notes/M2-servcat-official.md`.
- **Customising the TMF OOTB config → local clone** (runbook step 15): Service Catalog has no chart
  dependencies — `helm upgrade svcat .\reference-example-components\charts\ServiceCatalogManagement -n components -f .\my-values.yaml`;
  Canvas needs `helm dependency build .\oda-canvas\charts\canvas-oda` first (vendors `charts/`, gitignored)
  then `helm upgrade canvas .\oda-canvas\charts\canvas-oda -n canvas --reuse-values -f …` — always pass
  `--reuse-values` or the live `publicHostname=127.0.0.1` and local flags revert to defaults. Istio has no
  local clone: `helm pull istio/gateway --version 1.30.3 --untar` or `--set`/`-f`. Put overrides in a `-f`
  file; never edit the pinned clones.
- **Release name ≤ 5 chars** (TMF tutorial rule; hard ceiling 7 for this chart). Kubernetes caps *named
  ports* at 15 chars; the chart names ports `<release>-<suffix>` (longest `-mongodb`, 8). An overlong
  release fails `helm install` with a raw API validation error. Upstream does NOT pre-validate.
- **MCP image tag is `servicecatalogmcp:1.0.1`** (not 1.0.0). `tmforumodacanvas/*` images pull straight
  from Docker Hub on the kind node — no `podman save/cp` dance.
- **TMF633 base path is `/tmf-api/serviceCatalogManagement/v4/`** (source `swagger.yaml` `basePath`).
  The source README's `serviceCatalog/v4` is a typo and 404s.
- **Through istio-ingress**: namespace `istio-ingress` (not `canvas`), port 443 (gateway redirects
  HTTP→HTTPS), and the VirtualService host is `127.0.0.1` (from `api-operator-istio.configmap.publicHostname=127.0.0.1`)
  → send `-H "Host: 127.0.0.1"` with `curl.exe -sk`. Resource-inventory path is
  `/tmf-api/resourceInventoryManagement/v5/resource` (not `/resource`).
- **Component init Jobs** show Completed (or `1/2` while the istio-proxy sidecar is still up) — judge by
  container log, not pod phase. The SC init job only registers the event hub listener; it seeds **no**
  catalog data. OTLP trace export targets a collector that is not installed — silently fails, harmless.
- **Environment issue (fixed 2026-12-16):** the `istio-ingress` pod was `ImagePullBackOff` because its
  injected proxy has `imagePullPolicy: Always` and `registry.istio.io/release/proxyv2:1.30.3` now 403s
  (image is already on the node). Patch to `IfNotPresent`:
  `kubectl patch deployment istio-ingress -n istio-ingress --type=json -p '[{"op":"replace","path":"/spec/template/spec/containers/0/imagePullPolicy","value":"IfNotPresent"}]'`.
  Lost on a gateway-chart reinstall.

## AI capabilities — where they actually live (verified on `main`)

Do not assume AI support = new operator. It is spread across:

- `oda-canvas/AI-Native-Canvas-design.md` — the authoritative design doc: MCP interfaces, agentic components, `dependentModels`, AI Gateway, evaluation framework, use-case registry. Read this before proposing AI work.
- **`apiType: mcp`** is a valid enum value in `charts/oda-crds/templates/oda-component-crd.yaml` (`exposedAPIs` accepts `openapi | mcp`; `dependentAPIs` is still `openapi`-only). It is a plain `exposedAPIs[]` entry — the pattern is in `feature-definition-and-test-kit/testData/productcatalog-dynamic-roles-v1/templates/component-productcatalog.yaml` (gated by `component.MCPServer.enabled`, image `lesterthomas/productcatalogmcp`).
- **Kong and APISIX operators** implement the long-lived-connection handling (`timeout_types = {"mcp", "a2a", "sse"}` in `apiOperatorKong.py` / `apiOperatorApisix.py`). The **Istio operator does not** special-case `mcp` — it creates a normal `VirtualService`. This is the single most important fact when choosing a gateway for MCP work: Istio (the default and what is installed here) will route MCP but without SSE/long-timeout tuning.
- `source/tmf-services/MCP_Resource_Inventory/` — Python FastMCP server exposing TMF639 so agents can query the Canvas.
- `source/operators/TMFOP009-Model-as-a-Service/` — placeholder directory (README only on `main`); the Model Manager / AI Gateway operator described in `AI-Native-Canvas-design.md` is **design-stage, not implemented**.
- `source/operators/TMFOP006-Event-Management/` — `PublishedNotification` / `SubscribedNotification` CRDs.

Experimental AI branches exist upstream (`origin/feature/ai-canvas-experimental-changes`, `origin/ai-coding/582-introduce-agent-skills`, `origin/a2a_FlexGatewayOperator_BDDs`). **They are not merged into `main`.** Inspect with `git --no-pager diff --stat origin/main...<branch>` before quoting them as current behaviour; local clone is on `main`.

## Build / test commands

There is no root build. Everything is per-subtree; the quickest verification loop is:

```bash
# Charts (from oda-canvas/)
helm lint charts/canvas-oda
helm template test charts/canvas-oda --set canvas-vault.enabled=false --set secretsmanagement-operator.enabled=false

# Component YAML (no cluster mutation)
kubectl apply --dry-run=client -f path/to/component.yaml

# Python operators (from oda-canvas/source/operators/ — pip install first; pytest is NOT preinstalled here)
pip install -r requirements.txt
python -m pytest TMFOP002-API-Management/istio/test/

# BDD suite — REQUIRES a live Canvas + .env (see below)
cd feature-definition-and-test-kit && npm start -- features/UC003-F001-Expose-APIs-Create-API-Resource.feature
```

BDD prerequisites that are easy to miss:
- Install the local utility packages **first** (`utilities/identity-manager-utils-*`, `package-manager-utils-helm`, etc., each `npm install`) before the root `npm install`; they are wired via `file:` and are not on npm. Details in `feature-definition-and-test-kit/Executing-tests.md`.
- `.env` at `feature-definition-and-test-kit/` with `KEYCLOAK_USER`, `KEYCLOAK_PASSWORD`, `KEYCLOAK_BASE_URL`, `KEYCLOAK_REALM=odari`. The Keycloak util calls `process.exit(1)` if any is missing — a BDD run that exits instantly is a missing `.env`, not a test failure.
- `npm start` publishes to the public Cucumber dashboard unless `--publish` is dropped — prefer `npx cucumber-js <file>` for local runs.
- On this machine, point `KEYCLOAK_BASE_URL` at the port-forward (`http://localhost:8080/auth/`), not the service DNS name.

## Keeping notes/ODA Notes.docx current

The docx is the team-facing runbook. When you discover a working command or a new failure mode:
1. Add/update the step in `ODA Notes.docx` in execution order, with the exact command and the expected output sample.
2. Record the reason (e.g. "ClusterIP because Kind has no LoadBalancer"), not just the command.
3. Mirror any fact that changes how an agent should act into this file.

Editing the docx: it is a binary. Use Word COM from PowerShell (`New-Object -ComObject Word.Application`, `Documents.Open(..., $false, $false)` with ReadOnly `$false` to write) or `python-docx`; never rewrite it from plain text.

### Readable views of the docx (regenerate after any docx edit)

```powershell
python tools/docx_extract.py          # docx -> notes/extracted/{oda-notes.txt,.json,.xml}
python tools/docx_lint.py             # scan extracted text for broken commands
python tools/build_runbook.py         # notes/runbook.md -> notes/extracted/runbook.json
python tools/check_architecture.py    # validate the interactive diagram geometry
cd notes; python -m http.server 8765  # open http://127.0.0.1:8765/oda-notes.html
```

**Three content sources — know which to edit:**

| I want to… | Edit | Then run |
|---|---|---|
| Change the setup steps readers follow | `notes/runbook.md` | `python tools/build_runbook.py` |
| Change the architecture diagram | `notes/extracted/architecture.json` | `python tools/check_architecture.py` |
| Re-sync with the docx's raw text | (freeze: docx is author-owned) | `python tools/docx_extract.py` |
| Fix a docx defect without touching the docx | `notes/extracted/oda-notes-corrections.json` | `python tools/docx_extract.py` |

- `oda-notes.html` renders `extracted/runbook.json` **and** `extracted/architecture.json`. It no longer reads the docx extraction, so editing the docx does not change the page until `runbook.md` is updated.
- `tools/build_runbook.py` parses `notes/runbook.md`: `## N. Title` = step, `### ` = subsection, fenced code = copy button, `[!note|warn|why|check]` = coloured callout, pipe table = table, and the bare marker `[!arch]` = the interactive SVG diagram.
- `tools/check_architecture.py` fails on edges pointing at missing nodes, nodes outside the viewBox, overlapping nodes, and nodes escaping their layer band. It exists because hand-tuned coordinates are easy to break.
- `tools/docx_lint.py` exits 1 on error-level defects (single-hyphen Helm flags, `kubectl delete crd (...)`, `#` comments in PowerShell, NodePort/ClusterIP contradictions). Run it after any docx edit.
- `docx_extract.py` / `docx_lint.py` / `check_architecture.py` use only the Python standard library — no `python-docx` here.
- `oda-notes-corrections.json` holds render-time errata matched by exact text. If a rule stops matching (because the docx was fixed in Word), the extractor prints a WARNING so the stale rule can be deleted. Currently only **C2** (`kubectl delete crd (...)`) is needed.
- The page `fetch`es JSON, so it **must be served over HTTP**; `file://` shows the load-error box.
- Architecture nodes carry a `doc` string that the details panel shows on click; an empty `doc` fails the checker.

### istio-ingress Service type — the settled answer
Do **not** re-litigate this; the facts are established:

- Helm's stored value is `service.type=ClusterIP`; the **live** service is `LoadBalancer`/`<pending>`. The Canvas chart's `post-install,post-upgrade` hook patches it back.
- The pre-install check accepts only `LoadBalancer`-with-external-IP or `ClusterIP`. **`NodePort` is rejected** (else-branch, `exit 1`).
- `NodePort` would also not help: the Kind config maps host ports 80/443, but Istio's NodePorts are random (31397/30949/31863), so they land outside those mappings.
- Therefore: **install ClusterIP (required to pass the check), accept LoadBalancer `<pending>` afterwards, and reach everything via `kubectl port-forward`.** `<pending>` is cosmetic.

## What the live cluster actually looks like (verified 2026-12-07)

Use this to sanity-check claims before writing them into the runbook:

- `istio-ingress` is **`LoadBalancer` / `<pending>`** even though `helm get values` says `service.type=ClusterIP`. Cause: the `post-install,post-upgrade` hook in `charts/api-operator-istio/templates/EnableIstioLB.yaml` patches it back (job `canvas-loadbalancer-svc-istio-ingress`, log line `Service patched to LoadBalancer type.`). The pre-install check accepts only `LoadBalancer`-with-IP or `ClusterIP`; **`NodePort` is rejected outright** (`prehook.yaml` line ~51).
- `canvas-keycloak` and `resource-inventory` are also `LoadBalancer`/`<pending>`; they do not block anything and are reached via port-forward.
- **No component is deployed**: `kubectl get components -A` is empty and `components` holds only Istio config maps. No `VirtualService` exists until one is. The `canvas/component-gateway` Gateway does exist.
- Steady state: 12 Running, 2 Completed, 1 `CreateContainerConfigError` (`canvas-smanop`, expected).
- Kind config lives at `configs/kind-config.yaml` (extraPortMappings 80/443).

### Resource inventory — do NOT assume it uses MongoDB

Verified 2026-12-07; this myth has already been propagated once by an LLM and must not be repeated:

- `resource-inventory` runs image `tmforumodacanvas/tmf639-resource-inventory-api:1.0.0` and its **only** env var is `SERVER_URL`. There is no DB connection.
- Its ClusterRole grants `list`/`get` on `components` and `exposedapis` **only** (`charts/resource-inventory/templates/rbac.yaml`).
- It is a **read-through projection over the Kubernetes API**: it lists Component/ExposedAPI and emits TMF639 `Resource` on the fly. etcd is the backing store.
- `canvas-svcinv-mongodb` is created by the **canvas-info-service** chart (not the inventory) and contains only `admin`/`config`/`local`.
- `GET /resource` returns `[]` when no Component is deployed — correct, not a bug.
- The inventory serves **TMF639 v5**; the BDD utilities (`resource-inventory-utils-TMF639.js`) target the same `v5` path.
- The `info` service is `tmf638-service-inventory-api` — **TMF638**, a different API. Do not conflate.
- `canvas-postgresql` holds Keycloak auth data only; components must bring their own storage and must never write to Canvas databases.

If you change `architecture.json`, keep `resinv` → `etcd` and do not re-add `resinv` → `mongo`.
