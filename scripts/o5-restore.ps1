param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,
    [string]$ComposeProject = "shortdrama-o5",
    [switch]$SkipObjectStore,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
if (-not $Force) {
    throw "Restore replaces database contents. Re-run with -Force after verifying the backup."
}
$composeFile = Join-Path $PSScriptRoot "..\docker-compose.o5.yml"
$resolvedBackup = [System.IO.Path]::GetFullPath($BackupFile)
if (-not (Test-Path -LiteralPath $resolvedBackup -PathType Leaf)) {
    throw "Backup file does not exist: $resolvedBackup"
}
$expectedHash = $null
$hashFile = "$resolvedBackup.sha256"
if (Test-Path -LiteralPath $hashFile -PathType Leaf) {
    $expectedHash = ((Get-Content -Raw -LiteralPath $hashFile).Trim() -split "\s+")[0]
    $actualHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $resolvedBackup).Hash
    if ($actualHash -ne $expectedHash) { throw "Backup SHA-256 mismatch" }
}

$containerBackup = "/tmp/agent-platform-restore.dump"
Write-Host "Copying backup into the isolated PostgreSQL container"
& docker compose -f $composeFile -p $ComposeProject cp $resolvedBackup "postgres:$containerBackup"
if ($LASTEXITCODE -ne 0) { throw "docker compose cp failed with exit code $LASTEXITCODE" }

Write-Host "Restoring database"
& docker compose -f $composeFile -p $ComposeProject exec -T postgres `
    pg_restore -U platform -d platform --clean --if-exists --no-owner $containerBackup
if ($LASTEXITCODE -ne 0) { throw "pg_restore failed with exit code $LASTEXITCODE" }
$objectBackup = "$resolvedBackup.objects"
if (-not $SkipObjectStore -and (Test-Path -LiteralPath $objectBackup -PathType Container)) {
    Write-Host "Restoring MinIO artifacts"
    & docker compose -f $composeFile -p $ComposeProject run --rm --no-deps `
        --volume "${objectBackup}:/backup" minio-init `
        'mc alias set o5 http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" && mc mirror --overwrite --remove /backup o5/artifacts'
    if ($LASTEXITCODE -ne 0) { throw "MinIO restore failed with exit code $LASTEXITCODE" }
}
Write-Host "Restore completed"
