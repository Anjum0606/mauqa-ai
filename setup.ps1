# Mauqa.ai — one-time setup
#
# Run this from C:\Projects\mauqa-ai AFTER extracting the zip:
#     powershell -ExecutionPolicy Bypass -File .\setup.ps1
#
# It does four things, and nothing destructive:
#   1. merges the Mauqa values into app.json, keeping your plugins
#   2. removes the two leftover template files
#   3. makes sure .gitignore blocks secrets
#   4. checks every file that must exist actually does

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Write-Host ""
Write-Host "Mauqa.ai setup" -ForegroundColor Cyan
Write-Host "--------------"

# --- 1. app.json ------------------------------------------------------------
$appJsonPath = Join-Path $root "app.json"
if (Test-Path $appJsonPath) {
    Copy-Item $appJsonPath "$appJsonPath.backup" -Force
    $cfg = Get-Content $appJsonPath -Raw | ConvertFrom-Json

    $cfg.expo.name = "Mauqa.ai"
    $cfg.expo.slug = "mauqa-ai"
    $cfg.expo.icon = "./assets/icon.png"
    $cfg.expo.userInterfaceStyle = "light"

    if (-not $cfg.expo.android) {
        $cfg.expo | Add-Member -NotePropertyName android -NotePropertyValue ([pscustomobject]@{}) -Force
    }
    $cfg.expo.android | Add-Member -NotePropertyName package -NotePropertyValue "com.mauqaai.app" -Force
    $cfg.expo.android | Add-Member -NotePropertyName adaptiveIcon -NotePropertyValue ([pscustomobject]@{
        foregroundImage = "./assets/adaptive-icon.png"
        backgroundColor = "#FFFFFF"
    }) -Force

    if (-not $cfg.expo.web) {
        $cfg.expo | Add-Member -NotePropertyName web -NotePropertyValue ([pscustomobject]@{}) -Force
    }
    $cfg.expo.web | Add-Member -NotePropertyName favicon -NotePropertyValue "./assets/favicon.png" -Force

    # splash: replace only the expo-splash-screen plugin entry, keep the rest
    $plugins = @()
    $hadSplash = $false
    foreach ($p in $cfg.expo.plugins) {
        if ($p -is [array] -and $p[0] -eq "expo-splash-screen") {
            $hadSplash = $true
            $plugins += ,@("expo-splash-screen", [pscustomobject]@{
                image           = "./assets/splash-icon.png"
                imageWidth      = 220
                resizeMode      = "contain"
                backgroundColor = "#FFFFFF"
            })
        } else {
            $plugins += ,$p
        }
    }
    if (-not $hadSplash) {
        $plugins += ,@("expo-splash-screen", [pscustomobject]@{
            image           = "./assets/splash-icon.png"
            imageWidth      = 220
            resizeMode      = "contain"
            backgroundColor = "#FFFFFF"
        })
    }
    $cfg.expo.plugins = $plugins

    $cfg | ConvertTo-Json -Depth 20 | Set-Content $appJsonPath -Encoding UTF8
    Write-Host "  app.json updated (backup saved as app.json.backup)" -ForegroundColor Green
} else {
    Write-Host "  app.json not found - are you running this from C:\Projects\mauqa-ai ?" -ForegroundColor Red
    exit 1
}

# --- 2. leftovers -----------------------------------------------------------
foreach ($leftover in @("src\app\explore.tsx", "AGENTS.md")) {
    $p = Join-Path $root $leftover
    if (Test-Path $p) { Remove-Item $p -Force; Write-Host "  removed $leftover" -ForegroundColor Green }
}

# --- 3. secrets stay out of git --------------------------------------------
$gi = Join-Path $root ".gitignore"
$needed = @(".env", "*.keystore", "google-services.json", "serviceAccountKey.json", "backend/*.db", "backend/.venv/")
if (Test-Path $gi) {
    $current = Get-Content $gi -Raw
    $added = @()
    foreach ($line in $needed) {
        if ($current -notmatch [regex]::Escape($line)) { $added += $line }
    }
    if ($added.Count -gt 0) {
        Add-Content $gi "`n# Mauqa.ai - never commit these`n$($added -join "`n")"
        Write-Host "  .gitignore now blocks secrets" -ForegroundColor Green
    }
}

# --- 4. verify --------------------------------------------------------------
$must = @(
    "src\app\index.tsx", "src\app\_layout.tsx",
    "src\mauqa\theme.ts", "src\mauqa\types.ts", "src\mauqa\jobs.ts", "src\mauqa\assistant.ts",
    "src\mauqa\components\ChatBubble.tsx", "src\mauqa\components\JobCard.tsx",
    "src\mauqa\components\ProfileCard.tsx", "src\mauqa\components\QuickReplies.tsx",
    "assets\icon.png", "assets\adaptive-icon.png", "assets\splash-icon.png",
    "CLAUDE.md", "docs\BUILD_PLAN.md", "backend\main.py"
)
$missing = @()
foreach ($f in $must) { if (-not (Test-Path (Join-Path $root $f))) { $missing += $f } }

Write-Host ""
if ($missing.Count -eq 0) {
    Write-Host "  All files present. Setup complete." -ForegroundColor Green
    Write-Host ""
    Write-Host "  Next:  npx expo start" -ForegroundColor Cyan
    Write-Host "  Then scan the QR code with Expo Go on your phone."
} else {
    Write-Host "  Missing files - the zip may not have extracted fully:" -ForegroundColor Red
    $missing | ForEach-Object { Write-Host "    $_" -ForegroundColor Red }
}
Write-Host ""
