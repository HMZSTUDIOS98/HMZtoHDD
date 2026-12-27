# Build the onedir application and package it with Inno Setup 6 or 7.
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot "releases") | Out-Null
$setupAssets = @(
    "logo.ico",
    "setup_bg.png",
    "setup_sidebar.bmp",
    "setup_small.png",
    "setup_slide_1.bmp",
    "setup_slide_2.bmp",
    "setup_slide_3.bmp",
    "setup_slide_4.bmp"
)
foreach ($asset in $setupAssets) {
    $assetPath = Join-Path (Join-Path $projectRoot "assets") $asset
    if (-not (Test-Path -LiteralPath $assetPath -PathType Leaf)) {
        throw "Setup asset not found: $assetPath"
    }
}

Push-Location $projectRoot
try {
    & (Join-Path $projectRoot "build_exe.ps1")
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller derlemesi başarısız oldu (kod $LASTEXITCODE)."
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
        throw "Inno Setup 6/7 ISCC.exe not found. Install Inno Setup and retry."
    }

    & $isccPath (Join-Path $projectRoot "installer\HMZtoHDD.iss")
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup derlemesi başarısız oldu (kod $LASTEXITCODE)."
    }

    $issText = Get-Content -LiteralPath (Join-Path $projectRoot "installer\HMZtoHDD.iss") -Raw -Encoding UTF8
    if ($issText -notmatch '(?m)^#define MyAppVersion "([^"]+)"') {
        throw "HMZtoHDD.iss içinden uygulama sürümü okunamadı."
    }
    $appVersion = $Matches[1]
    $setupName = "HMZtoHDD-v$($appVersion)-Setup.exe"
    $setupPath = Join-Path (Join-Path $projectRoot "releases") $setupName
    if (-not (Test-Path -LiteralPath $setupPath -PathType Leaf)) {
        throw "Derlenen Setup bulunamadı: $setupPath"
    }
    $setupHash = (Get-FileHash -LiteralPath $setupPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $checksumName = "$setupName.sha256"
    [System.IO.File]::WriteAllText(
        "$setupPath.sha256",
        "$setupHash  $setupName`r`n",
        [System.Text.Encoding]::ASCII
    )

    $changelogText = Get-Content -LiteralPath (Join-Path $projectRoot "CHANGELOG.md") -Raw -Encoding UTF8
    $escapedVersion = [regex]::Escape($appVersion)
    $sectionMatch = [regex]::Match(
        $changelogText,
        "(?ms)^## v$escapedVersion[^\r\n]*\r?\n(.*?)(?=^## |\z)"
    )
    if (-not $sectionMatch.Success) {
        throw "CHANGELOG.md içinde v$appVersion sürüm kataloğu bulunamadı."
    }
    $releaseSection = $sectionMatch.Groups[1].Value
    $featureMatch = [regex]::Match(
        $releaseSection,
        "(?ms)^### (?:Neler Eklendi\?|Bu sürümde neler var\?)\s*\r?\n(.*?)(?=^### |\z)"
    )
    if (-not $featureMatch.Success) {
        throw "CHANGELOG.md içinde v$appVersion için 'Neler Eklendi?' veya 'Bu sürümde neler var?' bölümü bulunamadı."
    }
    $featureSection = $featureMatch.Groups[1].Value
    $removedMatch = [regex]::Match($releaseSection, "(?ms)^### Neler Kaldırıldı\?\s*\r?\n(.*?)(?=^### |\z)")
    $fixedMatch = [regex]::Match($releaseSection, "(?ms)^### Neler Fixlendi\?\s*\r?\n(.*?)(?=^### |\z)")
    $securityMatch = [regex]::Match($releaseSection, "(?ms)^### Güvenlik Açıkları Fixleri\s*\r?\n(.*?)(?=^### |\z)")
    $pendingMatch = [regex]::Match($releaseSection, "(?ms)^### Yayın sonrası doğrulama\s*\r?\n(.*)$")

    function Get-BulletItems([string]$text) {
        if ([string]::IsNullOrWhiteSpace($text)) { return @() }
        return @(
            $text -split "`r?`n" |
            Where-Object { $_ -match '^\s*-\s+' } |
            ForEach-Object { ($_ -replace '^\s*-\s+', '').Trim() }
        )
    }

    $features = Get-BulletItems $featureSection
    $removed = Get-BulletItems $removedMatch.Groups[1].Value
    $fixes = Get-BulletItems $fixedMatch.Groups[1].Value
    $securityFixes = Get-BulletItems $securityMatch.Groups[1].Value
    $validationPending = Get-BulletItems $pendingMatch.Groups[1].Value
    if ($features.Count -eq 0) {
        throw "v$appVersion için katalog özelliği bulunamadı; Release oluşturulmadı."
    }

    $channel = if ($appVersion -match '(?i)-alpha') { "alpha" } elseif ($appVersion -match '(?i)-beta') { "beta" } elseif ($appVersion -match '(?i)-rc') { "rc" } else { "stable" }
    $githubPreRelease = ($channel -eq "beta")
    $githubReleaseType = if ($githubPreRelease) { "pre-release" } else { "release" }
    $catalog = [ordered]@{
        schema_version = 1
        product = "HMZtoHDD"
        version = $appVersion
        tag_name = "v$appVersion"
        channel = $channel
        github_prerelease = $githubPreRelease
        github_release_type = $githubReleaseType
        installer = [ordered]@{
            asset = $setupName
            sha256_asset = $checksumName
            sha256 = $setupHash
            size_bytes = (Get-Item -LiteralPath $setupPath).Length
        }
        update_behavior = "GitHub Releases Setup asset is SHA-256 verified before download commit and re-verified before elevated launch. Stable Inno AppId and UsePreviousAppDir retain an existing install path."
        features = $features
        removed = $removed
        fixes = $fixes
        security_fixes = $securityFixes
        validation_pending = $validationPending
    }
    $catalogJson = ConvertTo-Json -InputObject $catalog -Depth 6
    $catalogPath = Join-Path $projectRoot "release_catalog.json"
    [System.IO.File]::WriteAllText(
        $catalogPath,
        $catalogJson + [Environment]::NewLine,
        [System.Text.UTF8Encoding]::new($false)
    )
    Copy-Item -LiteralPath $catalogPath -Destination (Join-Path $projectRoot "releases\release_catalog.json") -Force
    Write-Host "Release kataloğu ve checksum hazır: $catalogPath"
    Write-Host "GitHub Release varlıkları: $setupName, $checksumName"
} finally {
    Pop-Location
}
