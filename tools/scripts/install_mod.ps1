# install_mod.ps1 - MGRR_HF_Blades 一键安装到 DL1（脚本包 + 音频银行 + 音效 WAV + 原生插件）
# 用法: pwsh -NoProfile -File tools/scripts/install_mod.ps1（在仓库根目录执行，需先关闭游戏）
param(
    [string]$GameRoot = 'C:\Program Files (x86)\Steam\steamapps\common\Dying Light',
    [string]$SourceModsDir,
    [string]$ModFolderName = 'MGRR_HF_Blades'
)

$ErrorActionPreference = 'Stop'

if (Get-Process -Name 'DyingLightGame' -ErrorAction SilentlyContinue) {
    throw '检测到 DyingLightGame.exe 正在运行，请先关闭游戏后再执行安装。'
}

# 未显式指定成品目录时，自动定位本仓库的 dist/（相对脚本自身的 ../..）
if (-not $SourceModsDir) {
    $rel = Join-Path $PSScriptRoot '..\..\dist'
    if (Test-Path $rel) { $SourceModsDir = (Resolve-Path $rel).Path }
    else { throw ('找不到成品目录 dist/: ' + $rel) }
}

$modsDir = Join-Path $GameRoot 'mods'
$dst = Join-Path $modsDir $ModFolderName
$ini = Join-Path $modsDir 'mods.ini'

if (-not (Test-Path $ini)) { throw ('找不到 mods.ini: ' + $ini) }
if (-not (Test-Path $SourceModsDir)) { throw ('找不到源目录: ' + $SourceModsDir) }

$paks = @('MGRR_HF_Blades.pak', 'MGRR_HF_Blades_text_cn.pak')
$wavs = @(
    'blade_mode_enter.wav',
    'blade_mode_exit.wav',
    'murasama_iai_charge.wav',
    'murasama_iai_slash.wav'
)
foreach ($f in ($paks + $wavs)) {
    $s = Join-Path $SourceModsDir $f
    if (-not (Test-Path $s)) { throw ('缺少源文件: ' + $s) }
}

$csbName = 'mgrr_hf_blades.csb'
$csbSrc = Join-Path $SourceModsDir $csbName
$dwDataDir = Join-Path $GameRoot 'DW\Data'
$csbDst = Join-Path $dwDataDir $csbName
if (-not (Test-Path $csbSrc)) { throw ('缺少音频银行文件: ' + $csbSrc) }
if (-not (Test-Path $dwDataDir)) { throw ('找不到游戏数据目录 DW\Data: ' + $dwDataDir) }

$dllName = 'avifil32.dll'
$dllSrc = Join-Path $SourceModsDir $dllName
$dllDst = Join-Path $GameRoot $dllName
if (-not (Test-Path $dllSrc)) { throw ('缺少原生插件文件: ' + $dllSrc) }

function Get-ShortHash([string]$path) {
    try {
        $sha = [System.Security.Cryptography.SHA256]::Create()
        $fs = [System.IO.File]::OpenRead($path)
        $bytes = $sha.ComputeHash($fs)
        $fs.Close(); $sha.Dispose()
        $hex = -join ($bytes | ForEach-Object { $_.ToString('x2') })
        return $hex.Substring(0, 16)
    } catch {
        return '(hash unavailable)'
    }
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
New-Item -ItemType Directory -Force -Path $dst | Out-Null
$backup = Join-Path $dst ('.backup-' + $stamp)
New-Item -ItemType Directory -Force -Path $backup | Out-Null
if (Test-Path $ini) { Copy-Item $ini (Join-Path $backup 'mods.ini.old') -Force }
foreach ($f in ($paks + $wavs)) {
    $cur = Join-Path $dst $f
    if (Test-Path $cur) { Copy-Item $cur (Join-Path $backup ($f + '.old')) -Force }
}
if (Test-Path $csbDst) { Copy-Item $csbDst (Join-Path $backup ($csbName + '.old')) -Force }
if (Test-Path $dllDst) { Copy-Item $dllDst (Join-Path $backup ($dllName + '.old')) -Force }
Write-Output ('[1/4] 已备份现有文件到 ' + $backup + '（保留用户 mgrr_blades.ini 不覆盖）')

foreach ($f in ($paks + $wavs)) {
    $target = Join-Path $dst $f
    Copy-Item (Join-Path $SourceModsDir $f) $target -Force
    $len = (Get-Item $target).Length
    Write-Output ('[2/4] 已安装 ' + $f + ' -> mods\' + $ModFolderName + '\  ' + $len + ' B  sha256:' + (Get-ShortHash $target))
}

Copy-Item $csbSrc $csbDst -Force
$csbLen = (Get-Item $csbDst).Length
Write-Output ('[3/4] 已安装 ' + $csbName + ' -> DW\Data\  ' + $csbLen + ' B  sha256:' + (Get-ShortHash $csbDst))

Copy-Item $dllSrc $dllDst -Force
$dllLen = (Get-Item $dllDst).Length
Write-Output ('[3/4] 已安装 ' + $dllName + ' -> 游戏根目录  ' + $dllLen + ' B  sha256:' + (Get-ShortHash $dllDst))

$lineMain = 'Data3.pak = mods\' + $ModFolderName + '\MGRR_HF_Blades.pak'
$lineText = 'Data3.pak = mods\' + $ModFolderName + '\MGRR_HF_Blades_text_cn.pak'
$want = @($lineMain, $lineText)
$lines = @(Get-Content -LiteralPath $ini)
$out = New-Object System.Collections.Generic.List[string]
foreach ($l in $lines) {
    $isOurs = $false
    if ($l -match 'MGRR_HF_Blades') { $isOurs = $true }
    if (-not $isOurs) { $out.Add($l) }
}
while ($out.Count -gt 0 -and $out[$out.Count - 1].Trim() -eq '') { $out.RemoveAt($out.Count - 1) }
foreach ($w in $want) { $out.Add($w) }
$out.Add('')
Set-Content -LiteralPath $ini -Value $out -Encoding UTF8
foreach ($w in $want) { Write-Output ('[4/4] mods.ini 已确保: ' + $w) }
Write-Output '完成。启动游戏后可在蓝图页制作「高频刀 / 高频村雨」及「共振同调」蓝图；手持双刀按 X 开启刀刃模式（如需 F8 调参面板，请在 mgrr_blades.ini 中将 EnableTuningMenu 设为 1）。'
