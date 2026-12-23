param(
    $NocttyCommand = 'C:\Program Files\noctty\noctty.com',
    $Reload = $false,
    # Validate the package and Noctty, then stop before writing anything
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

$packageRoot = $PSScriptRoot
$nocttyData = Join-Path $env:LOCALAPPDATA 'noctty'
$configPath = Join-Path $nocttyData 'config.ghostty'
$themesDir = Join-Path $nocttyData 'themes'
$shadersDir = Join-Path $nocttyData 'shaders'

$requiredFiles = @(
    (Join-Path $packageRoot 'config.ghostty'),
    (Join-Path $packageRoot 'shaders\cursor-trail.glsl'),
    (Join-Path $packageRoot 'shaders\smooth-cursor.glsl')
)
foreach ($file in $requiredFiles) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        throw "Package file missing: $file"
    }
}

$themeCount = @(Get-ChildItem -LiteralPath (Join-Path $packageRoot 'themes') -File).Count
if ($themeCount -ne 52) {
    throw "Expected 52 packaged themes, found $themeCount."
}

if (-not (Test-Path -LiteralPath $NocttyCommand -PathType Leaf)) {
    $command = Get-Command noctty.com, noctty -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($command) {
        $NocttyCommand = $command.Source
    }
}
if (-not (Test-Path -LiteralPath $NocttyCommand -PathType Leaf)) {
    throw "Noctty not found. Install Noctty or pass -NocttyCommand."
}

if ($DryRun) {
    Write-Host "Dry run: package OK ($themeCount themes). Would install to $nocttyData using $NocttyCommand."
    return
}

$stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
$backupDir = Join-Path $nocttyData "backups\phosphor-dreams-$stamp"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null

if (Test-Path -LiteralPath $configPath -PathType Leaf) {
    Copy-Item -LiteralPath $configPath -Destination (Join-Path $backupDir 'config.ghostty')
}
if (Test-Path -LiteralPath $themesDir -PathType Container) {
    Copy-Item -LiteralPath $themesDir -Destination (Join-Path $backupDir 'themes') -Recurse
}
if (Test-Path -LiteralPath $shadersDir -PathType Container) {
    Copy-Item -LiteralPath $shadersDir -Destination (Join-Path $backupDir 'shaders') -Recurse
}

New-Item -ItemType Directory -Path $themesDir, $shadersDir -Force | Out-Null
Get-ChildItem -LiteralPath (Join-Path $packageRoot 'themes') -File |
    Copy-Item -Destination $themesDir -Force
Get-ChildItem -LiteralPath (Join-Path $packageRoot 'shaders') -File |
    Copy-Item -Destination $shadersDir -Force

# Shaders merged away: CRT is now crt-lite.glsl chained after the scene (the editor's CRT switch)
$retiredShaders = @{
    'aurora-bg.glsl'                 = @('trail-aurora.glsl')
    'trail-aurora-crt.glsl'          = @('trail-aurora.glsl', 'crt-lite.glsl')
    'trail-flying-toasters-crt.glsl' = @('trail-flying-toasters.glsl', 'crt-lite.glsl')
    'trail-bokeh-crt.glsl'           = @('trail-bokeh.glsl', 'crt-lite.glsl')
    'crt-bokeh-static.glsl'          = @('trail-bokeh.glsl', 'crt-lite.glsl')
    'trail-starfield-crt.glsl'       = @('trail-starfield-dark.glsl', 'crt-lite.glsl')
}
foreach ($name in $retiredShaders.Keys) {
    Remove-Item -LiteralPath (Join-Path $shadersDir $name) -ErrorAction SilentlyContinue  # the backup above keeps a copy
}

