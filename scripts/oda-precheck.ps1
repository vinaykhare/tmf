# Check for kubectl availability
if (-not (Get-Command "kubectl" -ErrorAction SilentlyContinue)) {
    Write-Error "kubectl is not in your PATH. Please install or add it to your PATH."
    exit
}

Write-Host "--- Checking Cluster-wide permissions ---" -ForegroundColor Yellow
$globalResources = @("namespaces", "customresourcedefinitions", "clusterroles", "clusterrolebindings", "mutatingwebhookconfigurations", "validatingwebhookconfigurations", "clusterissuers")

foreach ($res in $globalResources) {
    Write-Host -NoNewline "Can I create $res in all namespaces? "
    $result = kubectl auth can-i create $res --all-namespaces
    if ($result -eq "yes") { Write-Host $result -ForegroundColor Green }
    else { Write-Host $result -ForegroundColor Red }
}

Write-Host "`n--- Checking Standard namespace permissions ---" -ForegroundColor Yellow
$localResources = @("serviceaccounts", "secrets", "configmaps", "roles", "rolebindings", "services", "deployments", "statefulsets", "gateways", "jobs", "certificates", "issuers")

foreach ($res in $localResources) {
    Write-Host -NoNewline "Can I create $res? "
    $result = kubectl auth can-i create $res
    if ($result -eq "yes") { Write-Host $result -ForegroundColor Green }
    else { Write-Host $result -ForegroundColor Red }
}