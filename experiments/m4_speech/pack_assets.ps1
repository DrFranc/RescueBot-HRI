param(
    [Parameter(Mandatory=$true)][string]$Dest,
    [string]$Source = 'C:\rescuebot_assets',
    [string]$Python = 'C:\rescuebot_envs\m4\Scripts\python.exe'
)
$ErrorActionPreference = 'Stop'
if ($args.Count) { throw 'Use -Dest <empty folder> [-Source <assets>] [-Python <python.exe>].' }
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw 'Pass -Python with your Python 3.13 executable.' }
& $Python -B -X utf8 (Join-Path $PSScriptRoot 'deploy_assets.py') pack --source $Source --dest $Dest
if ($LASTEXITCODE -ne 0) { throw 'Asset export failed. Check source and use a new, empty -Dest.' }
