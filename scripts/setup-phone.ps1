# Enable phone access: installs Cloudflare's tunnel client and turns on JARVIS_REMOTE.
$root    = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root 'agent\.env'

Write-Host ''
Write-Host ' This lets your phone reach JARVIS on this laptop from anywhere, through a temporary'
Write-Host ' Cloudflare address. Every connection still needs your pair code (inside the QR code).'
Write-Host ''

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue) -and
    -not (Test-Path "${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe")) {
    Write-Host ' Installing cloudflared with winget...'
    winget install --id Cloudflare.cloudflared -e --accept-source-agreements --accept-package-agreements
}

if (-not (Test-Path $envFile)) { Copy-Item (Join-Path $root 'agent\.env.example') $envFile }
$content = Get-Content $envFile -Raw
if ($content -match '(?m)^\s*JARVIS_REMOTE\s*=') {
    $content = [regex]::Replace($content, '(?m)^\s*JARVIS_REMOTE\s*=.*$', 'JARVIS_REMOTE=true')
} else {
    $content = $content.TrimEnd() + "`r`nJARVIS_REMOTE=true`r`n"
}
Set-Content -Path $envFile -Value $content -Encoding utf8 -NoNewline

Write-Host ''
Write-Host ' Done. Restart JARVIS (stop-jarvis.bat, then start-jarvis.bat or sign out and in),'
Write-Host ' open Settings in the JARVIS window and scan the QR code with your phone.'
