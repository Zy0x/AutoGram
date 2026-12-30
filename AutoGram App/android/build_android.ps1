param(
    [ValidateSet("Debug", "Release")]
    [string]$Variant = "Debug",
    [switch]$SkipBootstrap,
    [switch]$SkipNative
)

$ErrorActionPreference = "Stop"

# Debug APKs are explicitly previews. Do not ship a release APK as desktop-equivalent
# while the requested native cloud workflows are still absent.
$readinessArgs = @((Join-Path $PSScriptRoot "tools/runtime-readiness.mjs"))
if ($Variant -eq "Release") { $readinessArgs += "--require-cloud-ready" }
& node @readinessArgs
if ($LASTEXITCODE -ne 0) { throw "Android cloud acceptance is incomplete; only preview Debug builds are allowed" }

$androidRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$sharedManifestPath = "E:\Data\GitHub\Shared\AndroidToolchain\toolchain.json"
$sharedTc = $null
$sharedBp = $null
if (Test-Path -LiteralPath $sharedManifestPath) {
    $sharedManifest = Get-Content -LiteralPath $sharedManifestPath -Raw | ConvertFrom-Json
    $sharedTc = $sharedManifest.toolchain
    $sharedBp = $sharedManifest.buildProfile
}
$toolchainRoot = if ($env:AUTOGRAM_TOOLCHAIN_ROOT) {
    $env:AUTOGRAM_TOOLCHAIN_ROOT
} elseif ($sharedTc -and $sharedTc.jdkDir) {
    Split-Path -Parent $sharedTc.jdkDir
} elseif (Test-Path -LiteralPath "F:\Dev\toolchains") {
    "F:\Dev\toolchains"
} else {
    Join-Path $androidRoot ".toolchains"
}
$cacheRoot = if ($env:AUTOGRAM_BUILD_CACHE) {
    $env:AUTOGRAM_BUILD_CACHE
} elseif ($sharedTc -and $sharedTc.gradleCacheDir) {
    Split-Path -Parent $sharedTc.gradleCacheDir
} elseif (Test-Path -LiteralPath "F:\Dev\build-cache") {
    "F:\Dev\build-cache"
} else {
    Join-Path $androidRoot ".build-cache"
}
$projectTempRoot = if ($env:AUTOGRAM_TEMP_DIR) { $env:AUTOGRAM_TEMP_DIR } elseif ($sharedTc -and $sharedTc.tempRoot) { Join-Path $sharedTc.tempRoot "AutoGram" } else { "F:\Dev\temp\AutoGram" }
$launcherXmxMb = if ($sharedBp -and $sharedBp.launcherXmxMb) { [int]$sharedBp.launcherXmxMb } else { 1024 }
$jdkRoot = if ($sharedTc -and $sharedTc.jdkDir -and (Test-Path -LiteralPath (Join-Path $sharedTc.jdkDir "bin\java.exe"))) {
    $sharedTc.jdkDir
} elseif (Test-Path -LiteralPath (Join-Path $toolchainRoot "jdk-25\bin\java.exe")) {
    Join-Path $toolchainRoot "jdk-25"
} else {
    Join-Path $toolchainRoot "jdk-17"
}
$sdkRoot = if ($sharedTc -and $sharedTc.androidSdkDir) { $sharedTc.androidSdkDir } else { Join-Path $toolchainRoot "android-sdk" }
$cargoRoot = Join-Path $toolchainRoot "cargo"
$cargoTools = Join-Path $toolchainRoot "cargo-tools"
$bridgeRoot = Resolve-Path (Join-Path $PSScriptRoot "..\crates\autogram-android-bridge")
$jniRoot = Join-Path $PSScriptRoot "app\src\main\jniLibs"

if (-not $SkipBootstrap) {
    & (Join-Path $PSScriptRoot "bootstrap_toolchain.ps1")
}

$tempDir = Join-Path $cacheRoot "temp"
$gradleHome = Join-Path $cacheRoot "gradle"
$androidUserHome = Join-Path $cacheRoot "android-user-home"
New-Item -ItemType Directory -Force -Path $tempDir, $gradleHome, $androidUserHome | Out-Null

