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
Write-Host (Msg "  DL1 x MGRR 中式弯刀纯外观替换 一键卸载与原版还原程序" "  DL1 x MGRR Chinese Khopesh Cosmetic Replacer Uninstaller") -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

if (Get-Process -Name "DyingLightGame" -ErrorAction SilentlyContinue) {
    Write-Host (Msg "[错误] 检测到《消逝的光芒》(DyingLightGame.exe) 正在运行！" "[ERROR] DyingLightGame.exe is currently running!") -ForegroundColor Red
    Write-Host (Msg "请先完全退出游戏，再重新双击 Uninstall_Mod.bat 进行卸载。" "Please close the game completely and run Uninstall_Mod.bat again.") -ForegroundColor Yellow
    exit 1
}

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
            $ans = Read-Host (Msg "直接按 [Enter] 确认还原该目录的中式弯刀原版模型，或输入其他路径" "Press [Enter] to restore vanilla Chinese Khopesh in this folder, or paste another path")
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

Write-Host (Msg "[1/1] 正在从 *.backup-vanilla 无损还原 4 个原版资源包..." "[1/1] Restoring up to 4 vanilla archives from *.backup-vanilla...") -ForegroundColor Cyan
$rels = @(
    "DW\Data\common_meshes_PC.rpack",
    "DW\Data\weapons_PC.rpack",
    "DW\Data\optimized_dx11.mp",
    "DW\Data\menu_shop_items_PC.rpack"
)
$restored = 0
foreach ($rel in $rels) {
    $tFile  = Join-Path $GameRoot $rel
    $bkFile = $tFile + ".backup-vanilla"
    if (Test-Path -LiteralPath $bkFile) {
        Write-Host ("  {0} ..." -f $rel) -NoNewline
        $bkLen = (Get-Item -LiteralPath $bkFile).Length
        Move-Item -LiteralPath $bkFile -Destination $tFile -Force
        Write-Host (Msg " [OK] 已无损还原原版 ($bkLen B)" " [OK] Restored vanilla ($bkLen B)") -ForegroundColor Green
        $restored++
    } else {
        Write-Host ("  {0} ..." -f $rel) -NoNewline
        Write-Host (Msg " [跳过: 未找到 .backup-vanilla]" " [SKIP: no .backup-vanilla found]") -ForegroundColor Gray
    }
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
if ($restored -gt 0) {
    Write-Host (Msg "  卸载完成！已无损还原 $restored 个原版资源包。" "  Uninstall Complete! Restored $restored vanilla archive(s).") -ForegroundColor Green
} else {
    Write-Host (Msg "  未发现可还原的 .backup-vanilla 备份文件（游戏可能已是原版）。" "  No .backup-vanilla backups found (game may already be vanilla).") -ForegroundColor Yellow
}
Write-Host "============================================================" -ForegroundColor Green
exit 0
