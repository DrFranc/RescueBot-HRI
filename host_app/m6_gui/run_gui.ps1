param(
    [string]$Url = "ws://127.0.0.1:9090",
    [switch]$Demo,
    [string]$MetricsLog = ""
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ArgsList = @("-X", "utf8", (Join-Path $ScriptDir "gui_app.py"), "--url", $Url)

if ($Demo) {
    $ArgsList += "--demo"
}
if ($MetricsLog -ne "") {
    $ArgsList += @("--metrics-log", $MetricsLog)
}

Write-Host "Starting RescueBot-HRI M6 Commander GUI ($Url)..." -ForegroundColor Cyan
python @ArgsList
