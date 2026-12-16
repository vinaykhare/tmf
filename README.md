# TM Forum ODA Canvas — local workspace

Learning workspace for running the [TM Forum ODA Canvas](https://github.com/tmforum-oda/oda-canvas) on a local
Kind cluster (Windows 11 + Podman Desktop/WSL) and building ODA components on top of it.

- **Phase 1 (done):** Canvas installed and operating locally; all install gotchas documented.
- **Phase 2 (in progress):** ODA components on the Canvas — Service Order Management (TMFC007, exposes TMF641)
  and Service Catalog Management (TMFC006, exposes TMF633), with MCP interfaces as a later milestone.
  See [PROGRESS.md](PROGRESS.md).

## Repository layout

| Path | What it is |
|---|---|
| `AGENTS.md` | Workspace contract for AI agents: verified environment facts, install gotchas, settled answers |
| `PROGRESS.md` | Living progress log: phase status, milestones, decisions |
| `notes/` | The runbook: `ODA Notes.docx` (team-facing), `runbook.md` (web source), `extracted/` (generated views), `oda-notes.html` (interactive page), `faq.txt` |
| `tools/` | Python helpers: docx extract/lint, runbook builder, architecture diagram checker |
| `configs/` | Kind cluster config (`kind-config.yaml`) |
| `scripts/` | Bootstrap and pre-check helpers |
| `components/` | Our ODA components (Phase 2 work lives here) |
| `oda-canvas/` | **Not part of this repo** — read-only upstream clone, pinned (see below) |
| `reference-example-components/` | **Not part of this repo** — TMF's reference ODA components (source + charts), pinned (see below) |

## Upstream pins

`oda-canvas/` is a clone of `tmforum-oda/oda-canvas` and is deliberately gitignored. The verified state this
workspace is built on:

- branch `main` @ `23e0b1198414f590ba41ca6c60fe8c163429eaf1` (chart `1.2.5`, `appVersion: v1`)
- no fork: we reference upstream directly and only fork if we must patch Canvas source

`reference-example-components/` is a clone of `tmforum-oda/reference-example-components` (also gitignored):
TMF's reference implementations of the ODA Components (Node.js microservices + MongoDB + Helm charts).
- branch `master` @ `daf9e3ad0db51fde6c9e15ff9fec7cd2a9bfe6ee` (2026-12-14; chart `1.0.4` for
  `ServiceCatalogManagement` TMFC006, `1.0.3` for `ServiceOrderManagement` TMFC007)
- no fork: same read-only rule as `oda-canvas/`

`scripts/setup.ps1` re-creates both pinned clones on a fresh machine.

## Quickstart

Prerequisites: Windows 11, Podman Desktop (WSL backend, 8 GB via `%USERPROFILE%\.wslconfig`), `kind`, `helm`,
`kubectl`, Node, Python, Git.

```powershell
git clone https://github.com/vinaykhare/tmf
cd tmf
git config core.hooksPath .githooks          # enables the pre-commit secret guard
podman machine start
powershell -File scripts/setup.ps1   # kind cluster + pinned upstream clone + RBAC pre-check
```

Then install Canvas following the runbook (below). The short list of gotchas that cost the most time is in
[AGENTS.md](AGENTS.md) — highlights:

- Kind needs the Podman provider, set per shell: `$env:KIND_EXPERIMENTAL_PROVIDER="podman"`
- `podman machine start` does **not** start the Kind node — `podman start kind-control-plane`, then poll `kubectl get nodes`
- Install Canvas with `--set service.type=ClusterIP --set=canvas-vault.enabled=false --set=secretsmanagement-operator.enabled=false`;
  the `istio-ingress` service flips back to `LoadBalancer`/`<pending>` afterwards — cosmetic, reach everything via `kubectl port-forward`
- Do **not** pre-install cert-manager; a failed Helm release poisons retries (delete the helm secret + hanging jobs first)

## Web runbook (GitHub Pages)

Interactive runbook + architecture diagram: **<https://vinaykhare.github.io/tmf/notes/oda-notes.html>**
(served from the `main` branch root; the page fetches `notes/extracted/runbook.json` and
`notes/extracted/architecture.json`, so those committed files must stay in sync with the sources).

Regenerate the views after editing:

```powershell
python tools/docx_extract.py        # docx -> notes/extracted/{oda-notes.txt,.json,.xml}
python tools/docx_lint.py           # scan extracted text for broken commands
python tools/build_runbook.py       # notes/runbook.md -> notes/extracted/runbook.json
python tools/check_architecture.py  # validate the interactive diagram geometry
```

## Conventions

- `oda-canvas/` is **read-only for git**: no commits, pushes, or branch changes there. Local work belongs in this
  repo's root directories.
- When a command or failure mode is discovered: update `notes/runbook.md` (+ regenerate), record the reason, and
  mirror anything that changes agent behaviour into `AGENTS.md`.
- Progress and decisions are logged in `PROGRESS.md` as work happens.
