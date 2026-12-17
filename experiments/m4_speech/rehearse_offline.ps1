param(
    [string]$Python = 'C:\rescuebot_envs\m4\Scripts\python.exe',
    [string]$DemoRoot = 'C:\rescuebot_assets_demo'
)
$ErrorActionPreference = 'Stop'
$clock = [Diagnostics.Stopwatch]::StartNew()
& $Python -B -X utf8 (Join-Path $PSScriptRoot 'rehearse.py') --demo-root $DemoRoot
$code = $LASTEXITCODE
$clock.Stop()
Write-Output ('Offline rehearsal (mock playback), wall time {0:N2} s' -f $clock.Elapsed.TotalSeconds)
if ($code -ne 0) { throw "Offline rehearsal failed ($code)" }
if ($clock.Elapsed.TotalSeconds -ge 120) { throw 'Offline rehearsal over 120 s' }
