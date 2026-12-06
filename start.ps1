$ErrorActionPreference = 'Stop'
$userAgentDir = Join-Path $HOME '.pi/agent'
if (!$env:PI_CODING_AGENT_DIR -or !(Test-Path (Join-Path $env:PI_CODING_AGENT_DIR 'models.json'))) {
  if (Test-Path (Join-Path $userAgentDir 'models.json')) { $env:PI_CODING_AGENT_DIR = $userAgentDir }
}
$pkg = Get-AppxPackage -Name OpenAI.Codex | Sort-Object Version -Descending | Select-Object -First 1
if ($pkg -and !$env:NAVIS_CODEX_EXE) { $env:NAVIS_CODEX_EXE = Join-Path $pkg.InstallLocation 'app/resources/codex.exe' }
$cli = Join-Path $PSScriptRoot 'node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js'
if (!(Test-Path $cli)) { & "$PSScriptRoot/install.ps1" }
$defaults = @()
if ($env:NAVIS_PI_MODEL) { $defaults = @('--model', $env:NAVIS_PI_MODEL) }
elseif ($env:PI_CODING_AGENT_DIR -and (Test-Path (Join-Path $env:PI_CODING_AGENT_DIR 'models.json')) -and (Select-String -LiteralPath (Join-Path $env:PI_CODING_AGENT_DIR 'models.json') -Pattern '"keyan1"' -Quiet)) { $defaults = @('--model','keyan1/gpt-6.2-sol') }
& node $cli @defaults -e "$PSScriptRoot/navis.mjs" --tools convene_meeting,wait_for_turn,list_agents,assign_task,relay_message,list_messages,send_message,get_agent_status,get_task_result,cancel_task,resume_session,work_report,search_tasks,classify_task @args
exit $LASTEXITCODE
