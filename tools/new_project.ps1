# Generate the AI-collaboration skeleton for a project from this template, then run the smoke test.
#
#   powershell -NoProfile -File tools\new_project.ps1 -Name "<project name>" -Path "<project root>"
#
# If scripts are blocked, leave the policy unchanged and see docs/START.md for the Python command.
# Optional: -Slug <inbox channel, lowercase ascii>   -Python <python.exe>   -Force (legacy switch, do not use)   -SkipSmoke
#           -Collab [-CollabDir <shared folder>]: kept for compatibility; installs the optional module 'collab'.
#           -NoGit: do not run 'git init' (by default a new local repo is created unless the folder is already in one
#           or sits in a cloud-synced folder).
#           -Group <name>: which module group to install (default: basic; 'none' = no module group). List them: python tools\scaffold.py --list
#           -Modules <name,name>: also install these modules (dependencies are installed automatically).
# Only a failed scaffold (e.g. the target folder cannot be written) stops with an error. Smoke test and self-check only report.
# Use a new path or an empty directory. Existing projects cannot be initialized or upgraded in place.
# -Force cannot bypass this check and skips Engineering Kit setup and some failure checks.
# This file is ASCII-only on purpose (Windows PowerShell 5.1 misreads UTF-8 scripts without a BOM). Messages come from the Python scripts.
param(
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $true)][string]$Path,
    [string]$Slug = '',
    [string]$Python = '',
    [switch]$Force,
    [switch]$SkipSmoke,
    [switch]$Collab,
    [string]$CollabDir = '',
    [string]$Group = 'basic',
    [string[]]$Modules = @(),
    [switch]$NoGit
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $Python) {
    foreach ($candidate in @('python', 'py')) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($cmd) {
            $probe = & $cmd.Source -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')"
            if ($LASTEXITCODE -eq 0 -and $probe) { $Python = $probe.Trim(); break }
        }
    }
}
if (-not $Python -or -not (Test-Path -LiteralPath $Python)) {
    throw 'Python 3.10+ not found. Install it or pass -Python <full path to python.exe>.'
}
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONDONTWRITEBYTECODE = '1'   # keep the template folder untouched: no __pycache__ written into it

$scaffoldArgs = @('-X', 'utf8', (Join-Path $here 'scaffold.py'), '--name', $Name, '--path', $Path, '--python', $Python)
if ($Slug) { $scaffoldArgs += @('--slug', $Slug) }
if ($Force) { $scaffoldArgs += '--force' }
if ($NoGit) { $scaffoldArgs += '--no-git' }
if ($Collab) { $Modules = @('collab') + $Modules }
$modList = (($Modules | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ }) -join ',')
$scaffoldArgs += @('--group', $Group)
if ($modList) { $scaffoldArgs += @('--modules', $modList) }
if ($CollabDir) { $scaffoldArgs += @('--collab-dir', $CollabDir) }
& $Python @scaffoldArgs
if ($LASTEXITCODE -ne 0) { throw 'scaffold failed: the project was not created (see the error above)' }

$warn = @()
if (-not $SkipSmoke) {
    & $Python -X utf8 (Join-Path $here 'smoke.py') --python $Python --target $Path
    if ($LASTEXITCODE -ne 0) { $warn += 'smoke test reported failures (lines marked as failed above); the project was still created' }
}
$kb = Join-Path $Path 'knowledge\tools\kb.py'
if (Test-Path -LiteralPath $kb) { & $Python -X utf8 $kb build | Out-Null }
& $Python -I -B (Join-Path $Path 'ops\selfcheck.py')
foreach ($w in $warn) { Write-Host ('WARNING: ' + $w) }
Write-Host ''
Write-Host ('Done. Next: open ' + (Join-Path $Path 'AGENTS.md') + ' and fill in the parts marked as to-be-filled.')
Write-Host 'The template folder is read-only for other projects: work in your own project folder from now on.'
