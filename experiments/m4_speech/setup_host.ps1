param(
    [Parameter(Mandatory=$true)][string]$From,
    [string]$AssetsDir = 'C:\rescuebot_assets',
    [string]$EnvDir = 'C:\rescuebot_envs\m4',
    [string]$Python = '',
    [string]$Wheelhouse = ''
)
$ErrorActionPreference = 'Stop'
if ($args.Count) { throw 'Check -From, -AssetsDir, -EnvDir, -Python and -Wheelhouse.' }
if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) { throw 'Install Git for Windows and reopen PowerShell. M4 needs git.exe for its run log.' }
if (-not $Python) {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $Python = & py.exe -3.13 -c 'import sys; print(sys.executable)'
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.13 x64 or provide -Python <python.exe>.' }
    } elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
        $Python = (Get-Command python.exe).Source
    }
}
if (-not $Python -or -not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw 'Install Python 3.13 x64 or provide -Python <python.exe>.'
}
$cli = @('-B','-X','utf8',(Join-Path $PSScriptRoot 'deploy_assets.py'),'setup',
         '--source',$From,'--dest',$AssetsDir,'--env-dir',$EnvDir)
if ($Wheelhouse) { $cli += @('--wheelhouse',$Wheelhouse) }
& $Python @cli
if ($LASTEXITCODE -ne 0) { throw 'Offline setup failed. Follow the preceding step-specific instructions.' }
$previous = $env:RESCUEBOT_ASSETS_DIR
try {
    $env:RESCUEBOT_ASSETS_DIR = (Resolve-Path -LiteralPath $AssetsDir).Path
    & (Join-Path $PSScriptRoot 'rehearse_live.ps1') -Python (Join-Path $EnvDir 'Scripts\python.exe') -DryRun
    if ($LASTEXITCODE -ne 0) { throw "Exit $LASTEXITCODE" }
    Write-Output 'PASS offline setup and silent rehearsal. Hardware and ROS not tested.'
} catch {
    throw "DryRun failed: $_ Check model assets, Chinese SAPI voice and the V01/V02 preflight above."
} finally {
    $env:RESCUEBOT_ASSETS_DIR = $previous
}
