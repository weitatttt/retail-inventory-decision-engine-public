param([Parameter(Mandatory=$true)][string]$Archive)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (Get-Command python -ErrorAction SilentlyContinue) {
    & python scripts/reproduce.py --archive $Archive
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3.13 scripts/reproduce.py --archive $Archive
} else { throw 'CPython 3.13 is required.' }
if ($LASTEXITCODE -ne 0) { throw 'Reproduction failed; inspect terminal and outputs/private.' }
