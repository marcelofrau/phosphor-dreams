#Requires -Version 7
# Installs the community shaders from github.com/hackr-sh/ghostty-shaders into the local Noctty shader folder.
# That repo has no license, so its files are not redistributed in this pack: this script downloads them on your
# machine, for your own use. Each file gets a header with its source and is saved as ghostty-<name>.glsl.
# They are full-screen effects (most draw over text too); use one on its own or chain it in the editor.
param(
    # Pinned commit, so the content does not change under you; pass another commit or 'main' to update
    [string]$Ref = '6b3e4d1c88e62989e5fa626a9fa59b4a8664ce6f',
    [string]$Destination = (Join-Path $env:LOCALAPPDATA 'noctty\shaders')
)
$ErrorActionPreference = 'Stop'
$repo = 'https://github.com/hackr-sh/ghostty-shaders'

$work = Join-Path ([IO.Path]::GetTempPath()) ('ghostty-shaders-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    git -C $work init -q
    git -C $work fetch -q --depth 1 "$repo.git" $Ref
    if ($LASTEXITCODE -ne 0) { throw "git fetch of $Ref from $repo failed." }
    git -C $work checkout -q FETCH_HEAD
    $commit = (git -C $work rev-parse HEAD).Trim()

    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    $installed = 0
    foreach ($file in Get-ChildItem -LiteralPath $work -Filter *.glsl -File) {
        $stem = $file.BaseName.ToLowerInvariant().Replace('_', '-')
        $title = (Get-Culture).TextInfo.ToTitleCase($stem.Replace('-', ' '))
        $header = "// $title (community shader from hackr-sh/ghostty-shaders): full-screen effect, it may draw over text.`n" +
                  "// Source: $repo/blob/$commit/$($file.Name)`n" +
                  "// That repo has no license: installed locally for personal use, not part of this pack.`n`n"
        $body = (Get-Content -LiteralPath $file.FullName -Raw) -replace "`r`n", "`n"
        $target = Join-Path $Destination "ghostty-$stem.glsl"
        Set-Content -LiteralPath $target -Value ($header + $body) -Encoding utf8NoBOM -NoNewline
        $installed++
    }
    Write-Host "Installed $installed shaders from $repo@$($commit.Substring(0, 7)) into $Destination (as ghostty-*.glsl)."
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
