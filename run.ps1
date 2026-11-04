$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $venvPython)) {
    python -m venv (Join-Path $projectRoot '.venv')
}

& $venvPython -m pip install -r (Join-Path $projectRoot 'requirements.txt')
& $venvPython (Join-Path $projectRoot 'tools\init_database.py')
& $venvPython (Join-Path $projectRoot 'app.py')

