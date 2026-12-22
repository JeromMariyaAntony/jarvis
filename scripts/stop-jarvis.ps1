# Stop the JARVIS agent (and its phone tunnel, if one is running).
$root  = Split-Path -Parent $PSScriptRoot
$agent = Join-Path $root 'agent'
$port  = 8765
$envFile = Join-Path $agent '.env'
if (Test-Path $envFile) {
    $line = Select-String -Path $envFile -Pattern '^\s*JARVIS_PORT\s*=\s*(\d+)' | Select-Object -First 1
    if ($line) { $port = [int]$line.Matches[0].Groups[1].Value }
}
$stopped = $false
Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
    Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
    $stopped = $true
}
$pidFile = Join-Path $agent '.tunnel_pid'
if (Test-Path $pidFile) {
    $tunnelPid = [int](Get-Content $pidFile)
    Stop-Process -Id $tunnelPid -Force -ErrorAction SilentlyContinue
    Remove-Item $pidFile -Force
}
if ($stopped) { Write-Host ' JARVIS stopped.' } else { Write-Host ' JARVIS was not running.' }
