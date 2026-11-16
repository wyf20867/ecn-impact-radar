$ErrorActionPreference = 'Stop'
# Build the Chinese folder name "D:\ECN 影响雷达" from Unicode code points
# so this script works regardless of file encoding.
Set-Location 'C:\'  # move working dir out of the folder we are about to rename
$cn = [string][char]0x5F71 + [char]0x54CD + [char]0x96F7 + [char]0x8FBE
$old = "D:\ECN $cn"
$new = 'D:\ecn-impact-radar'

Write-Host "This script will rename:"
Write-Host "  $old"
Write-Host "  ->  $new"
Write-Host ""

if (-not (Test-Path -LiteralPath $old)) {
    if (Test-Path -LiteralPath $new) {
        Write-Host "Folder is already renamed. Rebuilding venv anyway..."
        Set-Location $new
        uv sync
        exit 0
    }
    Write-Host "ERROR: folder not found: $old"
    exit 1
}

$ide = Get-Process -Name 'pycharm64', 'pycharm' -ErrorAction SilentlyContinue
if ($ide) {
    Write-Host "PyCharm is still running. Close it completely (File -> Exit), then run this script again."
    exit 1
}

try {
    Rename-Item -LiteralPath $old -NewName 'ecn-impact-radar'
    Write-Host "Folder renamed OK."
} catch {
    Write-Host "RENAME FAILED: $($_.Exception.Message)"
    Write-Host "Close PyCharm / MySQL / any terminal that is inside this folder, then run again."
    exit 1
}

Set-Location $new
Write-Host "Rebuilding .venv (uv sync), please wait..."
uv sync
if ($LASTEXITCODE -ne 0) {
    Write-Host "uv sync failed. Run 'uv sync' manually in $new"
}

Write-Host ""
Write-Host "DONE. Now in PyCharm: Open -> D:\ecn-impact-radar"
Write-Host "The project tree will show 'D:\ecn-impact-radar' with NO brackets."
