# =============================================================================
# AutoGram Smart Media Uploader - Donghua 3D PowerShell Launcher
# Target Default: Channel '#Gudang - Donghua 3D' (-1005796376889)
# Alternatif Topik: tambahkan '-target-kind topic' untuk '#Gudang [TD]' Topik 5
# Source: E:\Data\Upload\Donghua3D | Limit: 500 media per run
# =============================================================================

[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ArgsList
)

$Host.UI.RawUI.WindowTitle = "AutoGram Smart Media Uploader - Donghua 3D"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonScript = Join-Path $ScriptDir "tools\upload_donghua\upload_donghua.py"
$VenvPython = "F:\Dev\toolchains\py-autogram\Scripts\python.exe"

if (Test-Path -LiteralPath $VenvPython) {
    $PythonBin = $VenvPython
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $PythonBin = "python"
} else {
    Write-Host "[ERROR] Python tidak terdeteksi di PATH sistem maupun F:\Dev\toolchains\py-autogram." -ForegroundColor Red
    exit 1
}

$env:PYTHONUNBUFFERED = "1"
& $PythonBin -u $PythonScript --preset donghua3d @ArgsList
exit $LASTEXITCODE
