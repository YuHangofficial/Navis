$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = [Console]::InputEncoding
. (Join-Path $HOME '.claude-providers/launchers.ps1')
$message = [Console]::In.ReadToEnd()
Start-ClaudeProvider -Provider $env:NAVIS_CLAUDE_PROFILE -ExtraArgs (@($args) + @($message))
exit $LASTEXITCODE
