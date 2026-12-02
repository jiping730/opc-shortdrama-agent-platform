param(
    [string]$ComposeProject = "shortdrama-o5",
    [int]$TimeoutSeconds = 180,
    [string]$ApiBaseUrl = "http://127.0.0.1:8005",
    [switch]$UseExistingStack
)

$ErrorActionPreference = "Stop"
$composeFile = Join-Path $PSScriptRoot "..\docker-compose.o5.yml"
$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$scriptText = Get-Content -Raw -Encoding utf8 (Join-Path $root "examples\sample_script.txt")

if (-not $UseExistingStack) {
    Write-Host "Starting isolated O5 integration stack"
    & docker compose -f $composeFile -p $ComposeProject up -d --build
    if ($LASTEXITCODE -ne 0) { throw "compose up failed with exit code $LASTEXITCODE" }
}

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
do {
    try {
        $health = Invoke-RestMethod "$ApiBaseUrl/health" -TimeoutSec 5
        if ($health.status -eq "ok") { break }
    } catch { }
    Start-Sleep -Seconds 2
} while ((Get-Date) -lt $deadline)
if ((Get-Date) -ge $deadline) { throw "platform did not become healthy" }

$projectId = "o5-smoke-project"
$preview = Invoke-RestMethod -Method Post -Uri "$ApiBaseUrl/api/v1/script-previews" `
    -ContentType "application/json" -Body (@{
        workspace_id = "o5-smoke-workspace"
        project_id = $projectId
        project_name = "O5 smoke"
        script_id = "o5-smoke-script"
        title = "O5 smoke script"
        text = $scriptText
    } | ConvertTo-Json -Depth 10)
$version = Invoke-RestMethod -Method Post `
    -Uri "$ApiBaseUrl/api/v1/script-previews/$($preview.preview_id)/confirm" `
    -ContentType "application/json" -Body "{}"
$run = Invoke-RestMethod -Method Post -Uri "$ApiBaseUrl/api/v1/runs" `
    -ContentType "application/json" -Body (@{
        project_id = $projectId
        script_version_id = $version.script_version.id
        workflow = "script-to-storyboard"
        idempotency_key = "o5-smoke-run"
    } | ConvertTo-Json)

$reviews = Invoke-RestMethod "$ApiBaseUrl/api/v1/runs/$($run.run_id)/reviews"
foreach ($review in $reviews.items) {
    Invoke-RestMethod -Method Post `
        -Uri "$ApiBaseUrl/api/v1/reviews/$($review.id)/approve" `
        -ContentType "application/json" -Body (@{ reviewer = "o5-smoke"; comment = "approved" } | ConvertTo-Json) | Out-Null
}
$details = Invoke-RestMethod "$ApiBaseUrl/api/v1/runs/$($run.run_id)"
$artifacts = Invoke-RestMethod "$ApiBaseUrl/api/v1/runs/$($run.run_id)/artifacts"
$metrics = Invoke-WebRequest "$ApiBaseUrl/metrics"

if ($details.run.status -ne "completed") { throw "run did not complete: $($details.run.status)" }
if (-not ($artifacts.items | Where-Object { $_.content_uri -like "s3://*" })) {
    throw "no S3 artifact URI was persisted"
}
if ($metrics.StatusCode -ne 200) { throw "metrics endpoint failed" }

$evidence = [ordered]@{
    project = $ComposeProject
    run_id = $run.run_id
    status = $details.run.status
    artifact_count = $artifacts.items.Count
    s3_artifact_count = @($artifacts.items | Where-Object { $_.content_uri -like "s3://*" }).Count
    metrics_status = $metrics.StatusCode
    timestamp = (Get-Date).ToUniversalTime().ToString("o")
}
$output = Join-Path $root "exports\o5-smoke-evidence.json"
$evidence | ConvertTo-Json | Set-Content -LiteralPath $output -Encoding utf8
Write-Host "O5 smoke passed: $output"
