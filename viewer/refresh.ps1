# Refresh only rendered score data, using outbound SSH from the laptop.
param([Parameter(Mandatory)][string]$Server)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    New-Item -ItemType Directory -Force .lab/viewer/dist | Out-Null
    ./.venv/Scripts/python.exe viewer/snapshot.py
    if ($LASTEXITCODE) { throw "No se pudo preparar la biblioteca." }
    scp .lab/viewer/dist/scores.json "${Server}:/srv/viewer/scores.next"
    if ($LASTEXITCODE) { throw "No se pudo subir la biblioteca." }
    ssh $Server 'cd /srv/viewer && chmod 644 scores.next && mv scores.next site/scores.json'
    if ($LASTEXITCODE) { throw "No se pudo activar la nueva biblioteca." }
} finally {
    Pop-Location
}
