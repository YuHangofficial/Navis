$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
  & python -c "import sqlite3"
  if ($LASTEXITCODE) { throw 'Python 3 with sqlite3 required' }
  & npm.cmd ci
  if ($LASTEXITCODE) { throw 'Pi installation failed' }
} finally { Pop-Location }
