# =============================================================================
# AutoGram Smart Media Uploader - Ready Exact-Channel Uploader (PowerShell)
# Memindai seluruh folder '#Gudang - ...' di E:\Data\Upload\Ready dan mengirim
# langsung ke Channel Utama dengan nama yang sama persis (anti salah tujuan).
# =============================================================================

[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ArgsList
)

$Host.UI.RawUI.WindowTitle = "AutoGram Smart Media Uploader - Ready Exact Channels"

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
& $PythonBin -u $PythonScript --upload-ready @ArgsList
exit $LASTEXITCODE