$existingConfig = Test-Path -LiteralPath $configPath -PathType Leaf
if ($existingConfig) {
    $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8
    Write-Host 'Existing config preserved; installed only packaged themes and shaders.'
    $configChanged = $false
    # Point custom-shader lines that name a retired shader at its replacement
    $newline = if ($config.Contains("`r`n")) { "`r`n" } else { "`n" }
    $migrated = foreach ($line in ($config -split "\r?\n")) {
        if ($line -match '^custom-shader\s*=\s*"?(.*?)"?\s*$' -and $retiredShaders.ContainsKey((Split-Path $Matches[1] -Leaf))) {
            $folder = Split-Path $Matches[1] -Parent
            $retiredShaders[(Split-Path $Matches[1] -Leaf)] | ForEach-Object { 'custom-shader = ' + (Join-Path $folder $_) }
        } else { $line }
    }
    $crtLines = @($migrated | Where-Object { $_ -match '^custom-shader\s*=.*crt-lite\.glsl"?\s*$' })
    if ($crtLines.Count -gt 1) {  # keep one CRT pass, after the other shaders
        $index = [array]::LastIndexOf($migrated, $crtLines[-1])
        $migrated = for ($i = 0; $i -lt $migrated.Count; $i++) { if ($i -eq $index -or $crtLines -notcontains $migrated[$i]) { $migrated[$i] } }
    }
    $migratedText = $migrated -join $newline
    if ($migratedText -ne $config) {
        # every replacement scene is animated
        $config = $migratedText -replace '(?m)^custom-shader-animation\s*=\s*false\s*$', 'custom-shader-animation = true'
        Set-Content -LiteralPath $configPath -Value $config -Encoding utf8NoBOM -NoNewline
        Write-Host 'Replaced retired shaders in the config (CRT variants now use crt-lite.glsl).'
    }
} else {
    $config = Get-Content -LiteralPath (Join-Path $packageRoot 'config.ghostty') -Raw -Encoding UTF8
    $configChanged = $true
}
if ($configChanged) {
    $config = $config.Replace(
        'C:\Users\<you>\AppData\Local\noctty\shaders',
        (Join-Path $nocttyData 'shaders')
    )

    $wslCommand = Get-Command wsl.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    $wslDistros = @()
    if ($wslCommand) {
        # wsl.exe -l prints UTF-16, which shows up as NUL-separated text
        $wslDistros = @(& $wslCommand.Source -l -q 2>$null | ForEach-Object { ($_ -replace "`0", '').Trim() } | Where-Object { $_ })
        # The config was written for a distro named "Ubuntu"; use the real name (e.g. Ubuntu-24.04)
        $distro = $wslDistros | Where-Object { $_ -like 'Ubuntu*' } | Select-Object -First 1
        if ($distro) {
            $wslHome = & $wslCommand.Source -d $distro -e bash -lc 'printf "%s" "$HOME"' 2>$null
            if ($LASTEXITCODE -eq 0 -and $wslHome) {
                $config = $config.Replace('//wsl$/Ubuntu/home/<you>', '//wsl$/' + $distro + $wslHome)
            }
            $config = $config.Replace('wsl.exe -d Ubuntu ', "wsl.exe -d $distro ").Replace('wsl:Ubuntu', "wsl:$distro")
        }
    }

    # Drop menu entries for shells that are not installed on this machine
    $missing = @()
    if (-not (Get-Command nu.exe -ErrorAction SilentlyContinue)) { $missing += 'user:wt-nushell' }
    if (-not (Get-Command elvish.exe -ErrorAction SilentlyContinue)) { $missing += 'user:wt-elvish' }
    if ($wslCommand -and $wslDistros -notcontains 'Debian') { $missing += 'wsl:Debian' }
    $config = (($config -split "`n") | Where-Object { $_ -notmatch '^profile-order = (.+?)\s*$' -or $missing -notcontains $Matches[1] }) -join "`n"

    # No WSL distro found: point the WSL profiles at the Windows home so no placeholder is left
    $config = $config.Replace('//wsl$/Ubuntu/home/<you>', '%USERPROFILE%')
    Set-Content -LiteralPath $configPath -Value $config -Encoding utf8NoBOM

    $expectedShader = Join-Path $shadersDir 'cursor-trail.glsl'
    if (-not $config.Contains("custom-shader = $expectedShader")) {
        throw 'Generated config does not reference the packaged cursor trail shader.'
    }
}

& $NocttyCommand +validate-config
if ($LASTEXITCODE -ne 0) {
    throw 'Noctty rejected the generated configuration.'
}

$availableThemes = & $NocttyCommand +list-themes
if ($availableThemes -notcontains 'wt-cobalt-neon (user)') {
    throw 'Imported Cobalt Neon theme was not loaded by Noctty.'
}

if ($configChanged) {
    $availableProfiles = & $NocttyCommand +list-profiles
    if (-not ($availableProfiles -match 'user:wt-starship')) {
        throw 'Imported starship profile was not loaded by Noctty.'
    }
}

if ($Reload) {
    & $NocttyCommand +perform-action reload_config
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'Configuration installed, but the running Noctty instance did not reload it.'
    }
}

[pscustomobject]@{
    Config = $configPath
    ConfigPreserved = $existingConfig
    Themes = $themeCount
    Shaders = @(Get-ChildItem -LiteralPath $shadersDir -File | Where-Object Name -in 'cursor-trail.glsl', 'smooth-cursor.glsl').Count
    Backup = $backupDir
    Reloaded = [bool]$Reload
} | Format-List
