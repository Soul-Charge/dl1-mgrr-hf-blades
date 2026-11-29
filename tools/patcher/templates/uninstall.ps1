param(
    [string]$GameRoot = "",
    [ValidateSet("", "cn", "en")]
    [string]$UiLang = "",
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if ([string]::IsNullOrWhiteSpace($UiLang)) {
    $cult = [System.Globalization.CultureInfo]::CurrentUICulture.Name
    if ($cult -match '^zh') { $UiLang = "cn" } else { $UiLang = "en" }
}
$isEn = ($UiLang -eq "en")

function Msg([string]$cn, [string]$en) {
    if ($isEn) { return $en } else { return $cn }
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host (Msg "  DL1 x MGRR 高频刀模组 一键卸载与原版还原程序" "  DL1 x MGRR HF Blades One-Click Uninstaller & Vanilla Restore") -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

if (Get-Process -Name "DyingLightGame" -ErrorAction SilentlyContinue) {
    Write-Host (Msg "[错误] 检测到《消逝的光芒》(DyingLightGame.exe) 正在运行！" "[ERROR] DyingLightGame.exe is currently running!") -ForegroundColor Red
    Write-Host (Msg "请先完全退出游戏，再重新双击 Uninstall_Mod.bat 进行卸载。" "Please close the game completely and run Uninstall_Mod.bat again.") -ForegroundColor Yellow
    exit 1
}

$installerDir = Split-Path -Parent $MyInvocation.MyCommand.Path

function Test-ValidDyingLightDir([string]$dir) {
    if ([string]::IsNullOrWhiteSpace($dir)) { return $false }
    return (Test-Path -LiteralPath (Join-Path $dir "DyingLightGame.exe"))
}

function Find-DyingLightRoot {
    $candidates = New-Object System.Collections.Generic.List[string]
    $steamPaths = @()
    foreach ($reg in @("HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam", "HKLM:\SOFTWARE\Valve\Steam")) {
        if (Test-Path $reg) {
            try {
                $p1 = (Get-ItemProperty -Path $reg -ErrorAction SilentlyContinue).SteamPath
                $p2 = (Get-ItemProperty -Path $reg -ErrorAction SilentlyContinue).InstallPath
                if ($p1) { $steamPaths += ($p1 -replace '/', '\') }
                if ($p2) { $steamPaths += ($p2 -replace '/', '\') }
            } catch {}
        }
    }
    foreach ($sp in ($steamPaths | Select-Object -Unique)) {
        $candidates.Add((Join-Path $sp "steamapps\common\Dying Light"))
        $vdf = Join-Path $sp "steamapps\libraryfolders.vdf"
        if (Test-Path -LiteralPath $vdf) {
            try {
                foreach ($line in (Get-Content -LiteralPath $vdf -ErrorAction SilentlyContinue)) {
                    if ($line -match '"path"\s+"([^"]+)"') {
                        $lib = $Matches[1] -replace '\\\\', '\'
                        $candidates.Add((Join-Path $lib "steamapps\common\Dying Light"))
                    }
                }
            } catch {}
        }
    }
    foreach ($d in (Get-PSDrive -PSProvider FileSystem -ErrorAction SilentlyContinue)) {
        $r = $d.Root
        $candidates.Add((Join-Path $r "SteamLibrary\steamapps\common\Dying Light"))
        $candidates.Add((Join-Path $r "Program Files (x86)\Steam\steamapps\common\Dying Light"))
        $candidates.Add((Join-Path $r "Steam\steamapps\common\Dying Light"))
        $candidates.Add((Join-Path $r "Games\Dying Light"))
    }
    foreach ($c in ($candidates | Select-Object -Unique)) {
        if (Test-ValidDyingLightDir $c) {
            return (Resolve-Path -LiteralPath $c).Path
        }
    }
    return ""
}

if ([string]::IsNullOrWhiteSpace($GameRoot)) {
    $detected = Find-DyingLightRoot
    if ($detected) {
        Write-Host (Msg "检测到《消逝的光芒》安装目录: $detected" "Detected Dying Light directory: $detected") -ForegroundColor Green
        if ($NonInteractive) {
            $GameRoot = $detected
        } else {
            $ans = Read-Host (Msg "直接按 [Enter] 确认卸载该目录中的高频刀模组，或输入其他路径" "Press [Enter] to uninstall from this folder, or paste another path")
            if ([string]::IsNullOrWhiteSpace($ans)) {
                $GameRoot = $detected
            } else {
                $GameRoot = $ans.Trim('"').Trim()
            }
        }
    } else {
        if ($NonInteractive) {
            Write-Host (Msg "[错误] 未指定 -GameRoot。" "[ERROR] -GameRoot not specified.") -ForegroundColor Red
            exit 1
        }
        $GameRoot = (Read-Host (Msg "请粘贴《消逝的光芒》安装目录完整路径" "Paste the full path to your Dying Light directory")).Trim('"').Trim()
    }
}

if (-not (Test-ValidDyingLightDir $GameRoot)) {
    Write-Host (Msg "[错误] 无效的游戏目录: $GameRoot" "[ERROR] Invalid game directory: $GameRoot") -ForegroundColor Red
    exit 1
}
$GameRoot = (Resolve-Path -LiteralPath $GameRoot).Path

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$quarantineDir = Join-Path $installerDir "uninstalled_archive\$stamp"
New-Item -ItemType Directory -Force -Path $quarantineDir | Out-Null

# 1. Restore 8 game containers
Write-Host (Msg "[1/3] 正在从 *.backup-vanilla 还原原版游戏资源包..." "[1/3] Restoring vanilla game archives from *.backup-vanilla...") -ForegroundColor Cyan
$rels = @(
    "DW\Data\common_meshes_PC.rpack",
    "DW\Data\weapons_PC.rpack",
    "DW\Data\optimized_dx11.mp",
    "DW\Data\menu_shop_items_PC.rpack",
    "DW\Data\common_anims_PC.rpack",
    "DW\Data\slums_PC.rpack",
    "DW\Data\old_town_PC.rpack",
    "DW_DLC17\Data\wasteland_PC.rpack"
)
foreach ($rel in $rels) {
    $tFile = Join-Path $GameRoot $rel
    $bkFile = $tFile + ".backup-vanilla"
    if (Test-Path -LiteralPath $bkFile) {
        Write-Host ("  {0} ..." -f $rel) -NoNewline
        $bkLen = (Get-Item -LiteralPath $bkFile).Length
        Move-Item -LiteralPath $bkFile -Destination $tFile -Force
        Write-Host (Msg " [OK] 已无损还原原版 ($bkLen B)" " [OK] Restored vanilla ($bkLen B)") -ForegroundColor Green
    }
}

# 2. Restore Data3.pak or clean DLMM mods.ini
Write-Host (Msg "[2/3] 正在还原脚本加载配置..." "[2/3] Restoring script loader configuration...") -ForegroundColor Cyan
$data3Bk  = Join-Path $GameRoot "DW\Data3.pak.backup-vanilla"
$data3Dst = Join-Path $GameRoot "DW\Data3.pak"
if (Test-Path -LiteralPath $data3Bk) {
    if (Test-Path -LiteralPath $data3Dst) {
        Move-Item -LiteralPath $data3Dst -Destination (Join-Path $quarantineDir "Data3.pak.mod") -Force
    }
    Move-Item -LiteralPath $data3Bk -Destination $data3Dst -Force
    Write-Host (Msg "  [OK] 已还原原版 DW\Data3.pak" "  [OK] Restored vanilla DW\Data3.pak") -ForegroundColor Green
}

$dlmmIni = Join-Path $GameRoot "mods\mods.ini"
if (Test-Path -LiteralPath $dlmmIni) {
    $rawLines = [System.IO.File]::ReadAllLines($dlmmIni, [System.Text.Encoding]::UTF8)
    $outLines = New-Object System.Collections.Generic.List[string]
    foreach ($l in $rawLines) {
        if ($l -notmatch 'MGRR_HF_Blades\.pak' -and $l -notmatch 'MGRR_HF_Blades_text_') {
            $outLines.Add($l)
        }
    }
    [System.IO.File]::WriteAllLines($dlmmIni, $outLines, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host (Msg "  [OK] 已从 mods\mods.ini 移除高频刀挂载条目" "  [OK] Removed HF Blades mount entries from mods\mods.ini") -ForegroundColor Green
}

# 3. Archive DLL, audio bank, and mod folder (saving mgrr_blades.ini)
Write-Host (Msg "[3/3] 正在清理原生插件与音频文件..." "[3/3] Removing native plugin & custom audio files...") -ForegroundColor Cyan
$dllDst = Join-Path $GameRoot "avifil32.dll"
$dllBk  = Join-Path $GameRoot "avifil32.dll.backup-before-hf"
if (Test-Path -LiteralPath $dllDst) {
    Move-Item -LiteralPath $dllDst -Destination (Join-Path $quarantineDir "avifil32.dll") -Force
}
if (Test-Path -LiteralPath $dllBk) {
    Move-Item -LiteralPath $dllBk -Destination $dllDst -Force
}

$csbDst = Join-Path $GameRoot "DW\Data\mgrr_hf_blades.csb"
if (Test-Path -LiteralPath $csbDst) {
    Move-Item -LiteralPath $csbDst -Destination (Join-Path $quarantineDir "mgrr_hf_blades.csb") -Force
}

$modSubDir = Join-Path $GameRoot "mods\MGRR_HF_Blades"
if (Test-Path -LiteralPath $modSubDir) {
    $userIni = Join-Path $modSubDir "mgrr_blades.ini"
    if (Test-Path -LiteralPath $userIni) {
        Copy-Item -LiteralPath $userIni -Destination (Join-Path $quarantineDir "mgrr_blades.ini.saved") -Force
    }
    Move-Item -LiteralPath $modSubDir -Destination (Join-Path $quarantineDir "MGRR_HF_Blades") -Force
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host (Msg "  卸载完成！所有原版文件已完整还原。" "  Uninstall Complete! All vanilla files have been restored.") -ForegroundColor Green
Write-Host (Msg "  (原模组配置与卸载归档已保存在: $quarantineDir)" "  (Saved mod config & archive stored at: $quarantineDir)") -ForegroundColor Gray
Write-Host "============================================================" -ForegroundColor Green
exit 0
