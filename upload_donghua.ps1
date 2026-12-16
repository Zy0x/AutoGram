# =============================================================================
# AutoGram Smart Media Uploader - PowerShell Script
# Target: 'U8542241823/D-1003214112048/T8' (Topik Donghua NSFW)
# Source: E:\Data\Upload\Dong | Limit: 500 media per run
# =============================================================================

[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ArgsList
)

$Host.UI.RawUI.WindowTitle = "AutoGram Smart Media Uploader - Topic Donghua NSFW"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonScript = Join-Path $ScriptDir "tools\upload_donghua\upload_donghua.py"
$VenvPython = "F:\Dev\toolchains\py-autogram\Scripts\python.exe"

if (Test-Path -LiteralPath $VenvPython) {
    $PythonBin = $VenvPython
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $PythonBin = "python"
} else {
    Write-Host "[ERROR] Python tidak terdeteksi di PATH sistem." -ForegroundColor Red
    exit 1
}

$env:PYTHONUNBUFFERED = "1"
& $PythonBin -u $PythonScript @ArgsList
exit $LASTEXITCODE
