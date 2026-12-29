$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$python = (Get-Command python -ErrorAction Stop).Source
if (Test-Path -LiteralPath ".venv\Scripts\python.exe") {
    $python = (Resolve-Path ".venv\Scripts\python.exe").Path
}
& $python -X utf8 launch.py --open --seed
