$ErrorActionPreference = "Stop"
$rootDir = (Get-Item "$PSScriptRoot\..").FullName
$frontendDir = Join-Path $rootDir "AutoGram App\frontend"
$tempRoot = if ($env:AUTOGRAM_TEMP_DIR) { $env:AUTOGRAM_TEMP_DIR } else { "F:\Dev\temp\AutoGram" }
$assetsRoot = if ($env:AUTOGRAM_ASSETS_DIR) { $env:AUTOGRAM_ASSETS_DIR } else { "E:\Data\AutoGram-Data\assets" }
$outputDir = Join-Path $tempRoot "output\desktop"
$cargoTarget = Join-Path $tempRoot "cargo-target\desktop"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   AUTOGRAM DESKTOP BUILDER (WINDOWS TAURI RELEASE)" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "Project Root : $rootDir"
Write-Host "Frontend Dir : $frontendDir"
Write-Host "Assets Dir   : $assetsRoot"
Write-Host "Cargo Target : $cargoTarget"
Write-Host "Output Dir   : $outputDir"
Write-Host ""

New-Item -ItemType Directory -Force -Path $outputDir, $cargoTarget | Out-Null

# Stage offline self-contained binaries (ffmpeg, ffprobe, yt-dlp) into Tauri bundle resources
$stagedFiles = @()
$ffmpegStageDir = Join-Path $rootDir "AutoGram App\plugins\ffmpeg-extractor\bin"
$ytdlpStageDir = Join-Path $rootDir "AutoGram App\plugins\ytdlp-extractor\bin"
New-Item -ItemType Directory -Force -Path $ffmpegStageDir, $ytdlpStageDir | Out-Null

foreach ($pair in @(
    @{ Src = (Join-Path $assetsRoot "ffmpeg\ffmpeg.exe");  Dst = (Join-Path $ffmpegStageDir "ffmpeg.exe") },
    @{ Src = (Join-Path $assetsRoot "ffmpeg\ffprobe.exe"); Dst = (Join-Path $ffmpegStageDir "ffprobe.exe") },
    @{ Src = (Join-Path $assetsRoot "ytdlp\yt-dlp.exe");   Dst = (Join-Path $ytdlpStageDir "yt-dlp.exe") }
)) {
    if (Test-Path -LiteralPath $pair.Src) {
        Copy-Item -LiteralPath $pair.Src -Destination $pair.Dst -Force
        $stagedFiles += $pair.Dst
        Write-Host "  -> Staged offline binary: $(Split-Path -Leaf $pair.Dst)" -ForegroundColor DarkCyan
    }
}

try {
    Set-Location $frontendDir

    Write-Host "[1/3] Compiling React Vite Frontend..." -ForegroundColor Yellow
    & npm run build
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Failed to build Vite frontend." -ForegroundColor Red
        exit 1
    }

    Write-Host "[2/3] Compiling Rust Tauri Native Engine..." -ForegroundColor Yellow
    $env:CARGO_TARGET_DIR = $cargoTarget
    & npm run tauri build
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Failed to compile Tauri desktop binary." -ForegroundColor Red
        exit 1
    }

    Write-Host "[3/3] Copying Production Binaries to $outputDir..." -ForegroundColor Yellow
    $bundleDir = Join-Path $cargoTarget "release\bundle"
    $releaseDir = Join-Path $cargoTarget "release"

    if (Test-Path $bundleDir) {
        Get-ChildItem -Path $bundleDir -Recurse -Include *.msi, *.exe | ForEach-Object {
            Copy-Item $_.FullName -Destination $outputDir -Force
            Write-Host "  -> Packaged: $($_.Name)" -ForegroundColor Green
        }
    }

    if (Test-Path (Join-Path $releaseDir "frontend.exe")) {
        Copy-Item (Join-Path $releaseDir "frontend.exe") -Destination (Join-Path $outputDir "AutoGram.exe") -Force
        Write-Host "  -> Executable: AutoGram.exe" -ForegroundColor Green
    }

    Write-Host ""
    Write-Host "==========================================================" -ForegroundColor Green
    Write-Host " [SUCCESS] AutoGram Desktop Build Complete!" -ForegroundColor Green
    Write-Host " Output Location: $outputDir" -ForegroundColor Green
    Write-Host "==========================================================" -ForegroundColor Green
} finally {
    # Keep repository 100% pure code: remove temporary staged binaries after bundling
    foreach ($f in $stagedFiles) {
        Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue
    }
}