$env:TEMP = $tempDir
$env:TMP = $tempDir
$env:JAVA_HOME = $jdkRoot
$env:ANDROID_HOME = $sdkRoot
$env:ANDROID_SDK_ROOT = $sdkRoot
$env:ANDROID_NDK_HOME = Join-Path $sdkRoot "ndk\27.0.12077973"
$env:ANDROID_USER_HOME = $androidUserHome
Remove-Item env:ANDROID_PREFS_ROOT -ErrorAction SilentlyContinue
$env:ANDROID_EMULATOR_HOME = Join-Path $cacheRoot "android-emulator"
$env:ANDROID_AVD_HOME = Join-Path $cacheRoot "android-avd"
$env:GRADLE_USER_HOME = $gradleHome
$env:RUSTUP_HOME = Join-Path $toolchainRoot "rustup"
$env:CARGO_HOME = $cargoRoot
$env:CARGO_TARGET_DIR = Join-Path $projectTempRoot "cargo-target\android"
$env:GRADLE_OPTS = "-Djava.io.tmpdir=`"$tempDir`" -Dorg.gradle.user.home=`"$gradleHome`" -Xmx${launcherXmxMb}m -XX:+UseG1GC"
$fDriveToolchain = Get-ChildItem -LiteralPath (Join-Path $env:RUSTUP_HOME "toolchains") -Directory |
    Where-Object { $_.Name -like "autogram-stable-*-windows-msvc" } |
    Select-Object -First 1
if (-not $fDriveToolchain) { throw "F-drive Rust toolchain is missing; run bootstrap_toolchain.ps1 first" }
$fDriveToolchainBin = Join-Path $fDriveToolchain.FullName "bin"
$env:RUSTUP_TOOLCHAIN = $fDriveToolchain.Name
$env:RUSTC = Join-Path $fDriveToolchainBin "rustc.exe"
$cargoCompat = Join-Path $env:RUSTUP_HOME "toolchains\stable-x86_64-pc-windows-msvc\bin\cargo.exe"
$env:CARGO = if (Test-Path -LiteralPath $cargoCompat) { $cargoCompat } else { Join-Path $fDriveToolchainBin "cargo.exe" }
$cargoCompatBin = Split-Path -Parent $env:CARGO
$env:PATH = "$(Join-Path $jdkRoot 'bin');$(Join-Path $sdkRoot 'platform-tools');$(Join-Path $sdkRoot 'cmdline-tools\latest\bin');$cargoCompatBin;$fDriveToolchainBin;$(Join-Path $cargoTools 'bin');$env:PATH"

