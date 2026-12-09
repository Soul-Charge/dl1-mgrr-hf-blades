param(
    [string]$GameRoot = "",
    [ValidateSet("", "cn", "en")]
    [string]$UiLang = "",
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# 共享库：common_texts_all.bin 逐键读写 / .pak 文本注入与回滚
. (Join-Path $PSScriptRoot "lib_textsbin.ps1")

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
Write-Host (Msg "[1/4] 正在从 *.backup-vanilla 还原原版游戏资源包..." "[1/4] Restoring vanilla game archives from *.backup-vanilla...") -ForegroundColor Cyan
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

# 2. Precisely remove the 14 HF Blades text entries from language packs (no whole-pak overwrite!)
Write-Host (Msg "[2/4] 正在从语言包与散装文本表中精准移除高频刀词条..." "[2/4] Precisely removing HF Blades text entries from language packs & loose text tables...") -ForegroundColor Cyan

$modSubDir = Join-Path $GameRoot "mods\MGRR_HF_Blades"
$manifestPath = Join-Path $modSubDir "hf_blades_manifest.json"

$manifestKeys  = @()
$manifestPaks  = @()
$manifestLoose = @()

if (Test-Path -LiteralPath $manifestPath) {
    try {
        $rawManifest = [System.IO.File]::ReadAllText($manifestPath, [System.Text.Encoding]::UTF8)
        $mObj = ConvertFrom-Json -InputObject $rawManifest
        $propNames = @($mObj.PSObject.Properties | ForEach-Object { $_.Name })
        if ($propNames -contains "text_keys")         { $manifestKeys  = @($mObj.text_keys) }
        if ($propNames -contains "text_patched_paks")  { $manifestPaks  = @($mObj.text_patched_paks) }
        if ($propNames -contains "text_patched_loose") { $manifestLoose = @($mObj.text_patched_loose) }
    } catch {
        Write-Host (Msg "  [警告] 读取 manifest 失败，将使用内置 14 词条清单: $($_.Exception.Message)" "  [WARN] Failed to read manifest; using the built-in 14-entry list: $($_.Exception.Message)") -ForegroundColor Yellow
    }
} else {
    Write-Host (Msg "  [提示] 未找到 hf_blades_manifest.json，将使用内置 14 词条清单" "  [INFO] hf_blades_manifest.json not found; using the built-in 14-entry list") -ForegroundColor Yellow
}

# 回退清单：与 patches/texts/newtexts_cn.json 完全一致的 14 个 key
$textKeys = $manifestKeys
if ($textKeys.Count -eq 0) {
    $textKeys = @(
        "MGR_HF_Blade_N",
        "MGR_HF_Blade_D",
        "Craftplan_MGR_HF_Blade_N",
        "Craftplan_MGR_HF_Blade_D",
        "MGR_HF_Murasama_N",
        "MGR_HF_Murasama_D",
        "Craftplan_MGR_HF_Murasama_N",
        "Craftplan_MGR_HF_Murasama_D",
        "Craftplan_MGR_HF_Blade_Resonance_N",
        "Craftplan_MGR_HF_Blade_Resonance_D",
        "Craftplan_MGR_HF_Murasama_Resonance_N",
        "Craftplan_MGR_HF_Murasama_Resonance_D",
        "Base_Wpn_Melee_LongSwordB",
        "Base_Wpn_Melee_ShortSwordC"
    )
    Write-Host (Msg "  [提示] manifest 缺失或无 text_keys，回退使用内置 14 个词条键" "  [INFO] manifest missing text_keys; falling back to the built-in 14 entry keys") -ForegroundColor Yellow
}

$textCleanupFailed = $false
try {
    $unpatchResult = Invoke-HfBladesTextUnpatch -GameRoot $GameRoot -Keys $textKeys -ManifestPaks $manifestPaks -ManifestLoose $manifestLoose
    $upPaks  = @($unpatchResult.UnpatchedPaks)
    $upLoose = @($unpatchResult.UnpatchedLoose)
    $upErrs  = @($unpatchResult.Errors)

    Write-Host (Msg ("  [OK] 已逐键移除 14 条词条：语言包 {0} 个，散装文本表 {1} 个" -f $upPaks.Count, $upLoose.Count) ("  [OK] Removed the 14 entries key-by-key: {0} language pack(s), {1} loose text table(s)" -f $upPaks.Count, $upLoose.Count)) -ForegroundColor Green
    foreach ($up in $upPaks)   { Write-Host ("       -> (pak)   " + $up) -ForegroundColor Gray }
    foreach ($up in $upLoose) { Write-Host ("       -> (loose) " + $up) -ForegroundColor Gray }
    if ($upPaks.Count -eq 0 -and $upLoose.Count -eq 0) {
        Write-Host (Msg "       (未发现需要清理的词条，可能未曾注入或已被还原)" "       (No entries found to clean - maybe never injected or already restored)") -ForegroundColor Gray
    }
    if ($upErrs.Count -gt 0) {
        $textCleanupFailed = $true
        Write-Host (Msg "  [错误] 文本词条清理出现错误：" "  [ERROR] Text entry cleanup reported errors:") -ForegroundColor Red
        foreach ($ue in $upErrs) { Write-Host ("       " + $ue) -ForegroundColor Red }
    }
} catch {
    $textCleanupFailed = $true
    Write-Host (Msg "[错误] 文本词条清理失败: $($_.Exception.Message)" "[ERROR] Text entry cleanup failed: $($_.Exception.Message)") -ForegroundColor Red
}

# 3. Restore Data3.pak or clean DLMM mods.ini
Write-Host (Msg "[3/4] 正在还原脚本加载配置..." "[3/4] Restoring script loader configuration...") -ForegroundColor Cyan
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

# 4. Archive DLL, audio bank, and mod folder (saving mgrr_blades.ini)
Write-Host (Msg "[4/4] 正在清理原生插件与音频文件..." "[4/4] Removing native plugin & custom audio files...") -ForegroundColor Cyan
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
if ($textCleanupFailed) {
    Write-Host (Msg "  [警告] 部分语言包文本词条未能自动清理，请参照上方错误手动检查。" "  [WARNING] Some language pack text entries could not be cleaned - check the errors above.") -ForegroundColor Yellow
}
Write-Host "============================================================" -ForegroundColor Green
if ($textCleanupFailed) { exit 7 }
exit 0
