param(
    [string]$ComposeProject = "shortdrama-o5",
    [string]$OutputDirectory = "exports/o5-backups",
    [switch]$SkipObjectStore
)

$ErrorActionPreference = "Stop"
$composeFile = Join-Path $PSScriptRoot "..\docker-compose.o5.yml"
$resolvedOutput = [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $OutputDirectory))
New-Item -ItemType Directory -Force -Path $resolvedOutput | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backup = Join-Path $resolvedOutput "platform-$stamp.dump"
$objectBackup = "$backup.objects"
if (-not $SkipObjectStore) { New-Item -ItemType Directory -Force -Path $objectBackup | Out-Null }

Write-Host "Creating PostgreSQL custom-format backup: $backup"
& docker compose -f $composeFile -p $ComposeProject exec -T postgres `
    sh -c "pg_dump -U platform -d platform --format=custom --no-owner > /tmp/agent-platform-backup.dump"
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }
& docker compose -f $composeFile -p $ComposeProject cp postgres:/tmp/agent-platform-backup.dump $backup
if ($LASTEXITCODE -ne 0) { throw "docker compose cp backup failed with exit code $LASTEXITCODE" }

$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $backup).Hash
Set-Content -LiteralPath "$backup.sha256" -Value "$hash  $(Split-Path $backup -Leaf)" -Encoding ascii
if (-not $SkipObjectStore) {
    Write-Host "Mirroring MinIO artifacts to: $objectBackup"
    & docker compose -f $composeFile -p $ComposeProject run --rm --no-deps `
        --volume "${objectBackup}:/backup" minio-init `
        'mc alias set o5 http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" && mc mirror --quiet o5/artifacts /backup'
    if ($LASTEXITCODE -ne 0) { throw "MinIO mirror failed with exit code $LASTEXITCODE" }
}
Write-Host "Backup completed. SHA-256: $hash"
