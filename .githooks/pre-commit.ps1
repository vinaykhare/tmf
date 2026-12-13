# Pre-commit guard: refuse to commit rendered Kubernetes secrets.
#
# Why this exists: on 2026-12-13 a `helm --dry-run --debug` log and a `kubectl get ... -o yaml`
# snapshot were committed to this public repo carrying a live postgres password. It was caught
# after the push and the history had to be rewritten. This hook blocks that class of mistake.
#
# Install (once, after cloning):
#   git config core.hooksPath .githooks
#
# Windows: hooks must be executable via the shell git uses. Create the same file at
# .git/hooks/pre-commit (no extension) if core.hooksPath does not pick it up.

$ErrorActionPreference = "Stop"

# Files that are expected to contain rendered manifest/secret material and must never be committed.
$forbidden = @(
  'notes/upgrade/.*\.log$',
  'notes/upgrade/upgrade-values\.yaml$',
  '.*\.env$'
)

# Patterns that look like a real base64 or plaintext secret value (not a Helm template {{ }}).
$secretPatterns = @(
  '(?m)^\s*(postgres-password|admin-password|client-secret|password|secret|postgresql-password):\s*"[A-Za-z0-9+/=]{8,}"'
)

$staged = git diff --cached --name-only --diff-filter=ACM
if (-not $staged) { exit 0 }

$fail = $false
foreach ($f in $staged) {
  foreach ($p in $forbidden) {
    if ($f -match $p) {
      Write-Host "BLOCKED: '$f' matches forbidden pattern '$p' (may contain secrets)." -ForegroundColor Red
      $fail = $true
    }
  }
}

foreach ($f in $staged) {
  if (-not (Test-Path $f)) { continue }
  $content = Get-Content -Raw -ErrorAction SilentlyContinue $f
  if (-not $content) { continue }
  foreach ($p in $secretPatterns) {
    if ($content -match $p) {
      Write-Host "BLOCKED: '$f' contains a rendered secret value." -ForegroundColor Red
      Write-Host "         Redact it, or add the file to .gitignore." -ForegroundColor Yellow
      $fail = $true
    }
  }
}

if ($fail) {
  Write-Host ""
  Write-Host "Commit aborted. To override (only if you are certain): git commit --no-verify" -ForegroundColor Yellow
  exit 1
}
exit 0
