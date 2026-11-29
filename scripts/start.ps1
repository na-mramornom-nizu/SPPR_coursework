param([int]$Port = 8011)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Сначала создайте .venv и установите requirements.txt по README.md.'
}
Push-Location $projectRoot
try {
    & $pythonPath -X utf8 scripts/local_database.py
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось запустить PostgreSQL.' }
    & $pythonPath -X utf8 manage.py migrate --noinput
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось применить миграции.' }
    & $pythonPath -X utf8 manage.py collectstatic --noinput
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось собрать стили.' }
    Write-Host "Откройте http://127.0.0.1:$Port"
    & $pythonPath -m waitress "--listen=127.0.0.1:$Port" config.wsgi:application
} finally {
    Pop-Location
}
