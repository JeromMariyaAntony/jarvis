# Publish the web/ folder to GitHub Pages (the gh-pages branch). Run after changing the UI.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
git subtree split --prefix web -b gh-pages-deploy | Out-Null
git push origin gh-pages-deploy:gh-pages --force
git branch -D gh-pages-deploy | Out-Null
Write-Host ' Published. GitHub Pages updates in about a minute.'
