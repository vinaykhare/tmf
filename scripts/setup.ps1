# Bootstrap for a fresh machine - see README.md (Quickstart) and AGENTS.md (environment facts).
# 1. Ensures the Podman machine + Kind node are up (creates the cluster on first run)
# 2. Clones the pinned upstream ODA Canvas if oda-canvas/ is missing
# 2b. Clones the pinned reference components repo if reference-example-components/ is missing
# 3. Runs the RBAC pre-check
#
# This script does NOT install Canvas - the Helm install flow is in the runbook
# (notes/oda-notes.html or notes/runbook.md), because it has several required
# --set overrides and failure-mode handling.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$upstream = "https://github.com/tmforum-oda/oda-canvas.git"
$pin = "23e0b1198414f590ba41ca6c60fe8c163429eaf1"   # chart 1.2.5, appVersion v1
$cloneDir = Join-Path $root "oda-canvas"
$refUpstream = "https://github.com/tmforum-oda/reference-example-components.git"
$refPin = "daf9e3ad0db51fde6c9e15ff9fec7cd2a9bfe6ee"   # master 2026-12-14, chart 1.0.4 (TMFC006/007 included)
$refDir = Join-Path $root "reference-example-components"

# Kind needs the Podman provider, per shell (see AGENTS.md)
$env:KIND_EXPERIMENTAL_PROVIDER = "podman"

Write-Host "1/3 Podman machine + Kind node" -ForegroundColor Yellow
podman machine start
if (-not (podman ps -a --format "{{.Names}}" | Select-String -SimpleMatch "kind-control-plane")) {
    Write-Host "No kind-control-plane container - creating the cluster (one-time)"
    kind create cluster --config (Join-Path $root "configs/kind-config.yaml")
}
else {
    Write-Host "Starting existing kind node (machine start does NOT start the node itself)"
    podman start kind-control-plane
}
$deadline = (Get-Date).AddSeconds(180)
do {
    Start-Sleep -Seconds 5
    $nodes = kubectl get nodes --no-headers 2>$null
    if ($nodes -and ($nodes -match "Ready")) { break }
} while ((Get-Date) -lt $deadline)
kubectl get nodes
if (-not $nodes -or $nodes -notmatch "Ready") { throw "Kind node did not become Ready in 180s" }

Write-Host "2/3 Upstream clone (pinned $pin)" -ForegroundColor Yellow
if (-not (Test-Path $cloneDir)) {
    git clone $upstream $cloneDir
    git -C $cloneDir checkout $pin
    Write-Host "Cloned and checked out the pinned commit."
}
else {
    Write-Host "oda-canvas/ already present - skipping (clone is read-only; do not commit there)."
}

Write-Host "2b Reference components repo (pinned $refPin)" -ForegroundColor Yellow
if (-not (Test-Path $refDir)) {
    git clone $refUpstream $refDir
    git -C $refDir checkout $refPin
    Write-Host "Cloned and checked out the pinned commit."
}
else {
    Write-Host "reference-example-components/ already present - skipping (clone is read-only; do not commit there)."
}

Write-Host "3/3 RBAC pre-check" -ForegroundColor Yellow
& (Join-Path $PSScriptRoot "oda-precheck.ps1")

Write-Host "`nDone. Next: install Canvas following the runbook (notes/oda-notes.html or notes/runbook.md)." -ForegroundColor Green
