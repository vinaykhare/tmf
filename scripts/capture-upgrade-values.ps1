# Regenerates notes/upgrade/upgrade-values.yaml (gitignored: it holds the live
# postgres superuser password) for the Canvas 1.2.5 -> 1.2.6 upgrade.
#
# Why this exists: the Bitnami postgresql sub-chart refuses `helm upgrade` when
# the superuser password is not supplied again ("PASSWORDS ERROR: You must
# provide your current passwords when upgrading the release"). The password was
# set at install time and is not in the stored values; it lives in the
# canvas-postgresql secret. We read it back and replay it.
#
# keycloak.postgresql.auth.password is the chart default (keycloakdbuser) and is
# static, so it is written literally.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$out  = Join-Path $root "notes/upgrade/upgrade-values.yaml"

$pgPw = [System.Text.Encoding]::UTF8.GetString(
    [System.Convert]::FromBase64String(
        (kubectl get secret canvas-postgresql -n canvas -o jsonpath='{.data.postgres-password}')))
if (-not $pgPw) { throw "could not read canvas-postgresql/postgres-password" }

$values = @"
canvas-vault:
  enabled: false
secretsmanagement-operator:
  enabled: false
keycloak:
  postgresql:
    auth:
      password: "keycloakdbuser"
    global:
      postgresql:
        auth:
          postgresPassword: "$pgPw"
"@
Set-Content -Path $out -Value $values -Encoding utf8
Write-Host "wrote $out (postgresPassword length $($pgPw.Length); file is gitignored)"
