param(
    [ValidateSet('--dry-run','live')][string]$Mode = 'live',
    [string]$Python = 'C:\rescuebot_envs\m4\Scripts\python.exe',
    [ValidateSet('half','ptt')][string]$Duplex = 'half',
    [ValidateSet('normal','missing','lowsnr')][string]$Case = 'normal',
    [string]$Url = 'ws://127.0.0.1:9090',
    [string]$InputName = '',
    [string]$OutputName = '',
    [Alias('dry-run')][switch]$DryRun
)
$ErrorActionPreference = 'Stop'
if ($Mode -eq '--dry-run') { $DryRun = $true }
if ($args.Count) { throw 'Unknown arguments. Use -DryRun, -Duplex half or -Duplex ptt.' }
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw "Missing Python: $Python" }
$cli = @('-B','-X','utf8',(Join-Path $PSScriptRoot 'live_capture.py'),'--duplex',$Duplex,'--case',$Case,'--url',$Url)
if ($DryRun) { $cli += '--dry-run' }
if ($InputName) { $cli += @('--input-name',$InputName) }
if ($OutputName) { $cli += @('--output-name',$OutputName) }
if (-not $DryRun) { Write-Output 'Live simulation: microphone and loudspeaker enabled. Ctrl+C to finish.' }
& $Python @cli
if ($LASTEXITCODE -ne 0) { throw "Rehearsal failed ($LASTEXITCODE)" }
