# Build the onedir application and package it with Inno Setup 6 or 7.
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot "releases") | Out-Null
$setupAssets = @("logo.ico", "setup_sidebar.bmp", "setup_small.bmp")
foreach ($asset in $setupAssets) {
    $assetPath = Join-Path (Join-Path $projectRoot "assets") $asset
    if (-not (Test-Path -LiteralPath $assetPath -PathType Leaf)) {
        throw "Setup varlığı bulunamadı: $assetPath"
    }
}

Push-Location $projectRoot
try {
    & (Join-Path $projectRoot "build_exe.ps1")
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller derlemesi ba�ar�s�z oldu (kod $LASTEXITCODE)."
    }

    $isccCommand = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    $candidates = @(
        "D:\Inno Setup 7\ISCC.exe",
        "D:\Inno Setup 6\ISCC.exe",
        "C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        "C:\Program Files\Inno Setup 7\ISCC.exe",
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    $isccPath = if ($isccCommand) { $isccCommand.Source } else {
        $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    }
    if (-not $isccPath) {
        throw "Inno Setup 6/7 ISCC.exe bulunamadı. Inno Setup'ı yükleyip tekrar deneyin."
    }

    & $isccPath (Join-Path $projectRoot "installer\HMZtoHDD.iss")
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup derlemesi ba�ar�s�z oldu (kod $LASTEXITCODE)."
    }
} finally {
    Pop-Location
}
