#Requires -Version 7
# Compile-checks Noctty/Ghostty shaders with glslang (scoop install glslang).
# Wraps each file in the Shadertoy-style prelude Ghostty adds, so mainImage() shaders compile as-is.
# -Dir checks another folder (e.g. shaders fetched by tools/fetch-ghostty-shaders.ps1)
param([string]$Dir = (Join-Path $PSScriptRoot 'shaders'), [Parameter(ValueFromRemainingArguments)][string[]]$Name)

$env:PATH += ";$env:USERPROFILE\scoop\apps\glslang\current\bin"
$dir = $Dir
$files = if ($Name) { $Name | ForEach-Object { Get-Item (Join-Path $dir $_) } } else { Get-ChildItem $dir -Filter *.glsl }

$prelude = @'
#version 430 core
uniform vec3 iResolution; uniform float iTime; uniform float iTimeDelta; uniform int iFrame;
uniform vec4 iMouse; uniform vec4 iDate; uniform sampler2D iChannel0; uniform vec3 iChannelResolution[4];
uniform vec4 iCurrentCursor; uniform vec4 iPreviousCursor;
uniform vec4 iCurrentCursorColor; uniform vec4 iPreviousCursorColor;
uniform int iCurrentCursorStyle; uniform int iPreviousCursorStyle; uniform int iCursorVisible;
uniform float iTimeCursorChange; uniform float iTimeFocus; uniform int iFocus;
uniform vec4 iPalette[256]; uniform vec4 iBackgroundColor; uniform vec4 iForegroundColor;
uniform vec4 iCursorColor; uniform vec4 iCursorText;
uniform vec4 iSelectionForegroundColor; uniform vec4 iSelectionBackgroundColor;
const int CURSORSTYLE_BLOCK = 0; const int CURSORSTYLE_BLOCK_HOLLOW = 1; const int CURSORSTYLE_BAR = 2;
const int CURSORSTYLE_UNDERLINE = 3; const int CURSORSTYLE_LOCK = 4;
#line 1
'@
$epilogue = "`nlayout(location = 0) out vec4 _out;`nvoid main() { mainImage(_out, gl_FragCoord.xy); }`n"

$failed = 0
foreach ($f in $files) {
    $tmp = Join-Path $env:TEMP "$($f.BaseName).frag"
    [IO.File]::WriteAllText($tmp, $prelude + "`n" + (Get-Content $f.FullName -Raw) + $epilogue)
    $out = & glslang $tmp 2>&1
    if ($LASTEXITCODE -eq 0) { "OK    $($f.Name)" }
    else { $failed++; "FAIL  $($f.Name)"; $out | Where-Object { $_ -match 'ERROR|WARNING' } | Select-Object -First 8 | ForEach-Object { "      $_" } }
    Remove-Item $tmp -ErrorAction SilentlyContinue
}
exit $failed
