# Run after installing dependencies in .venv. Ctrl+C stops the local UI.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$workspacePython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $workspacePython)) { throw 'Create .venv and install the project as described in README first.' }
& $workspacePython -m biopaper.cli init
if ($LASTEXITCODE -ne 0) { throw 'Workspace initialization failed.' }
& $workspacePython -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false
