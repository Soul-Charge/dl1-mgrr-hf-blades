# Build MGRR HF Blades Native Plugin (avifil32.dll proxy) using MinGW-w64 g++
$ErrorActionPreference = "Stop"
$srcDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Resolve-Path (Join-Path $srcDir "..\..")
$outDll = Join-Path $repoRoot "dist\avifil32.dll"

$gxx = (Get-Command g++ -ErrorAction Stop).Source
Write-Host "[BUILD] Using compiler: $gxx"

& $gxx -O2 -std=c++17 -D_WIN32_WINNT=0x0601 -Wall -Wextra -Wno-unused-parameter -Wno-cast-function-type -shared `
    (Join-Path $srcDir "dllmain.cpp") `
    (Join-Path $srcDir "mura_scabbard.cpp") `
    (Join-Path $srcDir "game_hooks.cpp") `
    (Join-Path $srcDir "overlay_dx11.cpp") `
    (Join-Path $srcDir "avifil32.def") `
    -o $outDll `
    -static -luser32 -lgdi32 -luuid -lwinmm

if ($LASTEXITCODE -ne 0) {
    throw "g++ build failed with exit code $LASTEXITCODE"
}

$fi = Get-Item $outDll
$hash = (Get-FileHash $outDll -Algorithm SHA256).Hash
Write-Host "[BUILD] OK: $($fi.FullName) ($($fi.Length) B) sha256=$($hash.Substring(0,16))"