if (-not $SkipNative) {
    Write-Host "[1/4] Building host bridge and generating Kotlin bindings..."
    Push-Location $bridgeRoot
    try {
        & $env:CARGO build --lib
        if ($LASTEXITCODE -ne 0) { throw "Host UniFFI bridge build failed" }
        $hostLibrary = Join-Path $env:CARGO_TARGET_DIR "debug\autogram_android_bridge.dll"
        & $env:CARGO run --bin uniffi-bindgen -- generate --library $hostLibrary --language kotlin --out-dir bindings/kotlin --no-format
        if ($LASTEXITCODE -ne 0) { throw "Kotlin binding generation failed" }
        & node (Join-Path $PSScriptRoot "tools\normalize-native-bindings.mjs") `
            (Join-Path $bridgeRoot "bindings\kotlin\uniffi\autogram_android_bridge\autogram_android_bridge.kt")
        if ($LASTEXITCODE -ne 0) { throw "Generated binding normalization failed" }
    } finally {
        Pop-Location
    }

    Copy-Item -LiteralPath (Join-Path $bridgeRoot "bindings\kotlin\uniffi\autogram_android_bridge\autogram_android_bridge.kt") `
        -Destination (Join-Path $PSScriptRoot "app\src\main\java\uniffi\autogram_android_bridge\autogram_android_bridge.kt") -Force

    Write-Host "[2/4] Building Rust shared libraries for Android ABIs..."
    New-Item -ItemType Directory -Force -Path $jniRoot | Out-Null
    Push-Location $bridgeRoot
    try {
        $nativeArgs = @("-o", $jniRoot, "--platform", "24", "-t", "arm64-v8a", "-t", "armeabi-v7a", "-t", "x86_64", "-t", "x86")
        if ($Variant -eq "Release") { $nativeArgs += @("build", "--lib", "--release") } else { $nativeArgs += @("build", "--lib") }
        & $env:CARGO ndk @nativeArgs
        if ($LASTEXITCODE -ne 0) { throw "Android Rust library build failed" }
    } finally {
        Pop-Location
    }
}

. (Join-Path $PSScriptRoot 'tools/local_signing.ps1')
$localSigning = Get-AutoGramLocalSigning
$previousSigningStore = $env:AUTOGRAM_SIGNING_STORE
$previousSigningAlias = $env:AUTOGRAM_SIGNING_ALIAS
$previousSigningPassword = $env:AUTOGRAM_SIGNING_PASSWORD
Push-Location $PSScriptRoot
try {
    $env:AUTOGRAM_SIGNING_STORE = $localSigning.StoreFile
    $env:AUTOGRAM_SIGNING_ALIAS = $localSigning.Alias
    $signingCredential = New-Object Management.Automation.PSCredential($localSigning.Alias, $localSigning.Password)
    $env:AUTOGRAM_SIGNING_PASSWORD = $signingCredential.GetNetworkCredential().Password
    Write-Host "Local signing certificate: $($localSigning.CertificateSha256)"
    Write-Host "[3/4] Running Android unit tests and lint..."
    $gradleWrapper = Join-Path $PSScriptRoot "gradlew.bat"
    & $gradleWrapper --no-daemon --no-configuration-cache --project-dir $PSScriptRoot --stacktrace testDebugUnitTest lintDebug
    if ($LASTEXITCODE -ne 0) { throw "Android tests or lint failed" }

    Write-Host "[4/4] Assembling Android APK..."
    $assembleTask = if ($Variant -eq "Release") { "assembleRelease" } else { "assembleDebug" }
    & $gradleWrapper --no-daemon --no-configuration-cache --project-dir $PSScriptRoot --stacktrace $assembleTask
    if ($LASTEXITCODE -ne 0) { throw "Android APK assembly failed" }

    $apkFolder = Join-Path $PSScriptRoot "app\build\outputs\apk\$($Variant.ToLowerInvariant())"
    & (Join-Path $PSScriptRoot "tools\verify_native_apks.ps1") -ApkDirectory $apkFolder
    if ($LASTEXITCODE -ne 0) { throw 'Native APK verification failed' }
    $apksigner = Join-Path $sdkRoot 'build-tools/34.0.0/apksigner.bat'
    Get-ChildItem -LiteralPath $apkFolder -Filter "*.apk" | ForEach-Object {
        $certificateOutput = & $apksigner verify --print-certs $_.FullName 2>&1
        if ($LASTEXITCODE -ne 0) { throw 'APK signature verification failed' }
        $certificateMatch = [regex]::Match(($certificateOutput -join "`n"), 'Signer #1 certificate SHA-256 digest: ([0-9a-fA-F]{64})')
        if (-not $certificateMatch.Success -or $certificateMatch.Groups[1].Value.ToLowerInvariant() -ne $localSigning.CertificateSha256) {
            throw 'APK signer differs from the permanent local identity'
        }
        Write-Host "APK: $($_.FullName) ($([math]::Round($_.Length / 1MB, 2)) MB)"
    }
} finally {
    $env:AUTOGRAM_SIGNING_STORE = $previousSigningStore
    $env:AUTOGRAM_SIGNING_ALIAS = $previousSigningAlias
    $env:AUTOGRAM_SIGNING_PASSWORD = $previousSigningPassword
    Pop-Location
}
