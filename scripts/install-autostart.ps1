# Start JARVIS automatically (hidden) when you sign in, and add it to the Start menu.
$ErrorActionPreference = 'Stop'
$root  = Split-Path -Parent $PSScriptRoot
$agent = Join-Path $root 'agent'
$pyw   = Join-Path $agent '.venv\Scripts\pythonw.exe'
$icon  = Join-Path $agent 'jarvis.ico'
$shell = New-Object -ComObject WScript.Shell

foreach ($dir in @([Environment]::GetFolderPath('Startup'), [Environment]::GetFolderPath('Programs'))) {
    $lnk = $shell.CreateShortcut((Join-Path $dir 'JARVIS.lnk'))
    $lnk.TargetPath = $pyw
    $lnk.Arguments = 'jarvis_agent.py'
    $lnk.WorkingDirectory = $agent
    $lnk.Description = 'JARVIS voice assistant'
    if (Test-Path $icon) { $lnk.IconLocation = $icon }
    $lnk.Save()
}

Write-Host ''
Write-Host ' JARVIS will now start automatically when you sign in to Windows.'
Write-Host ' It also appears in the Start menu as "JARVIS" (opening it again just brings the window back).'
Write-Host ''

# Start it now (hidden) so it's running right away.
Start-Process -FilePath $pyw -ArgumentList 'jarvis_agent.py' -WorkingDirectory $agent -WindowStyle Hidden
Write-Host ' JARVIS is starting. Say "Jarvis" or "Hey Jarvis" once the window appears.'
