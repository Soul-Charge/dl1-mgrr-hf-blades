# Build hf_blades_patcher.exe (zero-dependency x64 binary patcher) using MinGW-w64 g++
$ErrorActionPreference = "Stop"
$srcDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Resolve-Path (Join-Path $srcDir "..\..")
$outDir = Join-Path $repoRoot "dist"
if (-not (Test-Path $outDir)) {
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
}
$outExe = Join-Path $outDir "hf_blades_patcher.exe"

$gxx = (Get-Command g++ -ErrorAction Stop).Source
Write-Host "[BUILD] Using compiler: $gxx"

& $gxx -O2 -std=c++17 -municode -DUNICODE -D_UNICODE -D_WIN32_WINNT=0x0601 -Wall -Wextra -Werror `
    (Join-Path $srcDir "hf_blades_patcher.cpp") `
    -o $outExe `
    -static -lz -s

if ($LASTEXITCODE -ne 0) {
    throw "g++ build failed with exit code $LASTEXITCODE"
}

$fi = Get-Item $outExe
$hash = (Get-FileHash $outExe -Algorithm SHA256).Hash
Write-Host "[BUILD] OK: $($fi.FullName) ($($fi.Length) B) sha256=$($hash.Substring(0,16))"
