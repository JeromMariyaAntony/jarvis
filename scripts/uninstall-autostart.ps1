# Remove the JARVIS sign-in and Start menu shortcuts.
foreach ($dir in @([Environment]::GetFolderPath('Startup'), [Environment]::GetFolderPath('Programs'))) {
    $path = Join-Path $dir 'JARVIS.lnk'
    if (Test-Path $path) { Remove-Item $path -Force }
}
Write-Host ' JARVIS will no longer start automatically. Run stop-jarvis.bat to stop it now.'
